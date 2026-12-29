"""First save of an edited legacy copy, using only a temporary library."""
import tempfile
import unittest
from pathlib import Path

import app
import examples
import graph


class CopyRepair(unittest.TestCase):
    def test_blank_criterion_preserves_source_and_reserves_new_name(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        host = app.Studio(Path(tmp.name) / 'studio')
        self.addCleanup(host.stop)
        source = examples.cycle('Old filter', [
            examples.node('text', 'Text', 'input', 0),
            examples.node('check', 'Match', 'check', 1, op='contains', arg='word')
        ], [('text', 'check')])
        source['nodes'][1]['config']['arg'] = ''
        original = graph.encode(source)
        pin = graph.digest(source)
        path = host.library / (pin + '.json')
        path.write_bytes(original)
        draft, = host.saved_graphs([])
        draft['name'] = 'New filter'

        def save():
            return host.request('copy-graph', dict(graph=draft, originalName=source['name'],
                                                   name=draft['name'], version=draft['version']))

        with self.assertRaises(graph.EmptyCriterion):
            save()
        self.assertEqual(list(host.library.glob('*.json')), [path])
        draft['nodes'][1]['config']['arg'] = 'sprout'
        draft['name'] = 'Ｏld FILTER'
        with self.assertRaisesRegex(ValueError, 'already in use'):
            save()
        draft['name'] = 'New filter'
        result = save()
        self.assertEqual(result['digest'], graph.digest(draft))
        self.assertEqual((host.library / (result['digest'] + '.json')).read_bytes(), graph.encode(draft))
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(host.versions.chain(pin), [])
