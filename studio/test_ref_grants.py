"""Store protocol with a synthetic reader. No external sources or providers."""
import hashlib
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

import ref_grants

RUN = '3' * 32
OTHER = '4' * 32
PATH = '/example/local/notes.zip'
PATH2 = '/example/other/notes.zip'
BODY = b'private synthetic text'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(path, *, include_excluded=False):
    entries = [dict(name=name, bytes=len(BODY), sha256=sha(BODY), reason='')
               for name in ('doc.txt', 'sub/leaf.md', 'skip.txt')]
    entries.append(dict(name='blocked.exe', bytes=12, sha256='', reason='unsupported'))
    return dict(kind='zip', entries=entries, sha256=sha(path.encode()))


class ReferenceGrants(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.reader = Mock(snapshot=Mock(side_effect=snapshot), read=Mock(return_value=BODY),
                           read_many=Mock(side_effect=lambda p, s, names: {n: BODY for n in names}))
        files = patch.dict(sys.modules, ref_files=self.reader)
        files.start()
        self.addCleanup(files.stop)
        self.store = ref_grants.Store(self.home)

    def test_review_and_reopen_only_selected(self):
        preview = self.store.prepare([PATH, PATH2])
        self.assertEqual(preview['sources'], [dict(snapshot(p), label='notes.zip') for p in (PATH, PATH2)])
        self.assertNotIn('/example', str(preview))
        self.assertNotIn(BODY.decode(), str(preview))
        self.reader.read.assert_not_called()
        selected = ['S2/doc.txt', 'S2/sub/leaf.md']
        receipt = self.store.bind(preview['token'], RUN, selected)
        self.assertRegex(receipt, '^[0-9a-f]{64}$')
        self.reader.reset_mock()
        self.assertEqual(ref_grants.Store(self.home).open(RUN, receipt), {n: BODY for n in selected})
        self.reader.read_many.assert_called_once()
        self.assertEqual(self.reader.read_many.call_args.args[0], PATH2)
        self.reader.read.assert_not_called()
        for p in self.home.rglob('*'):
            self.assertFalse(p.stat().st_mode & 0o077)
            if p.is_file():
                data = p.read_bytes()
                for excluded in (BODY, PATH.encode(), b'skip.txt', b'blocked.exe'):
                    self.assertNotIn(excluded, data)

    def test_selection_is_exact_and_nonempty(self):
        token = self.store.prepare([PATH])['token']
        for selected in ([], 'S1/doc.txt', ['S1/doc.txt'] * 2, [1], ['S1/blocked.exe'],
                         ['S2/doc.txt'], ['S1/../doc.txt'], ['S1/doc.txt', 'S1/no']):
            with self.assertRaises(ValueError):
                self.store.bind(token, RUN, selected)
        self.reader.read.assert_not_called()
        self.reader.read_many.assert_not_called()
        self.store.bind(token, RUN, ['S1/doc.txt'])

    def test_paths_and_identifiers(self):
        for paths in ([], [PATH] * 9, PATH, [None], ['relative.md']):
            with self.assertRaises(ValueError):
                self.store.prepare(paths)
        self.reader.snapshot.assert_not_called()
        token = self.store.prepare([PATH])['token']
        for bad in (None, '../other', RUN.upper() + '!', ''):
            with self.assertRaises(ValueError):
                self.store.bind(bad, RUN, ['S1/doc.txt'])
            with self.assertRaises(ValueError):
                self.store.bind(token, bad, ['S1/doc.txt'])

    def test_concurrent_replay_and_conflicts(self):
        token = self.store.prepare([PATH])['token']
        def bind(_):
            return ref_grants.Store(self.home).bind(token, RUN, ['S1/doc.txt'])
        with ThreadPoolExecutor(4) as pool:
            results = set(pool.map(bind, range(8)))
        self.assertEqual(len(results), 1)
        receipt = results.pop()
        self.assertEqual(bind(None), receipt)
        with self.assertRaises(ValueError):
            self.store.bind(token, OTHER, ['S1/doc.txt'])
        with self.assertRaises(ValueError):
            self.store.bind(token, RUN, ['S1/skip.txt'])
        with self.assertRaises(ValueError):
            self.store.bind(self.store.prepare([PATH])['token'], RUN, ['S1/doc.txt'])
        with self.assertRaises(ValueError):
            self.store.open(OTHER, receipt)
        with self.assertRaises(ValueError):
            self.store.open(RUN, 'f' * 64)
        self.assertEqual(self.store.open(RUN, receipt), {'S1/doc.txt': BODY})

    def test_drift_rejected_before_and_after_approval(self):
        token = self.store.prepare([PATH])['token']
        self.reader.read.return_value = b'x' * len(BODY)
        with self.assertRaises(ValueError):
            self.store.bind(token, RUN, ['S1/doc.txt'])
        self.reader.read.return_value = BODY
        receipt = self.store.bind(token, RUN, ['S1/doc.txt'])
        self.reader.read.side_effect = FileNotFoundError(PATH)
        with self.assertRaises(ValueError) as err:
            self.store.open(RUN, receipt)
        self.assertNotIn(PATH, str(err.exception))

    def test_modified_or_missing_records(self):
        token = self.store.prepare([PATH])['token']
        draft, = self.home.rglob('*.json')
        draft.write_bytes(draft.read_bytes().replace(b'doc.txt', b'new.txt'))
        with self.assertRaises(ValueError):
            self.store.bind(token, RUN, ['S1/new.txt'])
        draft.unlink()
        token = self.store.prepare([PATH])['token']
        receipt = self.store.bind(token, RUN, ['S1/doc.txt'])
        grant, = self.home.rglob('*.json')
        grant.write_bytes(grant.read_bytes().replace(b'doc.txt', b'new.txt'))
        with self.assertRaises(ValueError):
            self.store.open(RUN, receipt)
        grant.unlink()
        with self.assertRaises(ValueError):
            self.store.open(RUN, receipt)

    def test_expired_preview(self):
        token = self.store.prepare([PATH])['token']
        with patch.object(ref_grants.time, 'time', return_value=time.time() + 86401):
            with self.assertRaises(ValueError):
                self.store.bind(token, RUN, ['S1/doc.txt'])
            self.store.prepare([PATH2])
        self.assertFalse(any(token in p.name for p in self.home.rglob('*')))

    def test_no_linked_home(self):
        alias = self.home / 'alias'
        alias.symlink_to(self.home)
        with self.assertRaises(ValueError):
            ref_grants.Store(alias).prepare([PATH])

    def test_interrupted_publication_only_allows_exact_retry(self):
        token = self.store.prepare([PATH])['token']
        ids = ['S1/doc.txt']
        with patch('ref_grants.os.rename', side_effect=OSError), self.assertRaises(ValueError):
            self.store.bind(token, RUN, ids)
        with self.assertRaises(ValueError):
            self.store.bind(token, OTHER, ids)
        with self.assertRaises(ValueError):
            self.store.bind(token, RUN, ['S1/skip.txt'])
        receipt = self.store.bind(token, RUN, ids)
        self.assertEqual(self.store.open(RUN, receipt), {'S1/doc.txt': BODY})


class ArchiveReferences(unittest.TestCase):
    def test_multiple_large_sources_with_real_reader(self):
        import zipfile
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            root = Path(tmp).resolve()
            store = ref_grants.Store(root / 'studio')
            paths, expected = [], {}
            for i in (1, 2):
                path = root / ('research%d.zip' % i)
                with zipfile.ZipFile(path, 'w') as archive:
                    for name, content in (('long.md', b'synthetic text\n' * 150000), ('leaf.md', BODY)):
                        archive.writestr(name, content)
                        expected['S%d/%s' % (i, name)] = content
                    archive.writestr('unselected.txt', b'omitted')
                paths.append(str(path))
            preview = store.prepare(paths)
            receipt = store.bind(preview['token'], RUN, list(expected))
            self.assertEqual(store.open(RUN, receipt), expected)
            path.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                store.open(RUN, receipt)
