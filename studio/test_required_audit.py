"""Recheck required inputs even if a journal carries consistent request hashes."""
import tempfile
import unittest
from unittest.mock import patch

import audit
import call_limit
import engine
from examples import cycle, node
import graph
import packet


class RequiredAudit(unittest.TestCase):
    def run_record(self, value, retry=False):
        child = cycle('Child', [
            node('item', 'Item', 'input', 0),
            node('copy', 'Copy', 'script', 1, op='identity', arg='')
        ], [('item', 'copy')])
        outer = cycle('Parent', [
            node('source', 'Source', 'input', 0),
            node('inner', 'Child', 'cycle', 1, pin=graph.digest(child))
        ], [('source', 'inner')], [child])
        with tempfile.TemporaryDirectory() as root:
            service = engine.Engine(root, None)
            rid = service.create(outer, {'source': value}, [])
            if retry:
                with patch.object(engine._Plan, 'forward', side_effect=ValueError('Simulated failure')):
                    failed = service.advance(rid)
                self.assertEqual(failed['states']['inner/item']['status'], 'failed')
                service.action(rid, 'retry', 'inner/item', expected=failed['events'][-1]['seq'])
            run = service.advance(rid)
        self.assertEqual(run['status'], 'completed')
        packet.evidence(run)
        return run

    def require_field(self, run, nested):
        g = run['graph']
        if nested:
            child = next(iter(g['packages'].values()))
            child['nodes'][0]['config']['required'] = True
            pin = graph.digest(child)
            g['packages'] = {pin: child}
            g['nodes'][1]['config']['pin'] = pin
        else:
            g['nodes'][0]['config']['required'] = True
        created = run['events'][0]
        created['digest'] = run['digest'] = graph.digest(g)
        for event in run['events']:
            if event['event'] == 'retry':
                event['graph'] = run['digest']
        created['request'] = call_limit.request(g, run['inputs'], run['grants'], created['step'])

    def test_blank_input_cannot_replay_as_required(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                run = self.run_record(' \t')
                self.require_field(run, nested)
                with self.assertRaises(ValueError):
                    audit.trace(run, engine._Plan(run['graph']))

    def test_matching_required_journal(self):
        run = self.run_record('x', retry=True)
        for nested in (False, True):
            self.require_field(run, nested)
            audit.trace(run, engine._Plan(run['graph']))

    def test_unknown_root_cannot_be_added_to_request(self):
        run = self.run_record('x')
        run['inputs']['extra'] = 'unexpected'
        self.require_field(run, False)
        with self.assertRaisesRegex(ValueError, 'Incorrect input names'):
            audit.trace(run, engine._Plan(run['graph']))
