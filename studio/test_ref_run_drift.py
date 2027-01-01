"""Check a real single-run grant against a synthetic local adapter."""
import json
from pathlib import Path
import tempfile
import unittest

from engine import Engine
from examples import cycle, node
from ref_grants import Store
from ref_tools import Reader


class ReferenceRunDrift(unittest.TestCase):
    def test_drift_prevents_dispatch_and_restoration_allows_retry(self):
        tmp = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        home = root / 'studio'
        source = root / 'notes.md'
        source.write_bytes(b'violet')
        store = Store(home)
        review = store.prepare([str(source)])
        occurrence = 'ab' * 16
        name = 'S1/notes.md'
        receipt = store.bind(review['token'], occurrence, [name])
        calls = []

        def invoke(prompt, schema, cancel=None, *, reader=None):
            calls.append(reader)
            text = json.loads(reader.call('read_source', {'id': name}))['text']
            return {'color': text}, {'synthetic': True, 'tools': True}

        def restart():
            return Engine(home / 'runs', invoke, reader_factory=lambda run_id, receipt:
                          Reader(Store(home).open(run_id, receipt)))

        graph = cycle('Garden', [
            node('note', 'Note', 'input', 0),
            node('draft', 'Draft', 'agent', 1, out='object', fields=['color'],
                 prompt='Read the flower color.')
        ], [('note', 'draft')])
        key, created = restart().create_once(graph, {'note': 'Flower'}, ['inference'],
                                             occurrence, call_limit=2, reference=receipt)
        self.assertTrue(created)
        source.write_bytes(b'orange')
        failed = restart().advance(key)
        self.assertEqual(calls, [])
        self.assertEqual(failed['states']['draft']['status'], 'failed')
        self.assertNotIn(str(root), json.dumps(failed))
        self.assertNotIn('orange', json.dumps(failed))

        source.write_bytes(b'violet')
        restart().action(key, 'retry', 'draft', expected=failed['events'][-1]['seq'])
        done = restart().advance(key)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['states']['draft']['output'], {'color': 'violet'})
        self.assertEqual(len(calls), 1)
