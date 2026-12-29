"""Verify that a reference read survives interruption before model output."""
from tempfile import TemporaryDirectory
import unittest

from engine import Engine
from examples import cycle, node
import audit
import copy
import engine
import graph
import packet
from ref_tools import Reader


class AbruptStop(BaseException):
    pass


class InterruptedRead(unittest.TestCase):
    def test_read_persists_before_return_and_retry_starts_a_new_attempt(self):
        source = cycle('Label', [
            node('note', 'Note', 'input', 0),
            node('label', 'Label', 'agent', 1, out='object', prompt='Label the note', fields=['title'])
        ], [('note', 'label')])
        rid = 'a' * 32
        readers, checkpoints = [], []

        def factory(run_id, receipt):
            readers.append(Reader({'S1/note.md': b'private excerpt'}))
            return readers[-1]

        def references(run):
            return [(e['attempt'], e['ordinal'], e['record']) for e in run['events']
                    if e['event'] == 'reference']

        def invoke(prompt, schema, cancel, *, reader):
            if len(readers) == 1:
                reader.call('read_source', {'id': 'S1/note.md'})
                checkpoints.append(service.peek(rid))
                raise AbruptStop()
            reader.call('list_sources', {})
            return {'title': 'Oak'}, dict(tools=True, synthetic=True)

        with TemporaryDirectory() as root:
            service = Engine(root, invoke, reader_factory=factory)
            service.create_once(source, {'note': 'Tree'}, ['inference'], rid,
                                reference='b' * 64, call_limit=2)
            with self.assertRaises(AbruptStop):
                service.advance(rid)
            reopened = Engine(root, invoke, reader_factory=factory)
            observed = reopened.peek(rid, activity=True)
            reopened.recover(rid, observed['needsRecovery'])
            recovered = reopened.peek(rid)
            state = recovered['states']['label']
            self.assertEqual(state['status'], 'uncertain')
            self.assertEqual(recovered['callBudget']['used'], 1)
            with self.assertRaises(ValueError):
                reopened.action(rid, 'retry', 'label', state['token'], '')
            self.assertEqual(len(readers), 1)
            reopened.action(rid, 'retry', 'label', state['token'], 'I accept possible duplicate cost.')
            done = reopened.advance(rid)
            self.assertEqual(done['status'], 'completed')
            self.assertEqual(done['callBudget']['used'], 2)

        audit.reference_trace(recovered, engine._Plan(source))
        with self.assertRaises(ValueError):
            packet.evidence(recovered)
        raw = packet.evidence(done)
        journal = packet.verify(raw, packet.sha(raw))['journal.json']
        self.assertEqual(journal, graph.encode(done))
        self.assertNotIn(b'private excerpt', journal)
        first = (1, 1, readers[0].evidence[0])
        second = (2, 1, readers[1].evidence[0])
        for checkpoint in (checkpoints[0], observed, recovered):
            self.assertEqual(references(checkpoint), [first])
        self.assertEqual(references(done), [first, second])
        terminal, = [e for e in done['events'] if e['event'] in ('inference', 'error')]
        self.assertEqual(terminal['evidence'], [second[2]])

        for edit in ('remove', 'attempt', 'ordinal', 'record', 'digest', 'mode'):
            changed = copy.deepcopy(done)
            events = changed['events']
            read = next(e for e in events if e['event'] == 'reference')
            if edit == 'remove':
                events.remove(read)
                for index, event in enumerate(events, 1):
                    event['seq'] = index
            elif edit == 'record':
                read['record']['results'][0]['end'] -= 1
            elif edit == 'digest':
                read['evidenceDigest'] = '1' * 64
            elif edit == 'mode':
                next(e for e in events if 'referenceMode' in e).pop('referenceMode')
            else:
                read[edit] = 2
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                packet.evidence(changed)

        # Legacy attempts had no checkpoint events or interrupted reader receipt.
        legacy = copy.deepcopy(done)
        legacy['events'] = [e for e in legacy['events'] if e['event'] != 'reference']
        for index, e in enumerate(legacy['events'], 1):
            e['seq'] = index
            e.pop('referenceMode', None)
            if e['event'] == 'interrupted':
                for field in ('attempt', 'evidence', 'evidenceDigest'):
                    e.pop(field)
            elif e['event'] == 'inference':
                e.update(engine.reference_record(legacy, e['node'], e['attempt'], e['evidence']))
        packet.evidence(legacy)

    def test_cancel_blocks_later_calls_and_retains_only_prepared_replies(self):
        def invoke(prompt, schema, cancel, *, reader):
            reader.call('list_sources', {})
            service.action(rid, 'cancel')
            reader.call('read_source', {'id': 'S1/note.md'})
            self.fail('A cancelled read returned a reply')

        with TemporaryDirectory() as root:
            source = cycle('Label', [
                node('note', 'Note', 'input', 0),
                node('label', 'Label', 'agent', 1, out='object', prompt='Label', fields=['title'])
            ], [('note', 'label')])
            reader = Reader({'S1/note.md': b'private excerpt'})
            service = Engine(root, invoke, reader_factory=lambda *args: reader)
            rid, _ = service.create_once(source, {'note': 'Tree'}, ['inference'], 'f' * 32,
                                         reference='c' * 64)
            service.advance(rid)
            run = service.peek(rid)
        self.assertEqual(run['status'], 'cancelled')
        audit.reference_trace(run, engine._Plan(source))
        self.assertEqual(len(reader.evidence), 1)
        self.assertEqual(next(e for e in run['events'] if e['event'] == 'error')['evidence'], reader.evidence)
        self.assertNotIn(b'private excerpt', graph.encode(run))
