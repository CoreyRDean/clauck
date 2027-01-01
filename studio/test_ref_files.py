"""Exercise the public file reference API with disposable synthetic inputs."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import ref_files as files


class ReferenceFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.folder = self.base / 'library'
        self.folder.mkdir()
        self.path = str(self.folder)

    def test_exact_large_file_private_inventory_and_same_size_drift(self):
        data = ('Δ\r\n' * 550000).encode()
        target = self.folder / 'Chapter 1.md'
        target.write_bytes(data)
        path = str(target)
        pin = files.snapshot(path)
        digest = hashlib.sha256(data).hexdigest()
        self.assertEqual(pin, dict(kind='file', sha256=digest, entries=[
            dict(name=target.name, sha256=digest, bytes=len(data), reason='')]))
        self.assertEqual(files.read(path, pin, target.name), data)
        target.write_bytes(b'b' * len(data))
        with self.assertRaises(ValueError):
            files.read(path, pin, target.name)

    def test_selected_only_and_reproducible_inventory(self):
        sub = self.folder / 'src'
        sub.mkdir()
        (sub / 'module.py').write_bytes(b'# sample')
        (self.folder / 'readme.md').write_bytes(b'Context')
        pin = files.snapshot(self.path)
        self.assertEqual(pin['kind'], 'folder')
        self.assertEqual(files.snapshot(self.path), pin)
        self.assertNotIn(self.path, json.dumps(pin))
        self.assertNotIn('Context', json.dumps(pin))
        names = ['readme.md', 'src/module.py']
        self.assertEqual(files.read_many(self.path, pin, names),
                         {'readme.md': b'Context', 'src/module.py': b'# sample'})
        (self.folder / 'readme.md').unlink()
        self.assertEqual(files.read(self.path, pin, names[1]), b'# sample')
        with self.assertRaises(ValueError):
            files.read_many(self.path, pin, names)
        for invalid in ([], [names[1]] * 2, ['../private.md'], [self.path], [1], 'src/module.py'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                files.read_many(self.path, pin, invalid)

    def test_excluded_files_are_inactive(self):
        for name in ('.git', 'node_modules'):
            sub = self.folder / name
            sub.mkdir()
            (sub / 'private.txt').write_bytes(b'body')
        (self.folder / 'credentials.json').write_bytes(b'{}')
        (self.folder / 'binary.txt').write_bytes(b'\x00\xff')
        (self.folder / 'odd.sh').write_bytes(b'echo hi')
        (self.folder / 'private.md').write_bytes(b'password = synthetic')
        (self.folder / 'ok.txt').write_bytes(b'good')
        os.mkfifo(self.folder / 'pipe.md')
        os.link(self.folder / 'ok.txt', self.folder / 'copy.txt')
        (self.folder / 'link.txt').symlink_to(self.folder / 'ok.txt')
        (self.folder / 'active.txt').write_bytes(b'text')
        entries = files.snapshot(self.path)['entries']
        self.assertEqual([item['name'] for item in entries if not item['reason']], ['active.txt'])
        self.assertNotIn('private.txt', json.dumps(entries))
        for name in ('credentials.json', 'binary.txt', 'odd.sh', 'link.txt', 'copy.txt', 'pipe.md'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                files.snapshot(str(self.folder / name))

    def test_symlink_replacement_and_invalid_paths(self):
        target = self.folder / 'doc.txt'
        target.write_bytes(b'valid')
        pin = files.snapshot(self.path)
        other = self.base / 'backup'
        self.folder.rename(other)
        self.folder.symlink_to(other)
        with self.assertRaises(ValueError):
            files.read(self.path, pin, target.name)
        for path in ('relative', '/', self.path, str(target), self.path + '/../backup',
                     self.path + '/missing', self.path + '\0', str(self.base / '.git' / 'x.md')):
            with self.subTest(path=path), self.assertRaises(ValueError) as raised:
                files.snapshot(path)
            self.assertNotIn(self.path, str(raised.exception))

    def test_folder_budgets_reject_instead_of_truncating(self):
        (self.folder / 'one.md').write_bytes(b'sample')
        (self.folder / 'two.md').write_bytes(b'sample')
        for key, value in [('MAX_ITEMS', 1), ('MAX_TOTAL', 11)]:
            with patch.object(files, key, value), self.assertRaises(ValueError):
                files.snapshot(self.path)

    def test_archive_bulk_and_archive_pin(self):
        target = self.folder / 'one.ZIP'
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('a.md', b'Alpha')
            z.writestr('sub/b.md', b'Beta')
        path = str(target)
        pin = files.snapshot(path)
        self.assertEqual(pin['kind'], 'zip')
        self.assertEqual(pin['sha256'], hashlib.sha256(target.read_bytes()).hexdigest())
        names = ['a.md', 'sub/b.md']
        self.assertEqual(files.read_many(path, pin, names),
                         {'a.md': b'Alpha', 'sub/b.md': b'Beta'})
        with zipfile.ZipFile(target, 'a') as z:
            z.comment = b'changed'
        with self.assertRaises(ValueError):
            files.read(path, pin, 'a.md')

    def test_folder_pin_subset_and_no_lookup_outside_scope(self):
        target = self.folder / 'one.txt'
        target.write_bytes(b'example')
        (self.folder / 'two.txt').write_bytes(b'other')
        pin = files.snapshot(self.path)
        pin['entries'] = pin['entries'][:1]
        self.assertEqual(files.read(self.path, pin, 'one.txt'), b'example')
        with self.assertRaises(ValueError):
            files.read(self.path, pin, 'two.txt')
        (self.base / 'one.txt').write_bytes(b'example')
        for name in ('../one.txt', str(self.base / 'one.txt'), './one.txt'):
            pin['entries'][0]['name'] = name
            with self.subTest(name=name), self.assertRaises(ValueError):
                files.read(self.path, pin, name)

    def test_swap_after_stat_rejects_symlink_before_read(self):
        target = self.folder / 'article.md'
        target.write_bytes(b'text')
        pin = files.snapshot(self.path)
        replacement = self.base / 'copy.md'
        replacement.write_bytes(b'text')
        original_open = os.open

        def swap(name, *args, **kwargs):
            if name == target.name:
                target.unlink()
                target.symlink_to(replacement)
            return original_open(name, *args, **kwargs)

        with patch.object(os, 'open', swap), patch.object(os, 'fdopen') as read:
            with self.assertRaises(ValueError):
                files.read(self.path, pin, target.name)
            read.assert_not_called()
        self.assertTrue(target.is_symlink())

    def test_simulated_mount_is_never_opened(self):
        mount = self.folder / 'mounted'
        mount.mkdir()
        (mount / 'doc.txt').write_bytes(b'material')
        original_stat = os.stat

        def mount_device(name, *args, **kwargs):
            info = original_stat(name, *args, **kwargs)
            if name == mount.name:
                fields = list(info)
                fields[2] += 1
                return os.stat_result(fields)
            return info

        with patch.object(os, 'stat', mount_device):
            with self.assertRaises(ValueError):
                files.snapshot(str(mount))
            entries = files.snapshot(self.path)['entries']
            self.assertEqual([e['name'] for e in entries], ['mounted'])
            self.assertTrue(entries[0]['reason'])

    def test_each_large_archive_keeps_its_own_exact_document(self):
        pins = []
        for index in (1, 2):
            target = self.folder / ('volume%d.zip' % index)
            data = (b'line %d\n' % index) * 330000
            with zipfile.ZipFile(target, 'w', zipfile.ZIP_STORED) as archive:
                archive.writestr('section.md', data)
            self.assertGreater(target.stat().st_size, 2 * 1024 * 1024)
            path = str(target)
            pins.append((path, files.snapshot(path), data))
        for path, pin, data in pins:
            self.assertEqual(files.read(path, pin, 'section.md'), data)
        with self.assertRaises(ValueError):
            files.read(pins[1][0], pins[0][1], 'section.md')
