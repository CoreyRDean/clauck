"""Synthetic, in-memory reference search checks."""

import unittest

from ref_search import Search


class ReferenceSearch(unittest.TestCase):
    def assert_span(self, documents, hit):
        raw = documents[hit['id']]
        self.assertEqual(raw[hit['start']:hit['end']], hit['text'].encode())
        self.assertLessEqual(hit['end'] - hit['start'], 512)
        self.assertEqual(set(hit), {'id', 'start', 'end', 'text'})

    def test_unicode_expansion_and_reproducible_offsets(self):
        prefix = '\ufeff🌳\r\n' + 'ßİ🚲日' * 9000
        phrase = 'Straße Σίγμα 東京 العربية हिंदी'
        raw = (prefix + phrase + '🎂' * 500).encode()
        documents = {'S1/記録.md': raw}
        search = Search(documents)
        hit, = search.query('STRASSE ΣΊΓΜΑ 東京 العربية हिंदी')
        self.assert_span(documents, hit)
        self.assertIn(phrase, hit['text'])
        self.assertGreater(hit['start'], 0)
        self.assertEqual(search.read(hit['id'], hit['start'], hit['end'] - hit['start']),
                         dict(hit, total=len(raw)))

    def test_boundaries(self):
        for n in range(65530, 65542):
            raw = b'x' * n + '🌲مدرسة'.encode() + b'y' * 70000
            documents = {'S2/note': raw}
            hit, = Search(documents).query('🌲مدرسة')
            self.assertIn('🌲مدرسة', hit['text'])
            self.assert_span(documents, hit)

    def test_read_pages_preserve_all_bytes(self):
        raw = ('\ufeffabc\r\n' + '🧭🌐ßאz' * 900).encode()
        search = Search({'a': raw})
        out = bytearray()
        while len(out) < len(raw):
            page = search.read(id='a', start=len(out), limit=13)
            self.assertEqual(page['start'], len(out))
            out.extend(page['text'].encode())
            self.assertEqual(len(out), page['end'])
            self.assertLessEqual(page['end'] - page['start'], 13)
            self.assertTrue(page['text'])
            self.assertEqual(page['total'], len(raw))
        self.assertEqual(out, raw)
        self.assertEqual(search.read('a', len(raw))['text'], '')

    def test_stable_ranking_and_literal_search(self):
        docs = {'S1/b': b'FRUIT APPLE', 'S2/a': b'apple fruit',
                'S1/a': b'apple fruit', 'S3/Apple Fruit.md': b'index',
                'S4/c': b'fruit only .*'}
        search = Search(docs)
        hits = search.query('apple fruit')
        self.assertEqual([h['id'] for h in hits],
                         ['S3/Apple Fruit.md', 'S1/a', 'S2/a', 'S1/b'])
        self.assertEqual(Search(dict(reversed(list(docs.items())))).query('apple fruit', 2),
                         hits[:2])
        for hit in hits:
            self.assert_span(docs, hit)
        self.assertEqual(search.query('.*')[0]['id'], 'S4/c')
        self.assertEqual(search.query('missing'), [])

    def test_frozen_inputs_and_rejections(self):
        docs = {'a': '🌲树'.encode()}
        search = Search(docs)
        docs['a'] = b'changed'
        self.assertEqual(search.read('a')['text'], '🌲树')
        for args in [('a', 1), ('a', -1), ('a', 8), ('a', True), ('a', 0, 3),
                     ('a', 0, 8193), ('a', 0, True), ('unselected',), ('a', 0, 0)]:
            with self.assertRaises(ValueError):
                search.read(*args)
        for args in [(' ',), (None,), ('x', True), ('x', 17), ('x', 0), ('é' * 129,)]:
            with self.assertRaises(ValueError):
                search.query(*args)
        for raw in [bytearray(b'text'), b'\xff']:
            with self.assertRaises(ValueError):
                Search({'a': raw})

    def test_terms_across_chunks_and_names(self):
        docs = {'S1/guide.md': b'alpha' + b' ' * 200000 + b'omega',
                'S1/empty.md': b'', 'S1/other.md': b'alpha only'}
        search = Search(docs)
        hit, = search.query('guide omega alpha')
        self.assertEqual(hit['id'], 'S1/guide.md')
        self.assertIn('alpha', hit['text'])
        self.assert_span(docs, hit)
        self.assertFalse(search.query('alpha guide absent'))
        self.assertEqual(search.query('empty.md')[0]['text'], '')

    def test_large_library(self):
        docs = {f'S1/{i:04}.md': b'a' * 16384 + str(i).encode() for i in range(1024)}
        docs['S2/large'] = b'x' * (4 * 1024 * 1024) + b' last entry'
        search = Search(docs)
        hit, = search.query('last entry')
        self.assertIn('last entry', hit['text'])
        self.assert_span(docs, hit)
        self.assertEqual(len(search.query('aaa')), 8)
        self.assertEqual(search.query('a' * 254 + 'ba'), [])
