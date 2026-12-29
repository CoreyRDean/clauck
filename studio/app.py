"""Loopback Studio server. No job discovery, browser extensions or daemon."""
import argparse
import base64
import secrets
import packet
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import sys
import threading
import webbrowser

import builder
import codex_adapter
import engine
import examples
import graph
import inspection

WEB = Path(__file__).resolve().parent / 'web'
HOME = Path.home() / 'Library/Application Support/Clauck Studio'
MIME = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css',
        '.svg': 'image/svg+xml', '.ico': 'image/x-icon'}


class Studio:
    def __init__(self, home, invoke=None, initial=None):
        home = Path(home)
        self.library = home / 'cycles'
        self.runs = home / 'runs'
        for folder in (home, self.library, self.runs):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
                raise ValueError('Select a private directory owned by you with permissions 0700')
        self.initial = initial
        self.invoke = invoke or codex_adapter.invoke
        self.engine = engine.Engine(self.runs, self.invoke)
        self.pool = ThreadPoolExecutor(4)
        self.errors = {}
        self.mutex = threading.Lock()

    @staticmethod
    def snapshots(folder, warnings):
        entries = []
        for path in folder.glob('*.json'):
            try:
                if path.is_symlink() or not path.is_file():
                    raise ValueError()
                entries.append((path.stat().st_mtime, path))
            except (OSError, ValueError):
                warnings.append('Ignored an unreadable snapshot')
        return [path for _, path in sorted(entries, reverse=True)]

    def bootstrap(self):
        graphs, runs, warnings = [], [], []
        for path in self.snapshots(self.library, warnings):
            try:
                g = graph.validate(graph.loads(path.read_bytes()))
                graph.require(graph.digest(g) == path.stem, 'Changed snapshot')
                graphs.append(g)
            except (ValueError, OSError, TypeError, RecursionError):
                warnings.append('Cannot load cycle ' + path.stem)
        for path in self.snapshots(self.runs, warnings):
            try:
                run = self.engine.read(path.stem)
                runs.append(dict(id=run['id'], name=run['graph']['name'], status=run['status']))
            except (ValueError, KeyError, OSError, TypeError, RecursionError):
                warnings.append('Cannot load run ' + path.stem)
        items = examples.library() + graphs
        if self.initial:
            items = [self.initial] + [g for g in items if g != self.initial]
        return dict(graphs=items, runs=runs, warnings=warnings,
                    codex=('Guarded trial · 75% reserve · shared allowance risk' if
                           isinstance(self.invoke, codex_adapter.GuardedTrial) else 'ChatGPT · no spendable credits'))

    def advance(self, key, step):
        try:
            self.engine.advance(key, step=step)
            self.errors.pop(key, None)
        except Exception as error:
            self.errors[key] = 'Worker stopped. Inspect the journal. ' + type(error).__name__

    def request(self, op, data):
        graph.require(type(data) is dict, 'Expected a JSON object')
        if op == 'parse':
            return graph.validate(inspection.safe_numbers(graph.loads(data['raw'])))
        if op == 'status':
            if isinstance(self.invoke, codex_adapter.GuardedTrial):
                return self.invoke.status()
            return codex_adapter.status()
        if op == 'build':
            if data.get("mode") != "codex":
                return builder.local(data["graph"], data["intent"])
            return builder.propose(data['graph'], data['intent'], self.invoke)
        if op in ('save', 'pin', 'validate', 'start'):
            g = graph.validate(data['graph'])
            key = graph.digest(g)
            if op == 'save':
                with self.mutex:
                    target = self.library / (key + '.json')
                    tmp = target.with_suffix('.tmp')
                    tmp.write_bytes(graph.encode(g))
                    os.replace(tmp, target)
            if op != 'start':
                return dict(digest=key, effects=graph.effects(g), plan=inspection.summary(g))
            graph.require(data['grants'] == graph.effects(g), 'Review required permissions')
            graph.require(type(data.get('step', False)) is bool, 'Expected Boolean step')
            graph.require(('rawInputs' in data) != ('inputs' in data), 'Select one input format')
            inputs = (inspection.parse_inputs(g, data['rawInputs']) if 'rawInputs' in data
                      else inspection.safe_numbers(data['inputs']))
            occurrence = data.get('occurrence', secrets.token_hex(16))
            key, created = self.engine.create_once(g, inputs, data['grants'], occurrence, data.get('step', False))
            if created:
                self.pool.submit(self.advance, key, data.get('step', False))
            return dict(id=key, created=created)
        key = data['id']
        if op in ('decision', 'bundle'):
            if op == 'bundle':
                graph.require(data.get('confirmPrivate') is True, 'Confirm private download')
            return inspection.decision(self.engine.read(key), data['node'], data['token'],
                                       data['bundle'] if op == 'bundle' else None)
        if op == 'evidence':
            graph.require(data.get('confirmPrivate') is True, 'Confirm private download')
            data = packet.evidence(self.engine.read(key))
            packet.verify(data, packet.sha(data))
            return dict(data=base64.b64encode(data).decode(), sha256=packet.sha(data))
        if op == 'read':
            result = self.engine.read(key)
            if key in self.errors:
                result['workerWarning'] = self.errors[key]
            return result
        if op == 'action':
            command = data['command']
            if command == 'continue':
                graph.require(self.engine.read(key)['status'] == 'ready', 'Run is no longer ready')
                self.pool.submit(self.advance, key, False)
                return dict(id=key)
            if command == 'step':
                command = 'resume'
            result = self.engine.action(key, command, **{
                field: data.get(field, '') for field in ('node', 'token', 'note')})
            if command in ('resume', 'approve', 'revise', 'retry') and result['status'] != 'paused':
                self.pool.submit(self.advance, key, data['command'] == 'step')
            return dict(id=key)
        raise ValueError('Unknown operation')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, value, status=200, mime='application/json'):
        body = value if isinstance(value, bytes) else graph.encode(value)
        self.send_response(status)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; "
                         "connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self, write=False):
        host = '127.0.0.1:' + str(self.server.server_port)
        api = self.path.startswith('/api/')
        if (self.headers.get('Host') == host
                and (not api or secrets.compare_digest(
                    self.headers.get('X-Studio-Session', '').encode(), self.server.session.encode()))
                and self.headers.get('Sec-Fetch-Site') in (None, 'none', 'same-origin')
                and (not write or (self.headers.get('Origin') == 'http://' + host
                                   and self.headers.get('X-Clauck') == '1'
                                   and self.headers.get_content_type() == 'application/json'))):
            return True
        self.reply({'error': 'Local Studio requests only'}, 403)
        return False

    def do_GET(self):
        if not self.allowed():
            return
        if self.path == '/api/bootstrap':
            return self.reply(self.server.studio.bootstrap())
        name = 'index.html' if self.path == '/' else self.path[1:].split('?')[0]
        file = WEB / name
        if (re.fullmatch('[A-Za-z0-9_.-]+', name) and file.suffix in MIME and file.is_file()
                and not file.is_symlink()):
            return self.reply(file.read_bytes(), mime=MIME[file.suffix])
        self.reply({'error': 'Unknown resource'}, 404)

    def do_POST(self):
        if not self.allowed(True):
            return
        try:
            self.connection.settimeout(15)
            size = int(self.headers.get('Content-Length', '0'))
            graph.require(0 < size <= 4_100_000, 'Invalid request size')
            graph.require(self.path.startswith('/api/'), 'Unknown operation')
            data = graph.loads(self.rfile.read(size).decode())
            result = self.server.studio.request(self.path[5:], data)
        except codex_adapter.AdapterError as err:
            return self.reply(dict(error='Codex held · ' + err.code), 409)
        except OSError:
            return self.reply(dict(error='Cannot access local storage. Check permissions and available space.'), 500)
        except ValueError as err:
            return self.reply(dict(error=str(err)[:300]), 400)
        except (KeyError, TypeError, RecursionError, IndexError):
            return self.reply(dict(error='Invalid request structure'), 400)
        self.reply(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home', type=Path, default=HOME)
    parser.add_argument('--open', type=Path, help='Open a graph as a draft without running it')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--no-open', action='store_true')
    parser.add_argument('--guarded-trial', action='store_true',
                        help='Ask to use a shared Pro weekly allowance with a 75%% reserve')
    args = parser.parse_args()
    os.umask(0o077)
    route = None
    if args.guarded_trial:
        if not sys.stdin.isatty():
            parser.error('Guarded trials require an interactive private terminal')
        print('Use only a personal Pro account with auto-reload off. '
              'Other clients can exhaust shared allowance during a turn. '
              'Existing credits could then be spent. The CLI has no atomic credit lock.')
        if input('Type TRIAL to accept this session risk or press Return to stop. ') != 'TRIAL':
            return
        route = codex_adapter.GuardedTrial()
    initial = None
    if args.open:
        if not args.open.is_file() or args.open.is_symlink() or args.open.stat().st_size > graph.LIMIT:
            parser.error('Select a graph file up to 2 MB')
        try:
            initial = graph.validate(inspection.safe_numbers(graph.loads(args.open.read_bytes())))
        except (ValueError, RecursionError, TypeError):
            parser.error('Invalid graph file')
    studio = Studio(args.home, route, initial)
    with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
        server.studio = studio
        server.session = secrets.token_urlsafe(32)
        url = 'http://127.0.0.1:%d/#%s' % (server.server_port, server.session)
        if args.no_open:
            print(url, flush=True)
        else:
            print('Starting Studio. Keep this window open.', flush=True)
            if not webbrowser.open(url):
                raise RuntimeError('Browser did not open. Restart with --no-open in a private terminal.')
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print('Waiting for active worker checkpoints.', file=sys.stderr)
        finally:
            studio.pool.shutdown()


if __name__ == '__main__':
    main()
