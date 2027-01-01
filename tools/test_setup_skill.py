"""Exercise only the guide in isolated synthetic projects, never a live installation."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('setup_skill', SOURCE / 'setup_skill.py')
skill = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(skill)


def snapshot(root):
    def entry(p):
        st = p.lstat()
        data = (os.readlink(p) if p.is_symlink() else
                hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else '')
        return st.st_ino, stat.S_IMODE(st.st_mode), data
    return {p.relative_to(root): entry(p) for p in root.rglob('*')}


class Guide(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory(prefix='Clauck guide ')
        self.addCleanup(private.cleanup)
        self.home = Path(private.name).resolve()
        self.project = self.home / 'Project name'
        (self.project / '.git').mkdir(parents=True)
        env = patch.dict(os.environ, HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.target = self.project / '.agents/skills/clauck'

    def put(self, name, value='User content'):
        file = self.home / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(value)
        return file

    def call(self, *args, code=0):
        cmd = [sys.executable, '-ISB', str(SOURCE / 'setup_skill.py'), *args]
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=self.home, env={'HOME': str(self.home), 'PATH': '/usr/bin:/bin'})
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_help_inspection_unsupported_host_and_missing_scope_leave_nothing(self):
        before = snapshot(self.home)
        self.assertIn(b'Clauck Studio', self.call('--help'))
        self.assertEqual('available', json.loads(self.call('--host', 'codex', '--user'))['status'])
        self.call('install', '--host', 'desktop', '--user', code=2)
        self.call('install', '--host', 'claude', code=2)
        self.call('install', '--host', 'codex', '--project', '.', code=2)
        self.call('install', '--host', 'codex', '--project', str(self.home), code=2)
        self.call('verify', '--host', 'claude', '--user', code=2)
        self.assertEqual(before, snapshot(self.home))

    def test_clean_each_host_and_scope_reuse_verified_files_offline(self):
        for host, folder in skill.HOSTS.items():
            for project in [self.project, None]:
                with self.subTest(host=host, project=project is not None):
                    target = (project or self.home) / folder / 'skills/clauck'
                    args = ['--host', host, *(['--project', str(project)] if project else ['--user'])]
                    first = json.loads(self.call('install', *args))
                    self.assertEqual('installed', first['status'])
                    self.assertEqual(str(target / 'SKILL.md'), first['file'])
                    self.assertIn('conversation', (target / 'SKILL.md').read_text())
                    before = snapshot(self.home)
                    for verb in ['install', 'verify', 'inspect']:
                        self.assertEqual(dict(first, status='verified'), json.loads(self.call(verb, *args)))
                    release = first['release']
                    checker = [sys.executable, '-ISB', str(target / 'scripts/review.pyz')]
                    label = subprocess.check_output(checker + ['--version'], cwd=self.home).decode()
                    self.assertIn('{} (build {})'.format(release['version'], release['build']), label)
                    report = json.loads(subprocess.check_output(checker + ['assets/title.json'], cwd=target))
                    self.assertEqual(([], 0, 8), (report['effects'], report['plan']['turns'],
                                                  report['plan']['expanded']))
                    self.assertEqual(snapshot(self.home), before)
        self.assertFalse((self.home / '.clauck').exists())
        self.assertFalse((self.home / 'Library').exists())

    def test_verify_already_installed_project_after_personal_setup(self):
        skill.setup('install', 'codex', self.project)
        skill.setup('install', 'codex')
        before = snapshot(self.home)
        for verb in ('inspect', 'install', 'verify'):
            verified = skill.setup(verb, 'codex', self.project)
            self.assertEqual('verified', verified['status'])
            self.assertTrue(verified['otherScope'])
        self.assertEqual(before, snapshot(self.home))

    def test_project_must_not_refer_to_home_by_an_alias(self):
        alternate = self.home.with_name(self.home.name.swapcase())
        for candidate in [self.home] + ([alternate] if alternate.exists() else []):
            with self.assertRaises(ValueError):
                skill.setup('install', 'claude', candidate)
        self.assertFalse((self.home / '.claude').exists())

    def test_old_scheduler_can_add_a_catalog_after_personal_skill_install(self):
        info = skill.setup('install', 'claude')
        before = snapshot(self.home)
        index = self.put('.claude/skills/clauck/marketplace/index.json', '{"jobs":[]}')
        result = skill.setup('verify', 'claude')
        self.assertTrue(result['separateCache'])
        self.assertEqual(info['manifest'], result['manifest'])
        after = snapshot(self.home)
        self.assertTrue(all(after[name] == value for name, value in before.items()))
        self.put(index.parent / 'SKILL.md')
        with self.assertRaises(ValueError):
            skill.setup('verify', 'claude')

    def test_installed_manual_links_and_headings_resolve_offline(self):
        skill.setup('install', 'codex', self.project)
        seen = 0
        for file in self.target.rglob('*.md'):
            for href in re.findall(r'\]\(([^)]+)\)', file.read_text()):
                if href.startswith('https://'):
                    continue
                name, _, fragment = href.partition('#')
                dest = (file.parent / name).resolve() if name else file
                self.assertTrue(dest.is_relative_to(self.target) and dest.is_file(), href)
                if fragment:
                    anchors = [s.strip('# ').lower().replace(' ', '-') for s in
                               dest.read_text().splitlines() if s.startswith('#')]
                    self.assertIn(fragment, anchors)
                seen += 1
        self.assertGreaterEqual(seen, 12)

    def test_existing_scheduler_cache_plugin_and_custom_job_stay_intact(self):
        for item in ('.claude/settings.json', '.claude/plugins/cache/clauck/plugin.json',
                     '.claude/skills/clauck/marketplace/index.json', '.clauck/heartbeat.md',
                     '.local/bin/clauck', '.claude/skills/other/SKILL.md', '.claude/hooks/my-script'):
            self.put(item)
        before = snapshot(self.home)
        with self.assertRaisesRegex(ValueError, 'cache'):
            skill.setup('install', 'claude')
        self.assertEqual(before, snapshot(self.home))
        self.assertEqual('installed', skill.setup('install', 'claude', self.project)['status'])
        after = snapshot(self.home)
        self.assertTrue(all(after[name] == value for name, value in before.items()))
        self.assertTrue(all(str(k).startswith('Project name/.claude/') or
                            str(k) == 'Project name/.claude' for k in after.keys() - before.keys()))

    def test_custom_name_command_and_user_scope_collision(self):
        for host, loc in [('codex', self.target / 'SKILL.md'), ('claude', '.claude/commands/clauck.md'),
                          ('codex', '.codex/skills/clauck/SKILL.md'),
                          ('claude', '.claude/skills/clauck/SKILL.md')]:
            with self.subTest(path=loc):
                self.put(loc)
                previous = snapshot(self.home)
                with self.assertRaises(ValueError):
                    skill.setup('install', host, self.project)
                self.assertEqual(previous, snapshot(self.home))

    def test_missing_changed_extra_and_linked_files_do_not_get_replaced(self):
        skill.setup('install', 'codex', self.project)
        target = self.target / 'SKILL.md'
        data = target.read_bytes()
        def keep():
            before = snapshot(self.home)
            with self.assertRaises((OSError, ValueError)):
                skill.setup('install', 'codex', self.project)
            self.assertEqual(before, snapshot(self.home))
        target.unlink()
        keep()
        target.write_bytes(data + b'# local')
        keep()
        target.write_bytes(data)
        os.link(target, self.home / 'hardlink')
        keep()
        (self.home / 'hardlink').unlink()
        target.unlink()
        target.symlink_to(self.put('other'))
        keep()
        target.unlink()
        target.write_bytes(data)
        self.put(self.target / 'custom')
        keep()

    def test_refuse_linked_directory_and_unsafe_permissions(self):
        base = self.project / '.agents'
        base.symlink_to(self.home)
        previous = snapshot(self.home)
        with self.assertRaises(OSError):
            skill.setup('install', 'codex', self.project)
        self.assertEqual(previous, snapshot(self.home))
        base.unlink()
        base.mkdir()
        base.chmod(0o777)
        previous = snapshot(self.home)
        with self.assertRaises(ValueError):
            skill.setup('install', 'codex', self.project)
        self.assertEqual(previous, snapshot(self.home))

    def test_interruption_before_and_after_publish(self):
        with patch.object(skill, 'unique_move', side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                skill.setup('install', 'codex', self.project)
        self.assertFalse(self.target.exists())
        self.assertEqual([], list(self.target.parent.iterdir()))
        self.assertEqual('available', skill.setup('inspect', 'codex', self.project)['status'])
        publish = skill.unique_move
        def finish_then_interrupt(*args):
            publish(*args)
            raise InterruptedError
        with patch.object(skill, 'unique_move', side_effect=finish_then_interrupt):
            with self.assertRaises(InterruptedError):
                skill.setup('install', 'codex', self.project)
        before = snapshot(self.home)
        self.assertEqual('verified', skill.setup('verify', 'codex', self.project)['status'])
        self.assertEqual('verified', skill.setup('install', 'codex', self.project)['status'])
        self.assertEqual(before, snapshot(self.home))

    def test_publish_race_does_not_replace_even_an_empty_directory(self):
        publish = skill.unique_move
        inode = []
        def appear(*args):
            self.target.mkdir()
            inode.append(self.target.stat().st_ino)
            publish(*args)
        with patch.object(skill, 'unique_move', side_effect=appear):
            with self.assertRaises(FileExistsError):
                skill.setup('install', 'codex', self.project)
        self.assertEqual(inode, [self.target.stat().st_ino])
        self.assertEqual([], list(self.target.iterdir()))


if __name__ == '__main__':
    unittest.main()
