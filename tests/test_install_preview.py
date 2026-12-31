"""An installer preview must finish before any operation that changes the Mac."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

INSTALL = Path(__file__).resolve().parents[1] / "install.sh"


def snapshot(root):
    return {str(p.relative_to(root)): (p.stat().st_mode, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


class InstallPreview(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.base = Path(private.name)
        self.home = self.base / "Test Home"
        self.home.mkdir()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.calls = self.base / "calls"
        for name in ("claude", "launchctl", "git", "curl", "gh", "open"):
            executable = self.bin / name
            executable.write_text('#!/bin/bash\necho "$0" >> "$CALLS"\nexit 73\n')
            executable.chmod(0o700)
        self.env = dict(PATH=str(self.bin) + ":/usr/bin:/bin:/usr/sbin:/sbin",
                        HOME=str(self.home), USER="preview_test", CALLS=str(self.calls),
                        PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(self.base))

    def run_case(self, *flags, piped=False, code=0):
        before = snapshot(self.base)
        source = ["-s", "--"] if piped else [str(INSTALL)]
        cmd = ["/bin/bash", *source, "--dry-run", *flags]
        result = subprocess.run(cmd, cwd=self.base, env=self.env, text=True,
                                input=INSTALL.read_text() if piped else "", capture_output=True)
        self.assertEqual(snapshot(self.base), before)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout + result.stderr

    def test_new_install(self):
        out = self.run_case("--yes")
        self.assertIn("LaunchAgent", out)
        self.assertIn("heartbeat", out)
        self.assertIn("Preview complete", out)
        self.assertNotIn("loaded: ", out)

    def test_upgrade_preserves_existing_work(self):
        for name in (".claude/skills/clauck/SKILL.md", ".claude/scheduled-jobs/old.md",
                     ".claude/settings.json", ".clauck/heartbeat.md",
                     "Library/LaunchAgents/com.preview_test.claude-scheduler.plist"):
            target = self.home / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("{}")
        trigger = self.home / ".clauck/trigger-job.sh"
        trigger.write_text('#!/bin/bash\necho "heartbeat" >> "$CALLS"\nexit 72\n')
        trigger.chmod(0o700)
        out = self.run_case("--no-mcp", "--channel=nightly")
        self.assertIn("Migrate jobs", out)
        self.assertIn("Skip plugin registration", out)
        self.assertIn("nightly", out)

    def test_stdin_has_no_repository_clone(self):
        self.assertIn("Preview complete", self.run_case(piped=True))

    def test_invalid_channel_still_rejected(self):
        self.assertIn("invalid --channel", self.run_case("--channel=other", code=2))


if __name__ == "__main__":
    unittest.main()
