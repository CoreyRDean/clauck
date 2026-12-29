"""Exercise Studio's runtime boundary with synthetic, in-memory replies."""
import copy
import json
import tempfile
import unittest
from unittest.mock import Mock

import engine
import examples
import graph
import packet


class NoCapacity(Exception):
    code = 'unavailable'
    attempted = False


def workflow():
    return examples.cycle('Portable notes', [
        examples.node('source', 'Source', 'input', 0),
        examples.node('local', 'Uppercase', 'script', 1, 60, op='upper', arg=''),
        examples.node('draft', 'Draft', 'agent', 1, 290, 'object',
                      prompt='Give a short title.', fields=['title']),
        examples.node('record', 'Collect', 'script', 2, out='object', op='collect', arg='')
    ], [('source', 'local'), ('source', 'draft'), ('local', 'record'), ('draft', 'record')])


class Fixtures:
    def __init__(self, mode):
        self.mode = mode

    def __call__(self, prompt, schema, *, cancel):
        if self.mode == 'full':
            raise NoCapacity()
        title = False if self.mode == 'malformed' else 'Garden'
        return {'title': title}, dict(provider='fixture', simulated=True, structured=1,
                                      elapsedMs=-1, extra='omit', model='x' * 80)


class Transport:
    replies = {
        'ok': '{"v":1,"status":"ok","body":{"title":"Garden"},"ms":4}',
        'malformed': '{"v":1,"status":"ok","body":{"title":7},"ms":4}',
        'full': '{"v":1,"status":"full"}',
    }

    def __init__(self, mode):
        self.reply = self.replies[mode]

    def __call__(self, prompt, schema, *, cancel):
        frame = json.loads(self.reply)
        if type(frame) is not dict or type(frame.get('v')) is not int or frame['v'] != 1:
            raise ValueError('Unsupported reply version')
        if frame.get('status') == 'full':
            raise NoCapacity()
        if frame.get('status') != 'ok' or type(frame.get('ms')) is not int:
            raise ValueError('Invalid transport reply')
        return frame['body'], dict(provider='transport', simulated=True, elapsedMs=frame['ms'],
                                   raw=self.reply, cost=10**11, callDigest='invalid')


class RuntimePortability(unittest.TestCase):
    def setUp(self):
        self.definition = workflow()
        self.inputs = {'source': 'garden'}
        self.grants = ['inference']
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name

    def exercise(self, runtime, mode):
        invoke = Mock(side_effect=runtime(mode))
        service = engine.Engine(self.root, invoke)
        with self.assertRaises(ValueError):
            service.create(self.definition, self.inputs, [])
        invoke.assert_not_called()
        key = service.create(self.definition, self.inputs, self.grants)
        run = service.advance(key)
        self.assertEqual(run['graph'], self.definition)
        self.assertEqual(run['grants'], self.grants)
        self.assertEqual(run['states']['local']['output'], 'GARDEN')
        self.assertEqual(run['states']['local']['status'], 'completed')
        starts = [e['node'] for e in run['events'] if e['event'] == 'started']
        self.assertEqual(starts.count('draft'), 1)
        self.assertEqual(run['states']['draft']['retries'], 0)
        invoke.assert_called_once()
        return service, key, run, invoke

    def test_equivalent_results_and_offline_replay(self):
        requests = []
        for runtime, provider in ((Fixtures, 'fixture'), (Transport, 'transport')):
            with self.subTest(provider=provider):
                service, key, run, invoke = self.exercise(runtime, 'ok')
                requests.append(invoke.call_args.args)
                self.assertEqual(run['status'], 'completed')
                expected = {'local': 'GARDEN', 'draft': {'title': 'Garden'}}
                self.assertEqual(run['states']['record']['output'], expected)
                event, = [e for e in run['events'] if e['event'] == 'inference']
                metadata = dict(provider=provider, simulated=True)
                if runtime is Transport:
                    metadata['elapsedMs'] = 4
                self.assertEqual(event['provenance'], metadata)
                self.assertEqual(event['response'], graph.digest(expected['draft']))
                service.invoke = None
                archive = packet.evidence(service.read(key))
                files = packet.verify(archive, packet.sha(archive))
                self.assertEqual(files['graph.json'], graph.encode(self.definition))
                altered = copy.deepcopy(run)
                altered['states']['draft']['output']['title'] = 'Changed'
                with self.assertRaises(ValueError):
                    packet.evidence(altered)
                invoke.assert_called_once()
        self.assertEqual(requests[0], requests[1])

    def test_ungranted_or_malformed_tools_receipts_stop_before_downstream(self):
        for tools in (True, 1, 'yes', None):
            with self.subTest(tools=tools):
                invoke = Mock(return_value=({'title': 'Garden'}, {'tools': tools}))
                service = engine.Engine(self.root, invoke)
                key = service.create(self.definition, self.inputs, self.grants)
                run = service.advance(key)
                self.assertEqual(run['states']['draft']['status'], 'uncertain')
                self.assertEqual(run['states']['record']['attempts'], 0)
                self.assertEqual(service.advance(key)['states'], run['states'])
                invoke.assert_called_once()

    def test_fail_closed_without_redispatch(self):
        for runtime in (Fixtures, Transport):
            for mode, status in (('malformed', 'uncertain'), ('full', 'failed')):
                with self.subTest(runtime=runtime.__name__, mode=mode):
                    service, key, run, invoke = self.exercise(runtime, mode)
                    self.assertEqual(run['status'], status)
                    draft = run['states']['draft']
                    self.assertEqual(draft['status'], status)
                    self.assertNotIn('output', draft)
                    if mode == 'full':
                        self.assertEqual(draft['error'], 'unavailable')
                    self.assertEqual(run['states']['record']['attempts'], 0)
                    self.assertFalse(any(e['event'] == 'inference' for e in run['events']))
                    again = service.advance(key)
                    self.assertEqual(again['states'], run['states'])
                    invoke.assert_called_once()
                    with self.assertRaises(ValueError):
                        packet.evidence(again)


if __name__ == '__main__':
    unittest.main()
