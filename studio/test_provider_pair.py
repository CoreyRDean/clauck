"""Compare two inference routes using only synthetic offline transport."""
import copy
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

import codex_adapter
import engine
import graph
import packet
import test_codex_adapter as wire
from test_runtime_portability import workflow


class ProviderPair(unittest.TestCase):
    def setUp(self):
        self.definition = workflow()
        self.original = graph.encode(self.definition)
        self.inputs = {'source': 'garden'}
        self.grants = ['inference']
        self.folders = []
        for _ in range(2):
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            self.folders.append(folder.name)
        # Compose the fixture rather than inheriting its test methods.
        self.offline = wire.Offline()
        self.addCleanup(self.offline.doCleanups)
        self.offline.setUp()
        self.addCleanup(self.offline.tearDown)

    def exercise(self, use_codex, invalid):
        answer = {'title': False if invalid else 'Garden'}
        frozen = graph.encode([self.inputs, self.grants])
        requests = []
        receipts, failures = [], []

        def dispatch(prompt, schema, *, cancel):
            requests.append((prompt, copy.deepcopy(schema)))
            if not use_codex:
                return answer.copy(), dict(provider='neutral', simulated=True,
                                           raw='omit', structured=1, elapsedMs=-1)
            self.offline.prompt = prompt
            self.offline.raw = json.dumps(answer)
            with patch.object(wire, 'SCHEMA', schema):
                try:
                    result, receipt = codex_adapter.invoke(prompt, schema, cancel)
                except codex_adapter.AdapterError as exc:
                    failures.append((exc.code, exc.attempted))
                    raise
            receipts.append(receipt)
            return result, receipt

        invoke = Mock(side_effect=dispatch)
        service = engine.Engine(self.folders[int(use_codex)], invoke)
        with self.assertRaises(ValueError):
            service.create(self.definition, self.inputs, [])
        invoke.assert_not_called()
        self.assertFalse(self.offline.children)
        key = service.create(self.definition, self.inputs, self.grants, call_limit=1)
        run = service.advance(key)
        invoke.assert_called_once()
        self.assertEqual(len(self.offline.children), int(use_codex))
        self.assertEqual(graph.encode([self.inputs, self.grants]), frozen)
        self.assertEqual(failures, [('invalid_output', True)] if invalid and use_codex else [])
        self.assertEqual(graph.encode(self.definition), self.original)
        self.assertEqual(graph.encode(run['graph']), self.original)
        self.assertEqual(run['grants'], ['inference'])
        self.assertEqual(run['callBudget'], dict(initial=1, maximum=1, used=1))
        prompt, schema = requests[0]
        self.assertEqual(schema['required'], ['title'])
        self.assertIs(schema['additionalProperties'], False)
        self.assertEqual(schema['properties']['title']['type'], 'string')
        states = run['states']
        self.assertEqual(states['local']['output'], 'GARDEN')
        self.assertEqual(states['local']['status'], 'completed')
        draft = states['draft']
        self.assertEqual(draft['attempts'], 1)
        self.assertEqual(draft['retries'], 0)
        starts = [e['node'] for e in run['events'] if e['event'] == 'started']
        self.assertEqual(starts.count('draft'), 1)
        events = [e for e in run['events'] if e['event'] == 'inference']
        self.assertNotIn('synthetic-sensitive-value', json.dumps(run))
        if invalid:
            self.assertEqual(run['status'], 'uncertain')
            self.assertEqual(draft['status'], 'uncertain')
            self.assertNotIn('output', draft)
            self.assertEqual(states['record']['attempts'], 0)
            self.assertFalse(events)
            self.assertFalse(receipts)
            with self.assertRaises(ValueError):
                packet.evidence(service.read(key))
        else:
            self.assertEqual(run['status'], 'completed')
            self.assertEqual(draft['output'], {'title': 'Garden'})
            self.assertEqual(states['record']['output'],
                             {'local': 'GARDEN', 'draft': {'title': 'Garden'}})
            event, = events
            self.assertEqual(event['response'], graph.digest(answer))
            meta = event['provenance']
            if use_codex:
                receipt, = receipts
                self.assertEqual(receipt['outcome'], 'completed')
                self.assertEqual(receipt['speed'], 'default')
                for field in ('model', 'adapter', 'version', 'provider', 'effort', 'tools', 'includedCheck'):
                    self.assertEqual(meta[field], receipt[field])
                for field in ('synthetic-sensitive-value', 'balance', 'email',
                              'accountId', 'Garden', prompt):
                    self.assertNotIn(field, json.dumps([receipt, meta]))
            else:
                self.assertEqual(meta, dict(provider='neutral', simulated=True))
            service.invoke = None
            archive = packet.evidence(service.read(key))
            files = packet.verify(archive, packet.sha(archive))
            self.assertEqual(files['graph.json'], self.original)
            replay = graph.loads(files['journal.json'])
            self.assertEqual(packet.evidence(replay), archive)
            replay['states']['draft']['output']['title'] = 'Changed'
            with self.assertRaises(ValueError):
                packet.evidence(replay)
        self.assertEqual(service.advance(key)['states'], states)
        invoke.assert_called_once()
        self.assertEqual(len(self.offline.children), int(use_codex))
        return requests

    def test_accepted_and_replayed(self):
        self.assertEqual(self.exercise(False, False), self.exercise(True, False))

    def test_wrong_type_without_retry(self):
        self.assertEqual(self.exercise(False, True), self.exercise(True, True))


if __name__ == '__main__':
    unittest.main()
