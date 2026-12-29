"""In-memory reference fixtures. No files or providers are required."""
import hashlib
import io
import stat
import struct
import unittest
import warnings
import zipfile
from unittest.mock import patch

import ref_archive as refs


def archive(*items, stream=False):
    out = io.BytesIO()
    if stream:
        out.seek = unittest.mock.Mock(side_effect=OSError)
    with warnings.catch_warnings(), zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        warnings.simplefilter('ignore', UserWarning)
        for name, raw in items:
            z.writestr(name, raw)
    return out.getvalue()


class ReferenceArchive(unittest.TestCase):
    def test_exact_large_documents(self):
        raw = ('雪\r\n' * 500000).encode()
        name = 'Notes/東京.MD'
        for stream in (False, True):
            data = archive(('Notes/', b''), (name, raw), ('empty.txt', b''), stream=stream)
            self.assertEqual(refs.inspect_zip(data)[0], dict(
                name=name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(), reason=''))
            self.assertEqual(refs.read_zip(data, name), raw)
            self.assertEqual(refs.read_many_zip(data, ['empty.txt', name]), {name: raw, 'empty.txt': b''})
            for invalid in (name.lower(), 'Notes/', '', None):
                with self.assertRaises(ValueError):
                    refs.read_zip(data, invalid)

    def test_inventory(self):
        docs = [('A.' + ext, b'hi') for ext in 'txt md json jsonl csv rst ts tsx py js swift'.split()]
        skip = [('binary.md', b'\x00'), ('latin.txt', b'\xff'), ('bad.txt', b'\x01'),
                ('archive.zip', archive(*docs)), ('os.sh', b'echo'), ('a/.git/b.md', b'hi'),
                ('__MACOSX/test.txt', b'hi'), ('credentials.json', b'hi'), ('a/.env.txt', b'hi'),
                ('big.txt', b'a' * (16 * 1024**2 + 1))]
        data = archive(*docs, *skip)
        rows = refs.inspect_zip(data)
        self.assertEqual([r['name'] for r in rows if not r['reason']], [n for n, _ in docs])
        self.assertEqual([(r['name'], r['bytes'], r['sha256']) for r in rows if r['reason']],
                         [(n, len(b), '') for n, b in skip])
        for name, _ in skip:
            with self.assertRaises(ValueError):
                refs.read_zip(data, name)

    def test_skip_without_inflation(self):
        data = archive(('code.sh', b'ls'), ('data.zip', b'x'), ('.git/info.md', b'hi'))
        with patch('zlib.decompressobj', side_effect=AssertionError):
            self.assertEqual(len(refs.inspect_zip(data)), 3)

    def test_hidden_members_and_ancestors(self):
        hidden = zipfile.ZipInfo('notes.md')
        hidden.create_system = 0
        hidden.external_attr = 0x22  # Archive and hidden
        hidden.compress_type = zipfile.ZIP_DEFLATED
        folder = zipfile.ZipInfo('drafts/')
        folder.create_system = 0
        folder.external_attr = 0x12  # Directory and hidden
        visible = zipfile.ZipInfo('drafts-old/readme.md')
        visible.create_system = 0
        visible.external_attr = 0x21  # Archive and read-only
        child = 'drafts/part/summary.md'
        for records in [[(folder, b''), (child, b'draft')], [(child, b'draft'), (folder, b'')]]:
            data = archive((hidden, b'notes'), *records, (visible, b'public'))
            with patch('zlib.decompressobj', side_effect=AssertionError):
                rows = refs.inspect_zip(data)
                self.assertEqual([r['name'] for r in rows if not r['reason']], [visible.filename])
                self.assertEqual([r['sha256'] for r in rows[:2]], ['', ''])
                for name in (hidden.filename, child):
                    with self.assertRaises(ValueError):
                        refs.read_many_zip(data, [visible.filename, name])
                self.assertEqual(refs.read_zip(data, visible.filename), b'public')

    def test_paths(self):
        link = zipfile.ZipInfo('link.txt')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for names in [(link,), ('/a.txt',), ('a\\b.txt',), ('a/../b.txt',), ('C:/b.txt',),
                      ('a//b.txt',), ('a/./b.txt',), ('x\u202e.md',), ('a.txt', 'A.txt'),
                      ('é.md', 'e\u0301.md'), ('a.txt', 'a.txt'), ('a', 'a/b.txt'),
                      ('a/b.txt', 'a'), ('a/', 'a/'), ('A/a.txt', 'a/b.txt')]:
            with self.subTest(names=names), self.assertRaises(ValueError):
                refs.inspect_zip(archive(*[(n, b'') for n in names]))

    def test_structural_integrity(self):
        data = archive(('safe.md', b'abcdef'))
        cd = data.index(b'PK\x01\x02')
        short = bytearray(data)
        for pos in (22, cd + 24):
            struct.pack_into('<L', short, pos, 3)
        for bad in [b'', data[:-1], b'other' + data, data + data, bytes(short),
                    data.replace(b'safe', b'evil', 1), data.replace(b'safe', b's\x00fe'),
                    data[:37] + b'\x00' * 4 + data[41:]]:
            with self.assertRaises(ValueError):
                refs.inspect_zip(bad)

    def test_stored_and_private_documents(self):
        stored = zipfile.ZipInfo('a.txt')
        data = archive((stored, b'abc'), ('note.md', b'password = synthetic'))
        safe, private = refs.inspect_zip(data)
        self.assertEqual(safe['sha256'], hashlib.sha256(b'abc').hexdigest())
        self.assertEqual(refs.read_zip(data, 'a.txt'), b'abc')
        self.assertEqual(private['reason'], 'Possible credential')
        with self.assertRaises(ValueError):
            refs.read_many_zip(data, ['a.txt', 'note.md'])
        with self.assertRaises(ValueError):
            refs.read_zip(data.replace(b'abc', b'xyz'), 'a.txt')

    def test_unsupported_compression(self):
        info = zipfile.ZipInfo('text.txt')
        info.compress_type = zipfile.ZIP_BZIP2
        data = archive((info, b'hello'))
        self.assertTrue(refs.inspect_zip(data)[0]['reason'])
        with self.assertRaises(ValueError):
            refs.read_zip(data, 'text.txt')

    def test_limits(self):
        data = archive(('a.txt', b'aaa'), ('b.bin', b'bb'))
        for key, limit in [('MAX_ARCHIVE', len(data)-1), ('MAX_ENTRIES', 1), ('MAX_TOTAL', 4)]:
            with patch.object(refs, key, limit), self.assertRaises(ValueError):
                refs.inspect_zip(data)


if __name__ == '__main__':
    unittest.main()
