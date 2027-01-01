"""Opt-in offline Studio launcher roundtrip."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import threading
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import tempfile
import time
import unittest
from contextlib import contextmanager


class EditorStyles(unittest.TestCase):
    def test_bundle_never_reads_a_link_or_changes_nonadjacent_tags(self):
        import window_routes

        with tempfile.TemporaryDirectory() as home:
            web = Path(home)
            page = web / 'index.html'
            sheet = web / 'first.css'
            sheet.write_bytes(b'body{}')
            (web / 'second.css').symlink_to(sheet)
            first = b'<link rel="stylesheet" href="first.css">\n'
            second = first.replace(b'first', b'second')
            page.write_bytes(first + second)
            self.assertIsNone(window_routes.asset(web, 'editor-styles.css'))
            page.write_bytes(first + b'<style>h1{}</style>\n' + second)
            self.assertEqual(window_routes.asset(web, 'index.html')[0], page.read_bytes())
            self.assertIsNone(window_routes.asset(web, 'editor-styles.css'))


@unittest.skipUnless(os.environ.get('CLAUCK_TEST_LOOPBACK') == '1',
                     'Set CLAUCK_TEST_LOOPBACK=1 to test local HTTP')
class LauncherRoundtrip(unittest.TestCase):
    def startup(self, process):
        deadline = time.monotonic() + 10
        data = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while b'\n' not in data:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    self.fail('Studio startup timed out')
                chunk = os.read(process.stdout.fileno(), 256)
                if not chunk or len(data) + len(chunk) > 512:
                    self.fail('Missing or invalid Studio startup announcement')
                data.extend(chunk)
        match = re.fullmatch(rb'http://127\.0\.0\.1:([1-9][0-9]{0,4})/#([\w-]{43})\n', data)
        if not match or int(match[1]) > 65535:
            self.fail('Invalid Studio loopback endpoint')
        self.port = int(match[1])
        self.session = match[2].decode('ascii')

    @contextmanager
    def launch(self, home):
        app = Path(__file__).resolve().parent.parent / 'Clauck.command'
        command = [str(app), '--port', '0',
                   '--no-open', '--watch-stdin', '--home', home]
        process = subprocess.Popen(command, cwd=home, env={'HOME': home, 'PATH':'/usr/bin:/bin:/usr/sbin:/sbin'},
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL)
        try:
            self.startup(process)
            yield
        finally:
            self.session = None
            try:
                process.stdin.close()
                try:
                    status = process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.fail('Studio did not exit after stdin EOF')
                self.assertEqual(status, 0, 'Studio exited unsuccessfully')
            finally:
                process.stdout.close()
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)

    def api(self, operation, payload=None, hostile=False):
        host = '127.0.0.1:%d' % self.port
        headers = {'Host': host, 'X-Studio-Session': self.session,
                   'Sec-Fetch-Site': 'same-origin'}
        if hostile:
            headers['X-Studio-Session'] = 'invalid'
        body = None
        if payload is not None:
            headers.update({'Origin': 'http://' + host, 'X-Clauck': '1',
                            'Content-Type': 'application/json'})
            body = json.dumps(payload).encode('utf-8')
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        try:
            connection.request('GET' if body is None else 'POST',
                               '/api/' + operation, body=body, headers=headers)
            response = connection.getresponse()
            self.assertEqual(response.status, 403 if hostile else 200,
                             'Unexpected HTTP status for ' + operation)
            raw = response.read(5_000_001)
            self.assertLessEqual(len(raw), 5_000_000)
            if not hostile:
                return json.loads(raw)
        except (OSError, http.client.HTTPException, ValueError):
            raise AssertionError('Studio HTTP exchange failed: ' + operation) from None
        finally:
            connection.close()

    def test_load_all_scripts_and_styles_together(self):
        web = Path(__file__).resolve().parent / 'web'
        source = (web / 'index.html').read_text()
        assets = re.compile(r'(?:href|src)="([\w.-]+\.(?:css|js))"')
        scripts = [name for name in assets.findall(source) if name.endswith('.js')]
        styles = [name for name in assets.findall(source) if name.endswith('.css')]
        self.assertGreater(len(styles), 5)
        self.assertGreater(len(scripts), 5)
        stylesheet = b'\n'.join((web / name).read_bytes() for name in styles)
        self.assertNotRegex(stylesheet, rb'(?im)^\s*@(import|charset|namespace)\b')

        def fetch(name):
            connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
            try:
                connection.request('GET', '/' + name)
                reply = connection.getresponse()
                self.assertEqual(reply.status, 200)
                return reply.read()
            finally:
                connection.close()

        with tempfile.TemporaryDirectory() as home, self.launch(home):
            # Exercise the requests made by the returned page. Check every
            # stylesheet byte in cascade order, including the last sheet.
            page = fetch('').decode()
            self.assertEqual(page, fetch('index.html').decode())
            files = assets.findall(page)
            self.assertEqual([n for n in files if n.endswith('.js')], scripts)
            self.assertEqual([n for n in files if n.endswith('.css')], ['editor-styles.css'])
            from app import Server
            self.assertLessEqual(len(files), Server.request_queue_size)
            start = threading.Barrier(len(files), timeout=10)

            def simultaneous(name):
                expected = stylesheet if name.endswith('.css') else (web / name).read_bytes()
                start.wait()
                self.assertEqual(fetch(name), expected)

            with ThreadPoolExecutor(len(files)) as pool:
                for attempt in range(4):
                    list(pool.map(simultaneous, files))
            for name in styles:
                self.assertEqual(fetch(name), (web / name).read_bytes())

    def check_result(self, run, key):
        self.assertEqual(run['id'], key)
        self.assertEqual(run['status'], 'completed')
        self.assertEqual(run['states']['card']['output'],
                         'HERB GARDEN · Source length 11')

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as home:
            os.chmod(home, 0o700)
            with self.launch(home):
                self.api('bootstrap', hostile=True)
                initial = self.api('bootstrap')
                self.assertEqual(initial['runs'], [])
                graph = initial['graphs'][0]
                self.assertEqual(graph['name'], 'Title workshop')
                started = self.api('start', {'graph': graph, 'grants': [],
                                             'inputs': {'title': ' Herb garden '}})
                self.assertIs(started['created'], True)
                key = started['id']
                deadline = time.monotonic() + 10
                while True:
                    run = self.api('read', {'id': key})
                    if run['status'] not in ('ready', 'running'):
                        break
                    if time.monotonic() >= deadline:
                        self.fail('Local run did not finish in time')
                    time.sleep(0.05)
                self.check_result(run, key)
            with self.launch(home):
                restored = self.api('bootstrap')['runs']
                self.assertEqual([item['id'] for item in restored], [key])
                self.check_result(self.api('read', {'id': key}), key)


if __name__ == '__main__':
    unittest.main()
