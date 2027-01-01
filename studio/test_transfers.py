"""Local-only import tests. There is no scheduler registration or account probe."""
from contextlib import redirect_stdout
from concurrent.futures import ThreadPoolExecutor
import copy
import hashlib
import io
import json
import plistlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import activity
import app
import bridge
import cli
import examples
import graph
import studio_launcher as launcher
import transfers


def sample(data=b'Old run\n=== exit_code=0 ===\n'):
    sha = hashlib.sha256(data).hexdigest()
    g = examples.library()[0]
    entry = dict(key='notes', name=g['name'], pin=graph.digest(g), note='Inspect before running.',
                 cron='0 9 * * 1', timezone='America/Chicago')
    row = dict(key='notes', kind='log', name='notes.log', bytes=len(data), sha256=sha,
               time=1700000000, exit=0)
    return dict(format=1, label='Older Cycles', items=[entry], records=[row],
                settings=['Imported times are off.']), {sha: data}


class Transfers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.index, self.objects = sample()
        self.sha = next(iter(self.objects))
        self.model = Mock(side_effect=AssertionError('No model route'))
        self.studio = app.Studio(self.home, invoke=self.model)
        self.addCleanup(self.model.assert_not_called)
        self.addCleanup(self.studio.stop)

    def install(self):
        return transfers.install(self.home, self.index, self.objects)

    def test_import_and_metadata_never_activate(self):
        key = self.install()
        self.assertEqual(transfers.verify(self.home, key), 1)
        self.assertEqual(self.install(), key)
        self.assertEqual(self.studio.request('schedule-list', {})['schedules'], [])
        service = self.studio.workspace.schedules
        self.assertFalse(service.path.exists())
        self.assertEqual(list(self.studio.runs.iterdir()), [])
        data = self.studio.request('transfer-list', {})
        item = data['batches'][0]['items'][0]
        self.assertEqual((item['logs'], item['files'], item['cron']), (1, 1, '0 9 * * 1'))
        self.assertEqual(data['unreadable'], 0)
        args = dict(batch=key, key='notes')
        rows = self.studio.request('transfer-history', args)
        self.assertEqual(rows['records'][0]['exit'], 0)
        self.assertNotIn('Old run', repr([data, rows]))
        view = dict(batch=key, id=0, sha256=self.sha)
        with self.assertRaises(ValueError):
            self.studio.request('transfer-preview', view)
        self.assertEqual(self.studio.request('transfer-preview', view, local_log=True)['text'].encode(),
                         self.objects[self.sha])
        for actor in ('cli', 'mcp'):
            session = bridge.Session(home=self.home, actor=actor)
            self.addCleanup(session.close)
            with self.assertRaises(ValueError):
                session.call('transfer-preview', dict(view, local_log=True))
            self.assertNotIn('transfer-preview', [op['name'] for op in session.capabilities()])
            self.assertEqual(session.call('transfer-list', {}), data)
            self.assertEqual(session.call('transfer-history', args), rows)
            self.assertEqual(session.call('transfer-verify', dict(batch=key)), dict(verified=1))
        self.assertFalse(service.path.exists())

    def test_import_activity_has_specific_labels_without_file_details(self):
        key = self.install()
        agent = bridge.Session(home=self.home, actor='mcp')
        self.addCleanup(agent.close)
        for name, args in [('transfer-list', {}), ('transfer-history', dict(batch=key, key='notes')),
                           ('transfer-verify', dict(batch=key))]:
            agent.call(name, args)
        with self.assertRaises(ValueError):
            agent.call('transfer-verify', dict(batch='f' * 64))
        history = activity.snapshot(self.home)
        self.assertFalse(history['partial'])
        self.assertCountEqual([(e['operation'], e['status']) for e in history['events']], [
            ('transfer-list', 'succeeded'), ('transfer-history', 'succeeded'),
            ('transfer-verify', 'succeeded'), ('transfer-verify', 'failed')])
        for e in history['events']:
            self.assertEqual(set(e), {'actor', 'operation', 'status', 'session_id', 'request_id', 'timestamp'})
        for private in (key, self.sha, 'notes', 'Old run', 'f' * 64):
            self.assertNotIn(private, repr(history))

    def test_import_summary_counts_files_with_or_without_logs(self):
        self.index['items'][0]['name'] = 'Résumé · Notes'
        self.index['items'].append(dict(key='prefs', name='Saved preferences', pin=None,
                                        cron=None, timezone=None, note='Read only.'))
        entry = dict(self.index['records'][0], key='prefs', kind='settings', name='preferences', exit=None)
        self.index['records'].append(entry)
        self.install()
        out = io.StringIO()
        with redirect_stdout(out), patch('sys.stdin', io.StringIO('{}')):
            self.assertEqual(cli.main(['transfer-list', '--summary', '--home', str(self.home)]), 0)
        lines = out.getvalue().splitlines()
        self.assertTrue(any('Résumé · Notes' in line and '1 file' in line and '1 log' in line for line in lines))
        settings = next(line for line in lines if 'Saved preferences' in line)
        self.assertIn('1 file', settings)
        self.assertNotIn('0 logs', settings)
        self.assertNotIn('Old run', out.getvalue())

    def test_crash_then_concurrent_idempotent_install(self):
        with patch.object(transfers.os, 'rename', side_effect=OSError('Synthetic interruption')):
            with self.assertRaises(OSError):
                self.install()
        self.assertEqual(transfers.batches(self.home), dict(batches=[], unreadable=0))
        with ThreadPoolExecutor(max_workers=4) as pool:
            keys = list(pool.map(lambda _: self.install(), range(4)))
        self.assertEqual(len(set(keys)), 1)
        self.assertEqual(len(list((self.home / 'transfers').iterdir())), 1)

    def test_reject_unbound_records_and_tampering(self):
        key = self.install()
        file = self.home / 'transfers' / key / 'objects' / self.sha
        for edit in (dict(batch='../'), dict(batch='1' * 64), dict(id=-1), dict(id=False),
                     dict(id=1), dict(sha256='0' * 64), dict(path='sensitive.txt')):
            view = dict(batch=key, id=0, sha256=self.sha)
            view.update(edit)
            with self.assertRaises((ValueError, OSError)):
                transfers.preview(self.home, view)
        file.write_bytes(b'tampered')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(file.read_bytes(), b'tampered')
        file.unlink()
        original = self.home / 'copy'
        original.write_bytes(self.objects[self.sha])
        file.symlink_to(original)
        with self.assertRaises((ValueError, OSError)):
            transfers.verify(self.home, key)
        (file.parent.parent / 'index.json').write_bytes(b'{}')
        self.assertEqual(transfers.batches(self.home), dict(batches=[], unreadable=1))

    def test_only_bounded_validated_receipts(self):
        for edit in (dict(bytes=9), dict(key='other'), dict(sha256='../../local'), dict(exit=True),
                     dict(name='x\ncontrol'), dict(kind='approval'), dict(automatic=True)):
            index = copy.deepcopy(self.index)
            index['records'][0].update(edit)
            with self.assertRaises(ValueError):
                transfers.install(self.home, index, self.objects)
        self.assertFalse((self.home / 'transfers').exists())
        for data in (b'\xff', b'Bearer ' + b'a' * 25):
            index, objects = sample(data)
            key = transfers.install(self.home, index, objects)
            with self.assertRaises(ValueError):
                transfers.preview(self.home, dict(batch=key, id=0, sha256=next(iter(objects))))

    def test_command_release_requires_explicit_pair_of_manifests(self):
        channel = self.home / 'updates'
        channel.mkdir(mode=0o700)
        receipt = channel / 'command-install.json'
        paths = [self.home / 'window/studio', self.home / 'tools/studio']
        for folder in paths:
            folder.mkdir(parents=True)
            (folder.parent / 'SHA256SUMS').write_bytes(folder.parent.name.encode())
            (folder / 'transfers.py').touch()
        window = (paths[0], {'CFBundleVersion': '14'})
        active = (paths[1], {'CFBundleVersion': '15'})
        pin = dict(window=hashlib.sha256(b'window').hexdigest(),
                   commands=hashlib.sha256(b'tools').hexdigest(), archive='4' * 64)
        with patch.object(launcher, 'verified', return_value=window) as verify:
            with self.assertRaises(ValueError):
                launcher.command_source(launcher.APP, channel)
            self.assertEqual(verify.call_count, 1)
        receipt.write_text(json.dumps(pin))
        receipt.chmod(0o600)
        with patch.object(launcher, 'verified', side_effect=[window, active]) as verify:
            self.assertEqual(launcher.command_source(launcher.APP, channel), active)
            self.assertEqual(verify.call_args.args[0], channel / ('4' * 64 + '.app'))
        with patch.object(launcher, 'verified', return_value=active) as verify:
            self.assertEqual(launcher.command_source(launcher.APP, channel), active)
            self.assertEqual(verify.call_count, 1)
        for edit in (dict(archive='../app'), dict(commands='0' * 64), dict(window='e' * 64)):
            receipt.write_text(json.dumps(dict(pin, **edit)))
            with patch.object(launcher, 'verified', side_effect=[window, active]):
                with self.assertRaises(ValueError):
                    launcher.command_source(launcher.APP, channel)
        receipt.chmod(0o644)
        with patch.object(launcher, 'verified', return_value=active):
            with self.assertRaises(ValueError):
                launcher.command_source(launcher.APP, channel)

    def test_no_fallback_on_bundle_change(self):
        root = self.home / 'Studio.app'
        resources = root / 'Contents/Resources'
        (resources / 'studio').mkdir(parents=True)
        meta = dict(CFBundleIdentifier='org.clauck.studio.preview', CFBundleExecutable='ClauckStudio',
                    ClauckLocalUpdate=True, CFBundleShortVersionString='0.1.14', CFBundleVersion='15')
        (resources.parent / 'Info.plist').write_bytes(plistlib.dumps(meta))
        lines = []
        for name in ('studio/cli.py', 'studio/mcp.py', 'studio/foreground_access.py'):
            (resources / name).write_bytes(b'fixture')
            lines.append(hashlib.sha256(b'fixture').hexdigest() + '  ' + name)
        (resources / 'SHA256SUMS').write_text('\n'.join(lines))
        with patch.object(launcher.subprocess, 'run') as verify:
            self.assertEqual(launcher.verified(root), (resources / 'studio', meta))
            self.assertEqual(verify.call_args.args[0][0], '/usr/bin/codesign')
            (resources / 'studio/cli.py').write_bytes(b'changed')
            with self.assertRaises(ValueError):
                launcher.verified(root)
            (resources / 'studio/cli.py').write_bytes(b'fixture')
            (resources / 'studio/other.py').symlink_to(resources / 'studio/mcp.py')
            with self.assertRaises(ValueError):
                launcher.verified(root)
        with patch.object(launcher, 'APP', self.home / 'missing'), patch.object(launcher.os, 'execv') as run:
            with self.assertRaises(SystemExit):
                launcher.main()
            run.assert_not_called()

    def test_log_alias_preserves_workspace_or_fails_closed(self):
        for name in ('logs', 'history', 'inspect'):
            for options in (['--home', '/tmp/Some Folder'], ['--home=/tmp/Some Folder']):
                self.assertEqual(launcher.arguments('clauck', [name, *options]),
                                 ['transfer-list', '--summary', '--home', '/tmp/Some Folder'])
                self.assertEqual(launcher.arguments('clauck', [name, *options, 'notes', '--json']),
                                 ['import-records', 'notes', '--home', '/tmp/Some Folder', '--json'])
            for extra in (['--home'], ['--home', '--json'], ['--home='], ['--home=a', '--home', 'b'],
                          ['one', 'two'], ['--send-codex']):
                with self.assertRaises(ValueError):
                    launcher.arguments('clauck', [name, *extra])

    def test_cli_aliases_and_receipts(self):
        self.install()
        for args, expected in [(['list'], b'nodes'), (['imports'], b'notes'), (['schedules'], b'No schedules'),
                               (['logs', 'notes'], b'exit 0'), (['logs', 'notes', '--json'], b'notes.log')]:
            out = io.StringIO()
            with redirect_stdout(out), patch('sys.stdin', io.StringIO('{}')):
                self.assertEqual(cli.main(launcher.arguments('clauck', args + ['--home', str(self.home)])), 0)
            self.assertIn(expected, out.getvalue().encode())
            self.assertNotIn('Old run', out.getvalue())
            if '--json' in args:
                self.assertEqual(json.loads(out.getvalue())['records'][0]['sha256'], self.sha)
        for args in ([], ['studio']):
            self.assertEqual(launcher.arguments('clauck-mcp', args), ['mcp'])
        self.assertEqual(launcher.arguments('clauck', ['mcp']), ['mcp'])
        self.assertEqual(launcher.arguments('clauck', ['status']), ['provider', '--summary'])
        self.assertEqual(launcher.arguments('clauck', ['studio', 'provider']), ['provider'])
        for key in ('fire', 'trigger', 'resume', 'update', 'install', 'doctor'):
            with self.assertRaises(ValueError):
                launcher.arguments('clauck', [key, 'notes'])


if __name__ == '__main__':
    unittest.main()
