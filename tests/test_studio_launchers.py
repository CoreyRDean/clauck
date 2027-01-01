"""Exercise both Studio entry points without a scheduler or provider."""
import hashlib
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INIT = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                   'params': {'protocolVersion': '2025-06-18'}}) + '\n'


class StudioLaunchers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.cli = self.home / '.local/bin/clauck'
        self.mcp = self.home / '.clauck/clauck-mcp'
        for path in (self.cli, self.mcp):
            path.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / 'lib' / path.name, path)
        self.stage = self.home / '.local/share/clauck/studio'
        self.stage.mkdir(parents=True)
        (self.mcp.parent / 'sizing.py').write_text('raise AssertionError("legacy import")')

    def call(self, launcher, *args, data=''):
        return subprocess.run([sys.executable, '-B', str(launcher), *args],
                              cwd=self.home, env={'HOME': str(self.home), 'PATH': str(self.home),
                                                  'PYTHONPATH': str(self.home)},
                              input=data, text=True, capture_output=True, timeout=10)

    def test_staged(self):
        (self.home / 'bait.py').write_text('raise AssertionError("ambient import")')
        for launcher, name in ((self.cli, 'cli'), (self.mcp, 'mcp')):
            with self.subTest(name=name):
                (self.stage / (name + '.py')).write_text(
                    'import json, sys, importlib.util\n'
                    'assert importlib.util.find_spec("bait") is None\n'
                    'print(json.dumps([__file__, sys.argv[1:], sys.stdin.read()]))\n'
                    'sys.exit(3)\n')
                args = ['--home', 'space ; $HOME'] if name == 'cli' else []
                result = self.call(launcher, 'studio', *args, data='line\n')
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertEqual(json.loads(result.stdout),
                                 [str(self.stage / (name + '.py')), args, 'line\n'])

    def test_incomplete_stage(self):
        for launcher in (self.cli, self.mcp):
            result = self.call(launcher, 'studio')
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, '')
            self.assertIn('Studio', result.stderr)
            self.assertNotIn('Traceback', result.stderr)

    def test_bundle_fallback(self):
        # Replace only the hard-coded app path and the external codesign check.
        app = self.home / 'Applications/Clauck Studio.app'
        studio = app / 'Contents/Resources/studio'
        studio.mkdir(parents=True)
        (app / 'Contents/Info.plist').write_bytes(plistlib.dumps({
            'CFBundleIdentifier': 'org.clauck.studio.preview', 'ClauckLocalUpdate': True}))
        self.stage.rmdir()
        source = self.mcp.read_text().replace('Path("/Applications/Clauck Studio.app")',
                                               'Path(' + repr(str(app)) + ')')
        fake = ('def verify(cmd, **kwargs):\n'
                '    assert cmd == ["/usr/bin/codesign", "--verify", "--deep", "--strict", '
                + repr(str(app)) + ']\n'
                '    assert kwargs["check"] and kwargs["stdin"] == subprocess.DEVNULL\n')
        self.mcp.write_text(source.replace('def _app_sources', fake + 'def _app_sources')
                            .replace('subprocess.run(["/usr/bin/codesign"', 'verify(["/usr/bin/codesign"'))
        manifest = ''
        for name in ('cli', 'mcp', 'graph'):
            payload = ('print("' + name + '")').encode()
            (studio / (name + '.py')).write_bytes(payload)
            manifest += hashlib.sha256(payload).hexdigest() + '  studio/' + name + '.py\n'
        (studio.parent / 'SHA256SUMS').write_text(manifest)
        for launcher, name in ((self.cli, 'cli'), (self.mcp, 'mcp')):
            result = self.call(launcher, 'studio')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), name)
        for file in ('extra.py', 'graph.py'):
            target = studio / file
            target.write_text('print("unverified")')
            result = self.call(self.cli, 'studio')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('No verified Studio app', result.stderr)
            self.assertEqual(result.stdout, '')
            target.unlink()

    def test_source_and_legacy(self):
        cli = ROOT / 'lib/clauck'
        mcp = ROOT / 'lib/clauck-mcp'
        result = self.call(cli, 'studio', '--help')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('clauck studio run', result.stdout)
        (self.mcp.parent / 'sizing.py').unlink()
        self.assertIn('clauck fire', self.call(cli, '--help').stdout)
        for launcher, args, server in ((mcp, [], 'clauck'), (mcp, ['studio'], 'clauck-studio'),
                                       (cli, ['studio', 'mcp'], 'clauck-studio')):
            result = self.call(launcher, *args, data=INIT)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['result']['serverInfo']['name'], server)


if __name__ == "__main__":
    unittest.main()
