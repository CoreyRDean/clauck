"""Check exact reference excerpts and reads across large JSONL records."""
import hashlib
import json
import unittest

import ref_archive
from ref_tools import Reader


class JsonlReference(unittest.TestCase):
    def test_final_record_survives_utf8_excerpt_alignment(self):
        key = 'S1/records.jsonl'
        for character in ('é', '木', '🌲'):
            for padding in range(len(character.encode())):
                with self.subTest(character=character, padding=padding):
                    raw = ('"' + character * 33000 + 'x' * padding + '"\n7\n').encode()
                    reader = Reader({key: raw})
                    row, = json.loads(reader.call('search_sources', {'query': '7'}))['results']
                    self.assertEqual(row['end'], len(raw))
                    self.assertTrue(row['text'].endswith('\n7\n'))
                    excerpt = raw[row['start']:]
                    self.assertEqual(row['text'].encode(), excerpt)
                    self.assertLessEqual(len(excerpt), 512)
                    self.assertEqual(reader.evidence[0]['results'][0]['sha256'],
                                     hashlib.sha256(excerpt).hexdigest())

    def test_max_document_reject_then_resume(self):
        key = 'S1/data.jsonl'
        size = ref_archive.MAX_DOCUMENT
        self.assertFalse(ref_archive.exclusion(key, size))
        self.assertTrue(ref_archive.exclusion(key, size + 1))
        raw = b'"' + b'x' * (size - 7) + '🌲"\n'.encode()
        self.assertEqual(len(raw), size)
        reader = Reader({key: raw})

        def read(start, limit):
            return json.loads(reader.call('read_source', dict(id=key, start=start, limit=limit)))

        for start, limit in [(0, 8193), (size - 5, 4), (size - 6, 3), (size + 1, 1)]:
            self.assertIn('error', read(start, limit))
        first = read(size - 8193, 8192)
        last = read(first['end'], 8192)
        self.assertEqual((first['text'] + last['text']).encode(), raw[-8193:])
        self.assertEqual(last['end'], size)
        self.assertEqual(read(size, 1)['text'], '')
