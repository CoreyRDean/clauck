"""Only temporary home directories. Do not load plugins, jobs or services."""
import hashlib
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


catalog = load(ROOT / 'lib/marketplace_cache.py')
skill = load(ROOT / 'tools/setup_skill.py')


class Catalog(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.root = Path(owner.name).resolve()
        self.home = self.root / 'home'
        self.project = self.home / 'Project'
        (self.project / '.git').mkdir(parents=True)
        self.source = self.root / 'marketplace'
        self.source.mkdir()
        (self.source / 'index.json').write_text('[]')
        (self.source / 'example.md').write_text('first')
        self.path = self.home / '.claude/skills/clauck'
        self.cache = self.path / 'marketplace'
        home = patch.dict(os.environ, HOME=str(self.home))
        home.start()
        self.addCleanup(home.stop)

    def install(self):
        return catalog.install(self.home, self.source)

    def test_studio_first(self):
        before = skill.setup('install', 'claude')
        self.install()
        self.assertIn('already current', self.install())
        after = skill.setup('install', 'claude')
        self.assertTrue(after['separateCache'])
        self.assertEqual(after['status'], 'verified')
        self.assertEqual(before['manifest'], after['manifest'])
        self.assertEqual((self.cache / 'example.md').read_text(), 'first')

    def test_group_writable_checkout_stays_outside_personal_guide(self):
        skill.setup('install', 'claude')
        self.source.chmod(0o775)
        index = self.source / 'index.json'
        index.chmod(0o664)
        self.install()
        self.assertEqual(self.cache.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.cache / 'index.json').stat().st_mode & 0o777, 0o600)
        self.assertEqual(index.stat().st_mode & 0o777, 0o664)
        self.assertEqual(self.source.stat().st_mode & 0o777, 0o775)
        self.assertEqual(skill.setup('verify', 'claude')['status'], 'verified')

    def test_scheduler_first(self):
        self.install()
        stamp = (self.cache / catalog.STAMP).read_bytes()
        with self.assertRaisesRegex(ValueError, 'cache'):
            skill.setup('install', 'claude')
        self.assertEqual(skill.setup('install', 'claude', self.project)['status'], 'installed')
        self.assertEqual(skill.setup('verify', 'claude', self.project)['status'], 'verified')
        self.assertFalse((self.path / 'SKILL.md').exists())
        self.assertEqual((self.cache / catalog.STAMP).read_bytes(), stamp)
        self.assertIn('already current', self.install())

    def test_updated_catalog_keeps_prior_copy(self):
        self.install()
        (self.source / 'example.md').write_text('second')
        self.assertIn('updated', self.install())
        previous, = self.home.glob('.claude/.clauck-marketplace-*/previous')
        self.assertEqual((previous / 'example.md').read_text(), 'first')
        self.assertEqual((self.cache / 'example.md').read_text(), 'second')
        self.assertIn('already current', self.install())

    def test_local_addition_and_missing_stamp(self):
        self.install()
        note = self.cache / 'owner.md'
        note.write_text('local changes')
        with self.assertRaisesRegex(ValueError, 'local changes'):
            self.install()
        (self.cache / catalog.STAMP).unlink()
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.install()
        self.assertEqual(note.read_text(), 'local changes')

    def test_custom_skill_even_with_checksum(self):
        self.path.mkdir(parents=True)
        guide = self.path / 'SKILL.md'
        guide.write_text('Custom')
        digest = hashlib.sha256(guide.read_bytes()).hexdigest()
        (self.path / 'SHA256SUMS').write_text(digest + '  SKILL.md\n')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(guide.read_text(), 'Custom')
        self.assertFalse(self.cache.exists())

    def test_linked_ancestors_and_target(self):
        other = self.root / 'elsewhere'
        other.mkdir()
        for link in (self.home / '.claude', self.home / '.claude/skills', self.path, self.cache):
            link.parent.mkdir(exist_ok=True, parents=True)
            link.symlink_to(other, target_is_directory=True)
            with self.assertRaises(ValueError):
                self.install()
            self.assertEqual(list(other.iterdir()), [])
            self.assertTrue(link.is_symlink())
            link.unlink()

    def test_unsafe_catalog(self):
        for name in ('SKILL.md', 'nested/skill.md'):
            file = self.source / name
            file.parent.mkdir(exist_ok=True)
            file.write_text('not a job')
            with self.assertRaises(ValueError):
                self.install()
            file.unlink()
        (self.source / 'job.md').symlink_to(self.source / 'example.md')
        with self.assertRaises(ValueError):
            self.install()
        self.assertFalse(self.cache.exists())

    def test_interrupted_publish_restores_previous(self):
        self.install()
        (self.source / 'example.md').write_text('changed')
        move = catalog.move

        def stop(src, dst):
            if src.name == 'catalog':
                raise InterruptedError()
            move(src, dst)

        with patch.object(catalog, 'move', stop), self.assertRaises(InterruptedError):
            self.install()
        self.assertEqual((self.cache / 'example.md').read_text(), 'first')
        self.assertIn('updated', self.install())

    def test_do_not_replace_concurrent_empty_folder(self):
        move = catalog.move

        def create_target(src, dst):
            dst.mkdir()
            move(src, dst)

        with patch.object(catalog, 'move', create_target), self.assertRaises(OSError):
            self.install()
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_installer_boundary(self):
        for script in ('install.sh', 'uninstall.sh'):
            text = (ROOT / script).read_text()
            self.assertNotRegex(text, r'(?m)^\s*(?:run\s+)?(?:rm|mv|rmdir)\s+.*(?:skills/|SKILL.md|marketplace)')
        self.assertIn('lib/marketplace_cache.py', (ROOT / 'install.sh').read_text())


if __name__ == '__main__':
    unittest.main()
