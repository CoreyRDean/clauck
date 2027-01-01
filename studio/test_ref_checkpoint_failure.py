"""Withhold source replies when the journal cannot save the read."""
import json
import tempfile
import unittest
from unittest.mock import patch

import engine
import packet
from examples import cycle, node
from ref_tools import Reader


class ReferenceCheckpointFailure(unittest.TestCase):
    def test_failed_checkpoint_requires_explicit_retry_before_reply(self):
        for saved in (False, True):
            with self.subTest(saved=saved):
                self.verify_retry(saved)

    def verify_retry(self, after_save):
        tmp = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(tmp.cleanup)
        graph = cycle('Garden', [
            node('note', 'Note', 'input', 0),
            node('draft', 'Draft', 'agent', 1, out='object', fields=['title'],
                 prompt='Suggest a title.')
        ], [('note', 'draft')])
        calls, replies, failures = [], [], []
        checkpoint = engine._checkpoint

        def fail_reference(path, run, **kwargs):
            if run['events'][-1]['event'] == 'reference':
                failures.append(run['id'])
                if after_save:
                    checkpoint(path, run, **kwargs)
                raise OSError('synthetic checkpoint failure')
            return checkpoint(path, run, **kwargs)

        def invoke(prompt, schema, cancel, *, reader):
            calls.append(reader)
            replies.append(reader.call('read_source', {'id': 'S1/note.md'}))
            return {'title': 'Garden'}, {'synthetic': True, 'tools': True}

        def restart():
            return engine.Engine(tmp.name, invoke, reader_factory=lambda rid, receipt:
                                 Reader({'S1/note.md': b'violet petals'}))

        key, _ = restart().create_once(graph, {'note': 'Flower'}, ['inference'],
                                       'a' * 32, call_limit=2, reference='b' * 64)
        with patch.object(engine, '_checkpoint', fail_reference):
            failed = restart().advance(key)
        self.assertEqual(replies, [])
        self.assertEqual(failures, [key])
        self.assertEqual(failed['status'], 'uncertain')
        run = restart().read(key)
        state = run['states']['draft']
        self.assertEqual(state['status'], 'uncertain')
        self.assertEqual(run['callBudget']['used'], 1)
        records = [e['record'] for e in run['events'] if e['event'] == 'reference']
        self.assertEqual(len(records), int(after_save))
        self.assertEqual(next(e for e in run['events'] if e['event'] == 'error')['evidence'], records)
        with self.assertRaises(ValueError):
            calls[0].call('list_sources', {})
        with self.assertRaises(ValueError):
            restart().action(key, 'retry', 'draft', state['token'], '')
        self.assertEqual(len(calls), 1)
        restart().action(key, 'retry', 'draft', state['token'], 'I accept a duplicate attempt.')
        done = restart().advance(key)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['callBudget']['used'], 2)
        self.assertEqual(len(calls), 2)
        self.assertIsNot(calls[0], calls[1])
        reply, = replies
        self.assertEqual(json.loads(reply)['text'], 'violet petals')
        saved = restart().read(key)
        self.assertEqual(sum(e['event'] == 'reference' for e in saved['events']), 1 + int(after_save))
        packet.evidence(saved)
        self.assertNotIn('violet petals', json.dumps(saved))
