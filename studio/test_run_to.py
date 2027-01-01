"""Fresh graph slicing, real offline engine checkpoints and unchanged authority."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import bridge
import cycles
import engine
import examples
from examples import cycle, node
import graph
import inspection
import packet
import run_to


def plan(g, key):
    return run_to.plan(dict(graph=g, target=key))


class RunTo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.runtime = engine.Engine(self.home / 'runs', self.fail)

    def test_fresh_join_order_pins_and_duplicate(self):
        source = examples.library()[0]
        original = deepcopy(source)
        result = plan(source, 'headline')
        self.assertEqual(source, original)
        self.assertEqual(result['originalDigest'], graph.digest(original))
        g = result['graph']
        self.assertEqual(g['packages'], source['packages'])
        self.assertEqual(result['digest'], graph.digest(g))
        self.assertEqual(result['plan'], inspection.summary(g))
        self.assertEqual(set(graph.interface(g)[1]), {'headline'})
        self.assertEqual([n['id'] for n in g['nodes']], ['title', 'clean', 'headline'])
        self.assertNotIn('length', str(g['edges']))
        self.assertEqual(plan(source, 'title')['graph']['packages'], {})
        self.assertEqual(len(plan(source, 'card')['graph']['nodes']), 5)
        source['nodes'][0]['label'] = 'New draft'
        self.assertNotEqual(g['nodes'][0]['label'], 'New draft')
        key = '1' * 32
        args = g, {'title': '  Mint '}, [], key
        self.assertEqual(self.runtime.create_once(*args), (key, True))
        final = self.runtime.advance(key)
        self.assertEqual(final['states']['headline']['output'], 'MINT')
        self.assertEqual(set(final['states']), {'title', 'clean', 'clean/source', 'clean/trim', 'clean/valid', 'headline'})
        self.assertEqual(final['events'][0]['digest'], result['digest'])
        self.assertEqual(self.runtime.create_once(*args), (key, False))
        self.assertEqual(self.runtime.peek(key), final)
        with self.assertRaises(ValueError):
            self.runtime.create_once(g, {'title': 'New'}, [], key)
        evidence = packet.evidence(final)
        self.assertEqual(packet.verify(evidence, packet.sha(evidence))['graph.json'], graph.encode(g))

    def test_conditional_human_gate_and_inactive_target(self):
        source = examples.library()[1]
        g = plan(source, 'gate')['graph']
        for flag, status in ((False, 'skipped'), (True, 'waiting')):
            key = self.runtime.create(g, {'ready': flag}, [])
            state = self.runtime.advance(key)
            self.assertEqual(set(state['states']), {'ready', 'gate'})
            gate = state['states']['gate']
            self.assertEqual(gate['status'], status)
            self.assertNotIn('output', gate)
            if flag:
                self.assertEqual(state['status'], 'waiting')
                self.runtime.action(key, 'approve', 'gate', gate['token'])
                self.assertIs(self.runtime.advance(key)['states']['gate']['output'], True)
            else:
                self.assertEqual(state['status'], 'completed')

    def test_retry_keeps_scope_and_rejects_stale_checkpoint(self):
        g = plan(examples.library()[0], 'headline')['graph']
        key = self.runtime.create(g, {'title':' '}, [])
        failed = self.runtime.advance(key)
        self.assertEqual(failed['status'], 'failed')
        self.assertEqual(failed['states']['headline']['attempts'], 0)
        failed_key = 'clean/valid'
        checkpoint = failed['events'][-1]['seq']
        with self.assertRaises(ValueError):
            self.runtime.action(key, 'retry', failed_key, expected=checkpoint - 1)
        self.runtime.action(key, 'retry', failed_key, expected=checkpoint)
        again = self.runtime.advance(key)
        self.assertEqual(again['states'][failed_key]['retries'], 1)
        self.assertEqual(again['states'].keys(), failed['states'].keys())
        self.assertEqual(again['states']['headline']['attempts'], 0)

    def test_permissions_and_read_only_operations(self):
        g = cycle('Branches', [
            node('text','Title','input',0), node('other','Note','input',0,340),
            node('local','Trim','script',1,op='trim',arg=''),
            node('draft','Write','agent',1,340,out='object',prompt='Write',fields=['line']),
        ], [('text','local'),('other','draft')])
        args = dict(graph=g, target='local')
        request = app.Studio.request
        with patch.object(app, 'Studio', side_effect=AssertionError('Opened workspace')) as studio:
            result = request(None, 'run-to-plan', args)
            session = bridge.Session(home=self.home/'absent', actor='mcp')
            self.addCleanup(session.close)
            self.assertEqual(session.call('run-to-plan', args), result)
            studio.assert_not_called()
            self.assertFalse((self.home/'absent').exists())
        self.assertEqual(result['effects'], [])
        self.assertEqual(result['plan']['turns'], 0)
        with self.assertRaises(ValueError):
            self.runtime.create(result['graph'], {'text':'A'}, ['inference'])
        with self.assertRaises(ValueError):
            self.runtime.create(result['graph'], {'text':'A','other':'B'}, [])
        draft = plan(g,'draft')
        self.assertEqual(draft['effects'], ['inference'])
        self.assertEqual(draft['plan']['turns'], 1)
        with self.assertRaises(ValueError):
            session.call('start', dict(graph=draft['graph'], grants=[], inputs={'other':'B'}, occurrence='2'*32))
        with self.assertRaises(ValueError):
            self.runtime.create(draft['graph'], {'other':'B'}, [])

        key = self.runtime.create(draft['graph'], {'other':'B'}, ['inference'], call_limit=0)
        held = self.runtime.advance(key)
        self.assertEqual(held['status'], 'limited')
        self.assertEqual(held['callBudget']['used'], 0)
        with self.assertRaises(ValueError):
            run_to.plan(dict(args, grants=['inference']))

    def test_named_single_exit(self):
        g = examples.library()[0]
        next(e for e in g['edges'] if e['to'] == 'headline')['outlet'] = 'valid'
        scoped = plan(g, 'headline')['graph']
        key = self.runtime.create(scoped, {'title':' Mint '}, [])
        final = self.runtime.advance(key)
        self.assertEqual(final['states']['headline']['output'], 'MINT')

    def test_refuse_hidden_sibling_and_nested_target(self):
        g = examples.library()[0]
        split = cycles.extract(g, ['clean','headline'], 'Prepare')['graph']
        with self.assertRaisesRegex(ValueError, 'other steps'):
            plan(split, 'length')
        with self.assertRaisesRegex(ValueError, 'top-level'):
            plan(split,'cycle/headline')
        both = plan(split, 'card')['graph']
        key = self.runtime.create(both, {'title':' A '}, [])
        result = self.runtime.advance(key)
        self.assertEqual(result['states']['card']['output'], 'A · Source length 1')
        split['packages'][next(iter(split['packages']))]['version']='2.0.0'
        with self.assertRaises(ValueError):
            plan(split,'title')

    def test_nested_repeat_keeps_the_gate(self):
        child = cycle('Review', [
            node('x','Text','input',0), node('approve','Confirm','human',1,prompt='Accept?')
        ], [('x','approve')])
        parent = cycle('Two checks', [
            node('text','Text','input',0),
            node('twice','Confirm twice','repeat',1,pin=graph.digest(child),limit=2),
            node('more','Upper','script',2,op='upper',arg='')
        ], [('text','twice'),('twice','more')], [child])
        result = plan(parent,'twice')
        self.assertEqual(len(result['plan']['gates']), 2)
        key = self.runtime.create(result['graph'], {'text':'A'}, [])
        for i in (1,2):
            state = self.runtime.advance(key)
            name = 'twice:' + str(i) + '/approve'
            self.assertEqual(state['status'],'waiting')
            self.runtime.action(key, 'approve', name, state['states'][name]['token'])
        final = self.runtime.advance(key)
        self.assertNotIn('more', final['states'])
        self.assertEqual(final['states']['twice']['output'], 'A')
