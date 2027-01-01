import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest


RUNNER = Path(__file__).resolve().parent.parent / 'lib' / 'run-job.sh'
ZSH = shutil.which('zsh')


@unittest.skipUnless(ZSH, 'zsh required')
class HistorySpec(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / '.clauck'
        self.root.mkdir(mode=0o700)
        self.logs = self.root / 'logs'
        self.prompt = self.root / 'sample.md'

    def invoke(self, receipt=None):
        self.assertFalse((self.root / 'prompt.md').exists())
        env = {'HOME': str(self.home), 'ZDOTDIR': str(self.home),
               'PATH': '/usr/bin:/bin', 'CLAUDE_JOB_NAME': 'sample',
               'CLAUDE_JOB_PATH': str(self.prompt), 'LC_ALL': 'C'}
        if receipt:
            env['CLAUCK_LOG_RECEIPT'] = receipt
        return subprocess.run(
            [ZSH, '-f', str(RUNNER)], cwd=self.home, env=env,
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=15, umask=0o022).returncode

    def seed(self, directory, index, name='sample'):
        path = directory / f'{name}-20000101T000000Z-{index + 1000}.log'
        path.write_text(f'original {index}', encoding='utf-8')
        stamp = 1000000000 + index
        os.utime(path, (stamp, stamp))
        return path

    def history(self):
        return set(self.root.glob('*.log')) | set(self.logs.glob('*.log'))

    def check_new(self, before, reason):
        added = self.history() - before
        self.assertEqual(len(added), 1)
        path = added.pop()
        self.assertEqual(path.parent, self.logs)
        self.assertRegex(path.name, r'^sample-\d{8}T\d{6}Z-\d+\.log$')
        self.assertFalse(self.logs.is_symlink())
        self.assertFalse(path.is_symlink())
        self.assertEqual(stat.S_IMODE(self.logs.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        text = path.read_text(encoding='utf-8')
        self.assertIn('stage=init', text)
        self.assertIn('preflight_fail: ' + reason, text)
        self.assertNotIn('stage=resolved', text)
        return path

    def test_missing_prompt_preserves_legacy_log(self):
        old = self.seed(self.root, 1)
        self.assertEqual(self.invoke(), 3)
        new = self.check_new({old}, 'prompt file not found:')
        self.assertEqual(self.history(), {old, new})
        self.assertEqual(old.read_bytes(), b'original 1')

    def test_heartbeat_receipt_is_on_third_line_of_new_log_only(self):
        old = self.seed(self.root, 1)
        self.assertEqual(self.invoke('this-attempt'), 3)
        new = self.check_new({old}, 'prompt file not found:')
        self.assertEqual(new.read_text().splitlines()[2], 'attempt=this-attempt')
        self.assertEqual(old.read_text(), 'original 1')

    def test_missing_global_prompt(self):
        self.prompt.touch()
        self.assertEqual(self.invoke(), 4)
        self.check_new(set(), 'global prompt not found:')

    def test_rotation_in_new_directory_only_by_mtime(self):
        self.logs.mkdir(mode=0o700)
        dirs = (self.root, self.logs)
        jobs = [self.seed(self.logs, i+20000000) for i in range(104)]
        legacy = {self.seed(self.root, i) for i in range(9)}
        others = {self.seed(d, -i, name) for i, d in enumerate(dirs, 1)
                  for name in ('sample-extra', 'sample-2', 'unrelated')} | legacy
        before = {p: p.read_bytes() for p in set(jobs) | others}
        self.assertEqual(self.invoke(), 3)
        new = self.check_new(set(before), 'prompt file not found:')
        retained = set(jobs[-99:]) | others
        self.assertEqual(self.history(), retained | {new})
        self.assertEqual(len(self.history() - others), 100)
        for path in retained:
            self.assertEqual(path.read_bytes(), before[path])

    def test_symlink_log_directory_cannot_redirect_writes_or_rotation(self):
        target = self.home / 'decoy'
        target.mkdir(mode=0o755)
        for i in range(101):
            self.seed(target, i)
        before = {p: p.read_bytes() for p in target.iterdir()}
        mode = target.stat().st_mode
        self.logs.symlink_to(target, target_is_directory=True)
        self.assertGreater(self.invoke(), 0)
        self.assertEqual({p: p.read_bytes() for p in target.iterdir()}, before)
        self.assertEqual(target.stat().st_mode, mode)
        self.assertEqual(list(self.root.glob('*.log')), [])


if __name__ == '__main__':
    unittest.main()
