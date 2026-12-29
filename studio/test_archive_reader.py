"""Read-only evidence checks with artificial data. No active workspace is imported."""
import base64
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
import zipfile

import app
import archive_reader
import engine
import examples
import graph
import packet


def request(raw, expected=None):
    return dict(data=base64.b64encode(raw).decode(),
                expected=packet.sha(raw) if expected is None else expected)


def trial(root):
    n = examples.node
    g = examples.cycle('Private review', [
        n('source', 'Request', 'input', 0),
        n('agent', 'Draft', 'agent', 1, out='object', prompt='Write', fields=['title']),
        n('review', 'Reader', 'review', 2, out='object', criteria=['Name'], target='agent'),
        n('receipt', 'Archive', 'script', 3, out='object', op='bundle', arg=''),
        n('decision', 'Decision', 'human', 4, out='object', prompt='Decide', target='agent')
    ], [('source','agent'), ('agent','review'), ('review','receipt'), ('receipt','decision')])

    def simulated(prompt, schema, cancel):
        if 'pass' in schema['properties']:
            return {'pass':True, 'evidence':'North', 'feedback':'Synthetic only'}, {'simulated': True}
        return {'title':'North'}, {'simulated': True}

    service = engine.Engine(root, simulated)
    key = service.create(g, dict(source='A test'), ['inference'])
    for action in ('revise', 'approve'):
        wait = service.advance(key)
        service.action(key, action, 'decision', wait['states']['decision']['token'], 'Test only')
    completed = service.advance(key)
    return completed, packet.evidence(completed)


class Reader(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run, self.raw = trial(self.root/'source')

    def test_replay_does_not_import_or_resume(self):
        home = self.root/'other'
        model = Mock(side_effect=AssertionError('Unexpected invocation'))
        studio = app.Studio(home, model)
        self.addCleanup(studio.stop)
        def files():
            return {p: p.read_bytes() if p.is_file() else None for p in home.rglob('*')}
        before = files()
        for expected in (packet.sha(self.raw), ''):
            report = studio.request('inspect-evidence', request(self.raw, expected))
            self.assertEqual(report['matched'], bool(expected))
            self.assertEqual(report['bytes'], len(self.raw))
            self.assertEqual(report['sha256'], packet.sha(self.raw))
            self.assertEqual(len(report['nodes']), 5)
            self.assertEqual(graph.loads(report['journal']), self.run)
            saved = self.run['states']['receipt']['output']
            bundle, = report['bundles']
            docs = bundle.pop('documents')
            self.assertEqual(bundle, dict(node='receipt', gates=['decision'],
                             bytes=saved['bytes'], sha256=saved['sha256']))
            self.assertEqual(docs['review.json'], graph.encode(dict(title='North')).decode())
            self.assertIn('START-HERE.md', docs)
        self.assertEqual(before, files())
        model.assert_not_called()

    def test_exact_document_text_and_all_qualifying_gates(self):
        n = examples.node
        config = graph.encode(dict(version=1, documents={'quote.json':'/input', 'plain.txt':'/input'}))
        g = examples.cycle('Two decisions', [
            n('input','Text','input',0),
            n('zip','Archive','script',1,out='object',op='documents',arg=config.decode()),
            n('a','First','human',2,out='object',prompt='Check'),
            n('b','Second','human',2,out='object',prompt='Confirm')
        ], [('input','zip'), ('zip','a'), ('zip','b')])
        service = engine.Engine(self.root/'parallel', None)
        body = {'input':'"Exact"\\data\r\nAnother line'}
        key = service.create(g, body, [])
        for node in ('b','a'):
            wait = service.advance(key)
            service.action(key, 'approve', node, wait['states'][node]['token'])
        completed = service.advance(key)
        view = archive_reader.inspect(request(packet.evidence(completed)))
        bundle, = view['bundles']
        self.assertEqual(bundle['gates'], ['b','a'])
        self.assertEqual(bundle['documents']['quote.json'], graph.encode(body['input']).decode())
        self.assertEqual(bundle['documents']['plain.txt'], body['input'])

    def test_check_optional_pin_and_envelope_before_reading(self):
        for expected in (False, None, 1, 'a'*63, 'a'*64, 'not a hash', ' '):
            with self.assertRaises(ValueError):
                archive_reader.inspect(dict(request(self.raw), expected=expected))
        for invalid in (dict(data='====', expected=''), dict(data=77, expected=''),
                        dict(data='A'*4000004, expected=''), dict(data='', expected=''),
                        dict(request(self.raw), path='somewhere')):
            with self.assertRaises(ValueError):
                archive_reader.inspect(invalid)

    def test_reject_altered_current_and_superseded_records(self):
        for retired in (False, True):
            r = graph.loads(graph.encode(self.run))
            state = next(e['previous'] for e in r['events']
                         if e['event']=='invalidated' and e['node']=='review') if retired else r['states']['review']
            state['reviews'][0]['evidence'] = 'fixtureOnly'
            rebuilt = packet.packet({'graph.json':graph.encode(r['graph']), 'journal.json':graph.encode(r)})
            packet.verify(rebuilt, packet.sha(rebuilt))
            with self.assertRaises(ValueError) as err:
                archive_reader.inspect(request(rebuilt))
            self.assertNotIn('fixtureOnly', str(err.exception))

    def test_invalid_archives(self):
        files = packet.verify(self.raw, packet.sha(self.raw))
        for raw in (b'incomplete', self.raw[:-10], self.raw+b'trailing data',
                    packet.packet(dict(files, extra=b'unexpected')), packet.bundle({'text':'A'})[1],
                    packet.packet(dict(files, **{'graph.json':b'{}'}))):
            with self.assertRaises(ValueError):
                archive_reader.inspect(request(raw))

    def test_compressed_and_renamed_files_are_rejected(self):
        for compression, name in [(zipfile.ZIP_STORED, '../fixtureOnly'),
                                  (zipfile.ZIP_DEFLATED, 'graph.json')]:
            writer = io.BytesIO()
            with zipfile.ZipFile(writer, 'w', compression=compression) as z:
                z.writestr(name, b'a'*1024)
                z.writestr('journal.json', b'{}')
                z.writestr('manifest.json', b'{}')
            with self.assertRaises(ValueError) as err:
                archive_reader.inspect(request(writer.getvalue()))
            self.assertNotIn('fixtureOnly', str(err.exception))
