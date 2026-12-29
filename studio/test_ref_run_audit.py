"""Exercise offline replay across reference failures, retries, and changes."""
import copy
import json
import tempfile
import unittest

import engine
import graph
import packet
from examples import cycle, node
from ref_tools import Reader


class ReferenceRunAudit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.graph = cycle('Label', [
            node('note', 'Note', 'input', 0),
            node('label', 'Label', 'agent', 1, out='object', prompt='Label the note', fields=['title'])
        ], [('note', 'label')])
        self.root = tmp.name
        self.rid, self.receipt = 'a' * 32, 'b' * 64
        self.args = (self.graph, {'note': 'Oak'}, ['inference'], self.rid)
        self.readers = []

    def factory(self, run_id, receipt):
        self.assertEqual((run_id, receipt), (self.rid, self.receipt))
        reader = Reader({'S1/note.md': '🍁 amber needle'.encode()})
        self.readers.append(reader)
        return reader

    def answer(self, prompt, schema, cancel, *, reader):
        if len(self.readers) == 1:
            reader.call('read_source', {'id': 'S1/note.md', 'limit': 4})
            raise RuntimeError('private error')
        reader.call('list_sources', {})
        reader.call('search_sources', {'query': 'amber'})
        reader.call('read_source', {'id': 'S1/not-approved.md'})
        output = {'title': 'Label'}
        return output, dict(adapter='codex', tools=True, synthetic=True, attempted=True, ephemeral=True,
                            structured=True, auth='chatgpt', includedCheck=True, outcome='completed',
                            outputDigest=graph.digest(output), callDigest='9' * 64)

    def test_replay_preserves_failed_reads_and_fresh_attempts(self):
        service = engine.Engine(self.root, self.answer, reader_factory=self.factory)
        service.create_once(*self.args, call_limit=2, reference=self.receipt)
        failed = service.advance(self.rid)
        state = failed['states']['label']
        self.assertEqual(state['status'], 'uncertain')
        service.action(self.rid, 'retry', 'label', state['token'], 'I accept a duplicate attempt.')
        done = service.advance(self.rid)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['callBudget']['used'], 2)
        records = [e for e in done['events'] if e['event'] in ('error', 'inference')]
        self.assertEqual([e['evidence'] for e in records], [r.evidence for r in self.readers])
        self.assertEqual([len(e['evidence']) for e in records], [1, 3])
        for secret in ('private error', 'amber', 'needle', 'not-approved', '🍁'):
            self.assertNotIn(secret, json.dumps(done, ensure_ascii=False))
        raw = packet.evidence(done)
        self.assertEqual(packet.verify(raw, packet.sha(raw))['journal.json'], graph.encode(done))
        for mutation in (
            lambda r, failed, ok: r.update(reference='d' * 64),
            lambda r, failed, ok: r.pop('reference'),
            lambda r, failed, ok: failed['evidence'][0]['results'][0].update(start=1),
            lambda r, failed, ok: failed.pop('evidence'),
            lambda r, failed, ok: ok['provenance'].update(tools=False),
            lambda r, failed, ok: ok.update(evidence=failed['evidence'], evidenceDigest=failed['evidenceDigest']),
            lambda r, failed, ok: r['events'][0].update(evidence=[]),
        ):
            changed = copy.deepcopy(done)
            mutation(changed, *(e for e in changed['events'] if e['event'] in ('error', 'inference')))
            with self.assertRaises(ValueError):
                packet.evidence(changed)
        self.assertEqual(len(self.readers), 2)

    def test_unavailable_reader_stops_before_invocation(self):
        calls = []
        service = engine.Engine(self.root, lambda *a, **kw: calls.append(kw))
        service.create_once(*self.args, reference=self.receipt)
        run = service.advance(self.rid)
        self.assertFalse(calls)
        self.assertEqual(run['states']['label']['status'], 'failed')
        self.assertEqual(next(e for e in run['events'] if e['event'] == 'error')['evidence'], [])

    def test_no_reference_maintains_legacy_signature_and_rejects_tools(self):
        calls = []
        def invoke(prompt, schema, cancel):
            calls.append(prompt)
            return {'title': 'ok'}, dict(tools=True)
        service = engine.Engine(self.root, invoke, reader_factory=self.factory)
        service.create_once(*self.args)
        run = service.advance(self.rid)
        self.assertEqual(len(calls), 1)
        self.assertFalse(self.readers)
        self.assertEqual(run['status'], 'uncertain')
        self.assertTrue(all('evidence' not in e for e in run['events']))

    def test_unused_selected_tools_can_replay_offline(self):
        def invoke(prompt, schema, cancel, *, reader):
            return {'title': 'ok'}, dict(tools=True, synthetic=True)
        service = engine.Engine(self.root, invoke, reader_factory=self.factory)
        service.create_once(*self.args, reference=self.receipt)
        done = service.advance(self.rid)
        event = next(e for e in done['events'] if e['event'] == 'inference')
        self.assertEqual(event['evidence'], [])
        packet.evidence(done)
        for records in ([{'tool': 'read_source', 'text': 'untrusted'}],
                        [{'tool': 'unknown', 'bytes': 32769}],
                        [{'tool': 'read_source', 'bytes': 1, 'sha256': '1'*64,
                          'results': [dict(id='S1/../a', start=0, end=0, sha256='2'*64)]}]):
            event.update(engine.reference_record(done, 'label', event['attempt'], records))
            with self.assertRaises(ValueError):
                packet.evidence(done)

    def test_cancel_after_read_keeps_record_and_discards_output(self):
        def invoke(prompt, schema, cancel, *, reader):
            reader.call('list_sources', {})
            service.action(self.rid, 'cancel')
            return {'title': 'discard'}, dict(tools=True, synthetic=True)
        service = engine.Engine(self.root, invoke, reader_factory=self.factory)
        service.create_once(*self.args, reference=self.receipt)
        run = service.advance(self.rid)
        self.assertEqual(run['status'], 'cancelled')
        self.assertNotIn('output', run['states']['label'])
        self.assertEqual(next(e for e in run['events'] if e['event'] == 'inference')['evidence'],
                         self.readers[0].evidence)
