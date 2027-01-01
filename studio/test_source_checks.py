"""Check a run's private selection without starting an inference attempt."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from engine import Engine
from examples import cycle, node
import intake
from ref_grants import Store
from source_checks import inspect_sources


REQUEST = '  Read the sample notes 🌲.\r\n'
RUN = '1a' * 16


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class SourceChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / 'studio'

    def bind(self, groups, indices=('Local-references.md',)):
        paths, selected = [], []
        for i, group in enumerate(groups, 1):
            archive = self.root / ('notes%d.zip' % i)
            paths.append(str(archive))
            with zipfile.ZipFile(archive, 'w') as output:
                output.writestr('omitted.txt', b'violet outside the selection')
                for name, raw in group.items():
                    output.writestr(name, raw)
                    selected.append('S%d/%s' % (i, name))
        store = Store(self.home)
        receipt = store.bind(store.prepare(paths)['token'], RUN, selected)
        inputs, nodes, wires = {}, [], []
        for i, name in enumerate(indices):
            key, check = 'docs%d' % i, 'check%d' % i
            index = 'Index only\nNever use the index for the control.\nEnd.'
            inputs[key] = intake.selected([dict(name=name, text=index, sha256=sha(index.encode()))], REQUEST)
            nodes.extend([node(key, 'Collection', 'input', 0, i * 180, out='object'),
                          node(check, 'Check', 'check', 1, i * 180, out='object', op='sources', arg='')])
            wires.extend([(key, check), (check, 'draft')])
        nodes.append(node('draft', 'Draft', 'agent', 2, out='object', prompt='Read.', fields=['title']))
        service = Engine(self.home / 'runs', self.fail)
        service.create_once(cycle('Notes', nodes, wires), inputs, ['inference'], RUN,
                            call_limit=1, reference=receipt)
        return service.peek(RUN)

    def test_two_archives_exact_bytes_and_no_excerpt_by_default(self):
        raw = '🎈\r\nβeta café\r\nLast line\r\n'.encode()
        other = b'longer single line' * 30
        run = self.bind([{'folder/doc.md': raw}, {'folder/doc.md': other}])
        receipt = inspect_sources(self.home, run)
        self.assertEqual(receipt, inspect_sources(self.home, run))
        self.assertEqual(receipt['count'], 2)
        self.assertEqual(receipt['bytes'], len(raw + other))
        self.assertEqual(receipt['requestBytes'], len(REQUEST.encode()))
        self.assertEqual(receipt['matches'], 0)
        self.assertTrue(receipt['controlPassed'])
        self.assertEqual(receipt['inventory'], [
            dict(id='S1/folder/doc.md', bytes=len(raw), sha256=sha(raw)),
            dict(id='S2/folder/doc.md', bytes=len(other), sha256=sha(other))])
        for expected in [sha(REQUEST.encode()), sha(raw), sha(other), 'final line', 'S1/folder/doc.md']:
            self.assertIn(expected, receipt['text'])
        for private in ['café', 'longer single', 'omitted', 'Local-references.md', str(self.root), REQUEST.strip()]:
            self.assertNotIn(private, json.dumps(receipt, ensure_ascii=False))

    def test_midpoint_line_break_preserves_last_line_and_original(self):
        raw = b'alpha\nbeta\nend\n'
        run = self.bind([{'notes.txt': raw}])
        receipt = inspect_sources(self.home, run)
        self.assertTrue(receipt['controlPassed'])
        self.assertIn('[6,7)', receipt['text'])
        self.assertIn(sha(b'alpha\neta\nend\n'), receipt['text'])
        self.assertEqual(Store(self.home).open(RUN, run['reference']), {'S1/notes.txt': raw})

    def test_large_inventory_keeps_manifest_digest_and_local_rows(self):
        run = self.bind([{'folder/%03d.md' % i: b'violet\nlast' for i in range(390)}])
        receipt = inspect_sources(self.home, run, 'violet')
        self.assertEqual(receipt['matches'], 4)
        self.assertLessEqual(len(receipt['text'].encode()), 12000)
        self.assertEqual(len(receipt['inventory']), 390)
        self.assertEqual((receipt['receiptRows'], receipt['receiptHashes']), (0, 'none'))
        digest = sha(json.dumps(receipt['inventory'], sort_keys=True, separators=(',', ':')).encode())
        self.assertIn(digest, receipt['text'])
        self.assertIn('omits its rows', receipt['text'])

    def test_compact_rows_keep_exact_digests_locally(self):
        raw = b'violet\nlast'
        run = self.bind([{'folder/%03d.md' % i: raw for i in range(190)}])
        receipt = inspect_sources(self.home, run, 'violet')
        self.assertIn('SHA-256 prefix', receipt['text'])
        self.assertEqual((receipt['receiptRows'], receipt['receiptHashes']), (190, 'prefix'))
        self.assertIn('"S1/folder/189.md" 11 ' + sha(raw)[:16], receipt['text'])
        self.assertEqual(receipt['inventory'][-1]['sha256'], sha(raw))
        self.assertLessEqual(len(receipt['text'].encode()), 12000)

    def test_no_multiline_original(self):
        receipt = inspect_sources(self.home, self.bind([{'single.txt': b'one line\n'}]))
        self.assertFalse(receipt['controlPassed'])
        self.assertIn(sha(b'one line\n'), receipt['text'])

    def test_changed_owner_or_archive_rejected(self):
        run = self.bind([{'one.txt': b'one\ntwo'}])
        run['inputs']['docs0']['ownerRequest'] = 'Substitute request'
        with self.assertRaises(ValueError):
            inspect_sources(self.home, run)
        run['inputs']['docs0']['ownerRequest'] = REQUEST
        with zipfile.ZipFile(self.root / 'notes1.zip', 'w') as output:
            output.writestr('omitted.txt', b'violet outside the selection')
            output.writestr('one.txt', b'ONE\ntwo')
        with self.assertRaises(ValueError) as caught:
            inspect_sources(self.home, run, 'one')
        self.assertNotIn(str(self.root), str(caught.exception))

    def test_wrong_index(self):
        run = self.bind([{'one.txt': b'one\ntwo'}], ('Other.md',))
        with self.assertRaises(ValueError):
            inspect_sources(self.home, run)

    def test_ambiguous_index(self):
        run = self.bind([{'one.txt': b'one\ntwo'}], ('Local-references.md',) * 2)
        with self.assertRaises(ValueError):
            inspect_sources(self.home, run)

    def test_bounded_exact_excerpts_and_inventory(self):
        raw = ('木' * 260 + 'violet ☂\r\n' + '🌲' * 170).encode()
        groups = [{'notes/%02d.md' % i: raw for i in range(n)} for n in (23, 24)]
        run = self.bind(groups)
        receipt = inspect_sources(self.home, run, 'ViOLeT')
        text = receipt['text']
        self.assertEqual(len(receipt['inventory']), 47)
        self.assertEqual((receipt['receiptRows'], receipt['receiptHashes']), (47, 'full'))
        self.assertEqual(receipt['matches'], 4)
        self.assertLessEqual(len(text.encode()), 12000)
        self.assertTrue(receipt['controlPassed'])
        self.assertIn(sha(REQUEST.encode()), text)
        for row in receipt['inventory']:
            self.assertIn('"%s" %d %s' % (row['id'], row['bytes'], row['sha256']), text)
        self.assertIn('S2/notes/23.md', text)
        self.assertIn('untrusted', text.lower())
        start = len('木'.encode()) * 260 - 96
        end = start + 512
        while raw[end] & 0xc0 == 0x80:
            end -= 1
        part = raw[start:end]
        for expected in [sha(part), '[%d,%d)' % (start, end), json.dumps(part.decode(), ensure_ascii=False)]:
            self.assertEqual(text.count(expected), 4)
        self.assertEqual(inspect_sources(self.home, run, 'missing')['matches'], 0)

    def test_shared_folders_leave_room_for_exact_hashes_and_excerpts(self):
        folder = 'notes/' + 'long_' * 46
        groups = [{folder + '/%03d.md' % i: ('violet\n' + str(i) + 'x' * 600).encode()
                   for i in range(n)} for n in (21, 26)]
        receipt = inspect_sources(self.home, self.bind(groups), 'violet')
        self.assertEqual((receipt['receiptHashes'], receipt['receiptRows']), ('full', 47))
        self.assertIn(folder, receipt['text'])
        self.assertEqual(receipt['matches'], 4)
        for row in receipt['inventory']:
            self.assertIn(row['sha256'], receipt['text'])
        self.assertLessEqual(len(receipt['text'].encode()), 12000)

    def test_exact_inventory_takes_priority_over_optional_search_passages(self):
        docs = {('%032d.md' % i): b'violet\n' + b'x' * 600 for i in range(92)}
        receipt = inspect_sources(self.home, self.bind([docs]), 'violet')
        self.assertEqual((receipt['receiptHashes'], receipt['receiptRows']), ('full', len(docs)))
        self.assertLess(receipt['matches'], 4)
        self.assertIn('Included %d of 4' % receipt['matches'], receipt['text'])
        self.assertLessEqual(len(receipt['text'].encode()), 12000)

    def test_paths_and_sensitive_queries(self):
        raw = b'violet\n/Users/sample/hidden.txt\nend'
        run = self.bind([{'one.txt': raw, 'two.txt': b'violet safe'}])
        receipt = inspect_sources(self.home, run, 'violet')
        self.assertEqual(receipt['matches'], 1)
        self.assertNotIn('/Users/', str(receipt))
        for query in ['é' * 129, '   ', 'password=unsafe', None, '\0', '/Users/sample']:
            with self.subTest(query=query), self.assertRaises(ValueError):
                inspect_sources(self.home, run, query)
        self.assertEqual(inspect_sources(self.home, run, 'é' * 128)['matches'], 0)
