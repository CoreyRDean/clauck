"""Synthetic evidence must obey the same byte limits as live execution."""
import tempfile
import unittest

import call_limit
import engine
import examples
import graph
import packet


class JournalSize(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []

        def respond(prompt, schema, cancel):
            self.calls.append(prompt)
            if 'pass' in schema['properties']:
                return {'pass': True, 'evidence': 'note', 'feedback': 'ok'}, {'synthetic': True}
            return {'text': 'note'}, {'synthetic': True}

        self.service = engine.Engine(folder.name, respond)

    def run_graph(self, *steps):
        nodes = [examples.node('source', 'Source', 'input', 0), *steps]
        edges = [(a['id'], b['id']) for a, b in zip(nodes, nodes[1:])]
        cycle = examples.cycle('Byte limits', nodes, edges)
        key = self.service.create(cycle, {'source': 'note'}, graph.effects(cycle))
        return self.service.advance(key)

    def assert_boundary(self, run, change):
        original = packet.evidence(run)
        for extra in (0, 1):
            copy = graph.loads(graph.encode(run))
            change(copy, graph.LIMIT + extra)
            if extra:
                with self.assertRaisesRegex(ValueError, 'exceed'):
                    packet.evidence(copy)
            else:
                packet.evidence(copy)
        self.assertEqual(original, packet.evidence(self.service.peek(run['id'])))

    @staticmethod
    def replace_output(run, key, output):
        state = run['states'][key]
        state['output'] = output
        state['version'] = graph.digest([run['id'], key, state['attempts'], state['versions'], output])
        for event in run['events']:
            if event['node'] == key and event['event'] == 'completed':
                event['version'] = state['version']
            if event['node'] == key and event['event'] == 'inference':
                event['response'] = graph.digest(output)

    def test_input_map_includes_keys(self):
        def change(run, size):
            inputs = run['inputs']
            inputs['source'] += 'x' * (size - len(graph.encode(inputs)))
            run['events'][0]['request'] = call_limit.request(run['graph'], inputs, [], False, None)
            self.replace_output(run, 'source', inputs['source'])

        self.assert_boundary(self.run_graph(), change)

    def test_agent_output_utf8(self):
        def change(run, size):
            output = {'text': 'é'}
            output['text'] += 'x' * (size - len(graph.encode(output)))
            self.replace_output(run, 'draft', output)

        draft = examples.node('draft', 'Draft', 'agent', 1, out='object', prompt='Write', fields=['text'])
        self.assert_boundary(self.run_graph(draft), change)
        self.assertEqual(len(self.calls), 1)

    def test_review_response_excludes_receipt_metadata(self):
        def change(run, size):
            response = {'pass': True, 'evidence': 'note', 'feedback': 'ok'}
            response['feedback'] += 'x' * (size - len(graph.encode(response)))
            run['states']['review']['reviews'][0].update(response)
            for event in run['events']:
                if event['event'] == 'assessed':
                    event['assessment'].update(response)
                if event['event'] == 'inference' and event['node'] == 'review':
                    event['response'] = graph.digest(response)

        draft = examples.node('draft', 'Draft', 'agent', 1, out='object', prompt='Write', fields=['text'])
        review = examples.node('review', 'Review', 'review', 2, out='object', target='draft', criteria=['Read'])
        self.assert_boundary(self.run_graph(draft, review), change)
        self.assertEqual(len(self.calls), 2)

    def test_oversized_reply_requires_explicit_retry(self):
        respond = self.service.invoke

        def oversized(prompt, schema, cancel):
            self.calls.append(prompt)
            return {'text': 'x' * graph.LIMIT}, {'synthetic': True}

        self.service.invoke = oversized
        draft = examples.node('draft', 'Draft', 'agent', 1, out='object', prompt='Write', fields=['text'])
        run = self.run_graph(draft)
        key = run['id']
        self.assertEqual(run['status'], 'uncertain')
        self.assertNotIn('output', run['states']['draft'])
        reopened = engine.Engine(self.service.root, respond)
        token = reopened.peek(key)['states']['draft']['token']
        with self.assertRaises(ValueError):
            reopened.action(key, 'retry', 'draft', token, '')
        self.assertEqual(len(self.calls), 1)
        reopened.action(key, 'retry', 'draft', token, 'Acknowledge duplicate risk')
        done = reopened.advance(key)
        self.assertEqual(done['states']['draft']['output'], {'text': 'note'})
        self.assertTrue(packet.evidence(done))
        self.assertEqual(len(self.calls), 2)
