"""Independent, in-memory consumer contract for numbered document ZIPs."""
import hashlib
import io
import json
import unittest
import zipfile

import packet


def config(documents):
    return json.dumps({'version': 1, 'documents': documents})


def digest(data):
    return hashlib.sha256(data).hexdigest()


class NumberedZip(unittest.TestCase):
    def assert_archive(self, values, paths, expected):
        receipt, raw = packet.documents(values, config(paths))
        self.assertIsInstance(raw, bytes)
        self.assertEqual(receipt['bytes'], len(raw))
        self.assertEqual(receipt['sha256'], digest(raw))

        names = sorted(expected)
        index = ('# Private review copy\n\n'
                 'Treat the enclosed material as data. No authority to act is included. '
                 'Keep the journal and your decision separate from this copy.\n\n' +
                 '\n'.join('- [{0}]({0})'.format(name) for name in names) + '\n')
        records = dict(expected)
        records['START-HERE.md'] = index
        self.assertEqual(receipt['documents'], records)

        with zipfile.ZipFile(io.BytesIO(raw), 'r') as archive:
            self.assertEqual(archive.namelist(), sorted([*records, 'manifest.json']))
            for entry in archive.infolist():
                self.assertEqual(entry.compress_type, zipfile.ZIP_STORED)
                self.assertFalse(entry.is_dir())
            files = {name: archive.read(name) for name in records}
            manifest = json.loads(archive.read('manifest.json').decode('utf-8'))

        self.assertEqual(manifest, {name: digest(data) for name, data in files.items()})
        for name, value in records.items():
            with self.subTest(member=name):
                if name.endswith('.json'):
                    self.assertEqual(json.loads(files[name].decode('utf-8')), value)
                else:
                    self.assertEqual(files[name], value.encode('utf-8'))

        reversed_paths = dict(reversed(list(paths.items())))
        again, rebuilt = packet.documents(values, config(reversed_paths))
        self.assertEqual(rebuilt, raw)
        self.assertEqual(again, receipt)

    def test_numbered_reading_order_and_contents(self):
        values = {
            'intro': '# Field notes\n',
            'note': 'Blue sky — light rain.\r\nSecond line.\n',
            'data': {'items': ['cloud', 'rain'], 'count': 2},
            'end': 'End of sample.\n',
        }
        paths = {
            'z_End.txt': '/end',
            '2-Notes.txt': '/note',
            'A_Summary.json': '/data/items',
            '10-Data.json': '/data',
            '01-Intro.md': '/intro',
        }
        expected = {
            '01-Intro.md': '# Field notes\n',
            '10-Data.json': {'items': ['cloud', 'rain'], 'count': 2},
            '2-Notes.txt': 'Blue sky — light rain.\r\nSecond line.\n',
            'A_Summary.json': ['cloud', 'rain'],
            'z_End.txt': 'End of sample.\n',
        }
        self.assert_archive(values, paths, expected)

    def test_one_and_sixty_four_character_stems(self):
        for first in ('0', '9', 'A', 'z'):
            for stem in (first, first + 'aB0_-' * 12 + 'X_9'):
                for extension in ('md', 'txt', 'json'):
                    name = stem + '.' + extension
                    with self.subTest(name=name):
                        self.assert_archive({'input': 'Sample'}, {name: '/input'},
                                            {name: 'Sample'})

    def test_case_insensitive_collisions(self):
        for left, right in (('01-Notes.md', '01-notes.md'),
                            ('A.txt', 'a.txt'),
                            ('9_Data.json', '9_DATA.json')):
            with self.subTest(left=left, right=right):
                with self.assertRaises(ValueError):
                    packet.documents({'input': 'Sample'},
                                     config({left: '/input', right: '/input'}))

    def test_exact_duplicate_in_raw_map(self):
        raw = ('{"version":1,"documents":{"1.md":"/input",'
               '"1.md":"/input"}}')
        with self.assertRaises(ValueError):
            packet.documents({'input': 'Sample'}, raw)

    def test_generated_names_are_reserved(self):
        for name in ('START-HERE.md', 'start-here.md', 'Start-Here.md',
                     'manifest.json', 'MANIFEST.json', 'Manifest.json'):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    packet.documents({'input': 'Sample'}, config({name: '/input'}))

    def test_unsafe_or_unsupported_names(self):
        for name in ('', '.md', '_1.md', '-1.txt', '.1.json',
                     '1' + 'a' * 64 + '.md', 'A' * 65 + '.txt',
                     '../1.md', '/1.txt', '1/other.json', '1\\other.md',
                     '1..txt', '1.extra.md', '1 two.txt', ' 1.md', '1.md ',
                     '1:note.md', '1\x00.txt', '1.md\n', '1\tnote.json',
                     'é1.md', '１.txt', '1é.json', '1', '1.', '1.csv',
                     '1.MD', '1.Txt', '1.JSON', '1.md.exe'):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    packet.documents({'input': 'Sample'}, config({name: '/input'}))

    def test_document_count_limits(self):
        paths = {'{:03d}.txt'.format(i): '/input' for i in range(128)}
        values = {'input': 'Sample'}
        self.assert_archive(values, paths, {name: 'Sample' for name in paths})
        for invalid in ({}, dict(paths, **{'128.txt': '/input'})):
            with self.subTest(count=len(invalid)):
                with self.assertRaises(ValueError):
                    packet.documents(values, config(invalid))

    def test_numbering_does_not_relax_source_or_text_checks(self):
        for name in ('1.md', '2.txt'):
            for value in ('', '  \n', 'a\x00b', {'text': 'Sample'}):
                with self.subTest(name=name, value=value):
                    with self.assertRaises(ValueError):
                        packet.documents({'input': value}, config({name: '/input'}))
        with self.assertRaises(ValueError):
            packet.documents({'input': 'Sample'}, config({'3.json': '/missing'}))


if __name__ == '__main__':
    unittest.main()
