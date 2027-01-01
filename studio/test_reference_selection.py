"""Exercise synthetic selections without a provider, browser or installed runtime."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import privacy
from ref_grants import Store
from ref_tools import Reader


RUN = '12' * 16


class ReferenceSelection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = Store(self.root / 'home')

    def test_numbered_collection_beyond_list_budget(self):
        archive = self.root / 'library.zip'
        documents = {'reports/%04d.md' % n: b'Field note\n' * 196 for n in range(1024)}
        name = 'reports/1023.md'
        documents[name] += '海 sentinel page'.encode()
        with zipfile.ZipFile(archive, 'w') as out:
            for key, data in documents.items():
                out.writestr(key, data)
            out.writestr('reports/1024.md', 'sentinel withheld')
            out.writestr('reports/1025.py', 'password = "fixture only"')
        self.assertGreater(archive.stat().st_size, 2 * 1024**2)
        review = self.store.prepare([str(archive)])
        entries = review['sources'][0]['entries']
        self.assertEqual(len(entries), 1026)
        self.assertNotIn(str(self.root), json.dumps(review))
        chosen = ['S1/' + k for k in documents]
        self.assertEqual(sum(not e['reason'] for e in entries), len(chosen) + 1)
        with self.assertRaises(ValueError):
            self.store.bind(review['token'], RUN, chosen + ['S1/reports/1025.py'])
        receipt = self.store.bind(review['token'], RUN, chosen)
        reader = Reader(self.store.open(RUN, receipt))
        page = json.loads(reader.call('list_sources', {'offset': 1022}))
        self.assertEqual((page['total'], page['next']), (1024, None))
        for query in ('1023.md', 'sentinel'):
            hit, = json.loads(reader.call('search_sources', {'query': query}))['results']
            self.assertEqual(hit['id'], 'S1/' + name)
            self.assertEqual(hit['text'].encode(), documents[name][hit['start']:hit['end']])
        self.assertIn('sentinel', hit['text'])
        denied = reader.call('read_source', {'id': 'S1/reports/1024.md'})
        self.assertIn('error', json.loads(denied))
        records = json.dumps(reader.evidence)
        for omitted in ('sentinel', '1024.md', 'withheld', 'fixture only', str(self.root)):
            self.assertNotIn(omitted, records + denied)

    def test_quoted_passphrases_are_inactive_before_any_partial_read(self):
        folder = self.root / 'code'
        folder.mkdir()
        samples = [b'password = "x fixture only"', b'{"api_key":" fixture only"}',
                   b"client_secret = 'y fixture only'"]
        for i, data in enumerate(samples):
            (folder / ('%02d.py' % i)).write_bytes(data)
        benign = b'print("How to change a password")\npassword = ""\n'
        (folder / '03.py').write_bytes(benign)
        review = self.store.prepare([str(folder)])
        for i, entry in enumerate(review['sources'][0]['entries']):
            name = 'S1/' + entry['name']
            with self.subTest(name=name):
                if i == len(samples):
                    self.assertEqual(entry['reason'], '')
                    self.assertEqual(json.loads(Reader({name: benign}).call(
                        'read_source', {'id': name}))['text'].encode(), benign)
                    continue
                self.assertEqual(entry['reason'], 'Possible credential')
                self.assertEqual(entry['sha256'], '')
                with self.assertRaises(privacy.Sensitive):
                    Reader({name: samples[i]})
        self.assertNotIn('fixture only', json.dumps(review))
