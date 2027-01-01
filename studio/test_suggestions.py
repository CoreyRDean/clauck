"""Verify that follow-up reads work for both clients without repeating writes."""
import json
from pathlib import Path
import tempfile
import unittest

import bridge
import examples
from suggestions import next_steps


class Suggestions(unittest.TestCase):
    def test_follow_real_results_across_clients(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / 'workspace'
            cli = bridge.Session(home, actor='cli')
            mcp = bridge.Session(home, actor='mcp')
            try:
                source = examples.cycle('Local', [
                    examples.node('text', 'Text', 'input', 0),
                    examples.node('trim', 'Trim', 'script', 1, op='trim', arg='')
                ], [('text', 'trim')])
                saved = cli.call('save', dict(graph=source))
                request = dict(graph=source, inputs={'text': '  private  '}, grants=[], occurrence='a'*32)
                start = cli.call('start', request)
                replay = mcp.call('start', request)
                self.assertTrue(start['created'])
                self.assertFalse(replay['created'])
                self.assertEqual(next_steps('start', start, actor='cli'),
                                 next_steps('start', replay, actor='mcp'))
                for session in (cli, mcp):
                    visible = {op['name'] for op in session.capabilities() if op['mode'] == 'read'}
                    for name, result in [('save', saved), ('start', replay),
                                         ('inbox', session.call('inbox', {})),
                                         ('graph-list', session.call('graph-list', {}))]:
                        steps = next_steps(name, result, actor=session.actor)
                        self.assertTrue(steps)
                        self.assertNotIn('private', json.dumps(steps))
                        for step in steps:
                            self.assertIn(step['operation'], visible)
                            view = session.call(step['operation'], step['arguments'])
                            if name == 'save':
                                self.assertEqual(view['graph'], source)
                            if name in ('start', 'inbox'):
                                self.assertEqual(view['states']['trim']['attempts'], 1)
                                self.assertEqual(view['states']['trim']['output'], 'private')
            finally:
                mcp.close()
                cli.close()

    def test_list_bounds_and_priority(self):
        ids = [str(i)*32 for i in range(6)]
        pending = dict(id=ids[3], node='gate', prompt='secret', token='secret')
        result = dict(items=[pending, pending], runs=[dict(id=i) for i in ids])
        steps = next_steps('inbox', result, actor='mcp')
        self.assertEqual([s['arguments'] for s in steps], [dict(id=i) for i in (ids[3], ids[0], ids[1])])
        self.assertNotIn('secret', json.dumps(steps))
        self.assertEqual(result['items'], [pending, pending])
        pin = 'a'*64
        items = [dict(origin='file', pin='b'*64), dict(origin='saved', pin=pin)] * 100000
        steps = next_steps('graph-list', dict(items=items), actor='cli')
        self.assertEqual([s['arguments'] for s in steps], [dict(pin=pin)])

    def test_handoff_and_proposals(self):
        receipt = 'b'*64
        for actor in ('cli', 'mcp'):
            record = dict(receipt=receipt, note='secret', token='secret')
            for name, result, op in [('handoff-submit', record, 'handoff-open'),
                                     ('build', record, 'proposal'),
                                     ('proposals', dict(items=[record]*2), 'proposal')]:
                step, = next_steps(name, result, actor=actor)
                self.assertEqual(step['operation'], op)
                self.assertEqual(step['arguments'], dict(receipt=receipt))
                self.assertNotIn('secret', json.dumps(step))

    def test_roadmap_uses_current_checkpoint(self):
        result = dict(id='a'*32, digest='c'*64, events=[dict(seq=1), dict(seq=3)], hasRoadmap=True)
        step, = next_steps('read', result, actor='mcp')
        self.assertEqual(step['operation'], 'run-roadmap')
        self.assertEqual(step['arguments'], dict(id=result['id'], digest=result['digest'], seq=3))
        for override in (dict(needsBaseline=True), dict(events=[]), dict(events=[dict(seq=True)]),
                         dict(events=[None]), dict(hasRoadmap=False), dict(digest='bad')):
            self.assertEqual(next_steps('read', dict(result, **override), actor='mcp'), [])

    def test_invalid_and_unknown_results(self):
        for op, result in [('start', None), ('start', dict(id='a'*32+'\n')),
                           ('start', dict(id=['a'*32])), ('save', dict(digest='A'*64)),
                           ('handoff-submit', dict(receipt='x'*1000000)),
                           ('inbox', dict(items='bad', runs=[None, {}])),
                           ('graph-list', dict(items=[{'pin': 'b'*64, 'origin': []}])),
                           ('pin', dict(digest='a'*64)), ('validate', dict(digest='b'*64)),
                           ('unknown', dict(id='a'*32)), ([], {})]:
            self.assertEqual(next_steps(op, result, actor='cli'), [])
        self.assertEqual(next_steps('start', dict(id='a'*32), actor='unknown'), [])
