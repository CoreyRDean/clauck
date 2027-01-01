"""Exercise two local ZIP references through the real reader, without inference."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from ref_grants import Store
from ref_tools import Reader


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


REPORT = 'notes/café.md'
OCCURRENCE = 'ab' * 16
MIB = 1024 * 1024


def archives(root):
    first = root / 'collection.zip'
    second = root / 'supplement.zip'
    phrase = '木星 • violet beacon 🌱\r\n'.encode()
    tail = '終点 violet beacon — eastern ridge\r\n'.encode()
    # The last occurrence is past the old inline limit, even within this one member.
    east = phrase + b'field notes\n' * (3 * MIB // 12) + tail
    west = '風 • violet beacon — western ridge\n'.encode()
    with zipfile.ZipFile(first, 'w', zipfile.ZIP_STORED) as z:
        filler = b'archived observation\n' * (25 * MIB // (296 * 21) + 1)
        for i in range(296):
            z.writestr('observations/%03d.txt' % i, filler)
        z.writestr('unselected.txt', b'violet beacon embargoed')
        z.writestr('binary.txt', b'\xff\xfe')
        z.writestr('nested.zip', b'outside scope')
        z.writestr(REPORT, east)
    supplement(second, west, b'before')
    return first, second, {'S1/' + REPORT: east, 'S2/' + REPORT: west}, tail


def supplement(path, west, extra):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(REPORT, west)
        z.writestr('other.txt', extra)


class ReferencePath(unittest.TestCase):
    def test_two_archives_to_exact_spans(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        first, second, originals, tail = archives(root)
        self.assertGreaterEqual(first.stat().st_size, 28 * MIB)
        home = root / 'studio'
        home.mkdir(mode=0o700)
        store = Store(home)
        review = store.prepare([str(first), str(second)])
        preview = json.dumps(review)
        self.assertEqual(len(review['sources']), 2)
        self.assertNotIn(str(root), preview)
        self.assertNotIn('violet beacon', preview)
        for index, (path, source) in enumerate(zip((first, second), review['sources']), 1):
            self.assertEqual(source['kind'], 'zip')
            self.assertEqual(source['sha256'], digest(path.read_bytes()))
            entries = {item['name']: item for item in source['entries']}
            self.assertEqual(len(entries), 300 if index == 1 else 2)
            original = originals['S%d/%s' % (index, REPORT)]
            self.assertEqual(entries[REPORT]['sha256'], digest(original))
            self.assertEqual(entries[REPORT]['bytes'], len(original))
            self.assertEqual(entries[REPORT]['reason'], '')
            if index == 1:
                self.assertTrue(entries['binary.txt']['reason'])
                self.assertTrue(entries['nested.zip']['reason'])
                self.assertFalse(entries['unselected.txt']['reason'])

        for name in ('binary.txt', 'nested.zip'):
            with self.assertRaises(ValueError):
                store.bind(review['token'], OCCURRENCE, list(originals) + ['S1/' + name])
        receipt = store.bind(review['token'], OCCURRENCE, list(originals))
        self.assertRegex(receipt, r'^[0-9a-f]{64}$')
        self.assertEqual(Store(home).bind(review['token'], OCCURRENCE, list(originals)), receipt)
        with self.assertRaises(ValueError):
            Store(home).open('cd' * 16, receipt)
        docs = Store(home).open(OCCURRENCE, receipt)
        self.assertEqual(docs, originals)
        reader = Reader(docs)
        self.check_reader(reader, originals, tail)

        # The selected text stays intact. Only an unselected sibling changes.
        size = second.stat().st_size
        supplement(second, originals['S2/' + REPORT], b'after!')
        self.assertEqual(second.stat().st_size, size)
        with self.assertRaises(ValueError):
            Store(home).open(OCCURRENCE, receipt)

    def check_reader(self, reader, originals, tail):
        def request(tool, **args):
            raw = reader.call(tool, args).encode()
            record = reader.evidence[-1]
            self.assertEqual(record['tool'], tool)
            self.assertEqual(record['bytes'], len(raw))
            self.assertEqual(record['sha256'], digest(raw))
            result = json.loads(raw)
            if 'error' in result:
                return result
            if tool == 'search_sources':
                self.assertEqual(record['query_sha256'], digest(args['query'].encode()))
            spans = []
            for row in result.get('results', [result]):
                key, start, end = row['id'], row['start'], row['end']
                expected = originals[key][start:end]
                self.assertEqual(row['text'].encode(), expected)
                spans.append(dict(id=key, start=start, end=end, sha256=digest(expected)))
            self.assertEqual(record['results'], spans)
            return result

        matches = request('search_sources', query='violet beacon')['results']
        self.assertEqual({row['id'] for row in matches}, set(originals))
        for row in matches:
            self.assertIn('violet beacon', row['text'])
        last, = request('search_sources', query='終点 violet beacon')['results']
        self.assertEqual(last['id'], 'S1/' + REPORT)
        self.assertGreater(last['start'], 2 * MIB)
        self.assertIn(tail.decode(), last['text'])
        size = len(originals[last['id']])
        chunk = request('read_source', id=last['id'], start=size - len(tail), limit=len(tail))
        self.assertEqual(chunk['total'], size)
        self.assertEqual(chunk['text'].encode(), tail)
        for name in ('unselected.txt', 'binary.txt', 'nested.zip'):
            self.assertIn('error', request('read_source', id='S1/' + name))
        evidence = json.dumps(reader.evidence, ensure_ascii=False)
        for payload in ('violet beacon', 'eastern ridge', 'field notes', 'embargoed'):
            self.assertNotIn(payload, evidence)
