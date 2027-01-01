import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class Preview(unittest.TestCase):
    def test_no_effects(self):
        script = Path(__file__).resolve().parents[1] / 'install.sh'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / 'home'
            home.mkdir()
            for name in ('git', 'claude', 'launchctl', 'curl', 'gh', 'open', 'mktemp'):
                tool = root / name
                tool.write_text('#!/bin/sh\ntouch "$HOME/attempt"\nexit 9\n')
                tool.chmod(0o700)
            for piped in (True, False):
                proc = subprocess.run(['/bin/bash', str(script), '--dry-run', '--yes']
                                      if not piped else ['/bin/bash', '-s', '--', '--dry-run', '--yes'],
                                      input=script.read_text() if piped else None,
                                      cwd=tmp, text=True, capture_output=True, timeout=8,
                                      env=dict(HOME=str(home), USER='preview', PATH=tmp+':/bin:/usr/bin'))
                self.assertEqual(list(home.iterdir()), [])
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn('Preview only', proc.stdout)
