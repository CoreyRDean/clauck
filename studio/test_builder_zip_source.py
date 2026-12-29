"""Check exact ZIP sources across Studio preview, proposal and local execution."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import app
import builder
from examples import cycle, node
import graph
import packet


class ZipSource(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.studio = app.Studio(Path(folder.name), self.invoke)
        self.addCleanup(self.studio.stop)
        child = cycle('Styles', [
            node('word', 'Word', 'input', 0),
            node('loud', 'Upper', 'script', 1, op='upper', arg=''),
            node('soft', 'Lower', 'script', 1, 380, op='lower', arg=''),
        ], [('word', 'loud'), ('word', 'soft')])
        source = cycle('Notes', [
            node('word', 'Word', 'input', 0),
            node('pair', 'Both', 'cycle', 1, out='object', pin=graph.digest(child)),
        ], [('word', 'pair')], [child])
        intent = ('New script pack receives pair as styles. Use op documents. Set the exact JSON below.\n'
                  '{"version":1,"documents":{"Whole.json":"/styles"}}')
        self.data = dict(graph=source, intent=intent, mode='codex', keep=True)
        self.calls = []

    def invoke(self, prompt, schema, cancel):
        self.calls.append(prompt)
        draft = graph.loads(prompt[len(builder.RULES):])['current']
        draft['nodes'].append(node('pack', 'Pack', 'script', 2, out='object', op='documents', arg=''))
        edge = {'from':'pair', 'port':'styles', 'to':'pack', 'type':'object', 'when':'always'}
        if self.narrow:
            edge.update(outlet='loud', type='text')
        draft['edges'].append(edge)
        return dict(graph=graph.encode(draft).decode(), question='', summary=''), dict(simulated=True)

    def turn(self, narrow):
        self.narrow = narrow
        request = self.studio.request
        view = request('build-preview', self.data)
        return request('build', dict(self.data, confirmed=True, material=view['material'], ticket=view['ticket']))

    def archive(self, draft):
        engine = self.studio.engine
        archives = []
        original = packet.documents

        def record(values, raw):
            result = original(values, raw)
            archives.append(result[1])
            return result

        with patch.object(packet, 'documents', record):
            run = engine.advance(engine.create(draft, {'word':'Sky'}, []))
        self.assertEqual(run['status'], 'completed')
        with zipfile.ZipFile(io.BytesIO(archives[0])) as archive:
            return json.loads(archive.read('Whole.json'))

    def test_reject_narrowed_source_and_retry(self):
        with self.assertRaisesRegex(builder.InvalidProposal, 'ZIP') as failure:
            self.turn(True)
        self.assertEqual(failure.exception.repair, 'files')
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(list(self.studio.proposals.iterdir()))
        self.data['repair'] = failure.exception.repair
        result = self.turn(False)
        draft = self.studio.request('proposal', dict(receipt=result['receipt']))['graph']
        self.assertEqual(draft, result['graph'])
        self.assertEqual(self.archive(draft), {'loud':'SKY', 'soft':'sky'})
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(all('Whole.json' not in prompt for prompt in self.calls))

    def test_explicit_field_in_file_list_selects_one_exit(self):
        self.data['intent'] = self.data['intent'].replace('/styles', '/styles/soft')
        self.assertEqual(self.archive(self.turn(False)['graph']), 'sky')

    def test_single_exit_retains_the_same_value(self):
        source = self.data['graph']
        child = next(iter(source['packages'].values()))
        child['nodes'].pop()
        child['edges'].pop()
        pin = graph.digest(child)
        source['packages'] = {pin:child}
        source['nodes'][1].update(out='text', config=dict(pin=pin))
        self.assertEqual(self.archive(self.turn(True)['graph']), 'SKY')
