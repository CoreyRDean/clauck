"""Synthetic window-level checks for the generated Cycle handoff and inspection."""
import json
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import decisions
import dynamic_cycle
import examples
import graph
import packet
import portable
from test_dynamic_runtime import generate, root, simple
from test_script_consent import flow


class Window(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.child = simple()
        self.calls = []
        self.studio = app.Studio(self.home, self.invoke)
        self.addCleanup(self.studio.stop)
        self.studio.engine.model_ready = lambda: True

    def invoke(self, prompt, schema, cancel=None, **kw):
        self.assertEqual(schema, dynamic_cycle.schema())
        self.calls.append(prompt)
        return dict(graph=json.dumps(self.child)), dict(
            synthetic=True, tools=False, callDigest=graph.digest(len(self.calls)))

    def window(self, op, **data):
        return self.studio.request(op, data, local_log=True)

    def read(self):
        self.studio.wait_for_work()
        return self.studio.engine.peek(self.key)

    def start(self, g, value=' Mint '):
        data = dict(graph=g, inputs=dict(seed=value), grants=graph.effects(g))
        with self.assertRaisesRegex(ValueError, 'Studio'):
            self.studio.request('start', data)
        self.key = self.window('start', **data)['id']
        run = self.read()
        self.assertEqual(run['status'], 'waiting', (run['states'], self.studio.errors))
        task, = decisions.pending(run)
        self.assertEqual(task['mode'], 'dynamic')
        key = task['node']
        view = self.window('read', id=self.key, display=True)
        self.assertEqual(view['trace'][key]['kind'], 'dynamic')
        self.assertEqual(view['dynamic'], run['dynamic'])
        self.assertFalse(run['dynamic'][key]['approved'])
        return dict(id=self.key, node=key, command='dynamic-approve', token=task['token'],
                    candidate=run['dynamic'][key]['candidate'], expected=len(run['events']))

    def execute(self, ticket):
        self.window('action', **ticket)
        return self.read()

    def verify(self, run):
        self.assertEqual(run['status'], 'completed', (run['states'], self.studio.errors))
        view = self.window('read', id=self.key, display=True)
        self.assertNotIn('forkCheckpoint', view)
        self.assertIn('build', view['trace'])
        self.assertTrue(any(k.startswith('build/') for k in view['trace']))
        data = packet.evidence(run)
        packet.verify(data, packet.sha(data))

    def test_local_plan_approval_and_archive(self):
        g = root(generate(generator='folders', out='array'))
        with self.assertRaisesRegex(ValueError, 'Studio'):
            portable.run(g, dict(seed='Mint'), ephemeral=True)
        decision = self.start(g, '# Mint\n## Accounts\n## Settings')
        with self.assertRaisesRegex(ValueError, 'Studio'):
            self.studio.request('action', decision)
        with self.assertRaises(ValueError):
            self.window('action', **dict(decision, expected=1))
        with self.assertRaises(ValueError):
            self.window('action', **dict(decision, candidate='0' * 64))
        run = self.execute(decision)
        self.verify(run)
        self.assertFalse(self.calls)
        self.assertGreater(len(run['states']['build']['output']), 1)
        report = self.window('read', id=self.key, display=True)
        recipe = report['trace']['build']['planner']
        self.assertEqual(recipe['sourcePin'], run['dynamic']['build']['pin'])
        self.assertEqual(recipe['pin'], graph.digest(recipe['graph']))
        self.assertNotIn('Mint', str(recipe))
        self.assertNotIn('planner', self.studio.request('read', dict(id=self.key, display=True))['trace']['build'])
        self.assertEqual(self.studio.engine.peek(self.key), run)
        with self.assertRaises(ValueError):
            self.window('action', **decision)
        for name in ('dynamic-proposed', 'dynamic-approve', 'completed'):
            copy = deepcopy(run)
            event = next(e for e in copy['events'] if e['node']=='build' and e['event']==name)
            event['candidate'] = '1'*64
            with self.assertRaises(ValueError):
                packet.evidence(copy)

    def test_agent_request_survives_verification_without_regeneration(self):
        decision = self.start(root(generate(guidance='Keep letters and spacing')))
        run = self.execute(decision)
        self.assertEqual(run['states']['build']['output'], 'Mint')
        self.verify(run)
        self.assertEqual(len(self.calls), 1)
        self.assertIn('Keep letters and spacing', self.calls[0])
        changed = deepcopy(run)
        next(e for e in changed['events'] if e['event']=='inference')['request'] = '0'*64
        with self.assertRaises(ValueError):
            packet.evidence(changed)

    def test_builder_guide_on_demand_and_old_receipt_compatibility(self):
        import builder
        g = simple()
        def body(request, version):
            prompt = builder._preview_input(g, request, attachments=version)[0]
            return json.loads(prompt[len(builder.RULES):])
        request = 'A Dynamic Cycle with a Python Script, Loop and Halt'
        self.assertNotIn('nodeGuide', body(request, 6))
        self.assertNotIn('nodeGuide', body('Use a shorter name', 7))
        self.assertEqual(set(body(request, 7)['nodeGuide']), {'dynamic','repeat','program','halt'})
        reply = dict(question='', graph=json.dumps(root(generate())), summary='Plan')
        records = []
        result = builder.propose(g, request, lambda *_: (reply, dict(synthetic=True)), records.append)
        self.assertEqual(result['graph'], root(generate()))
        self.assertTrue(builder.reopen(records[0])['sameInstructions'])

    def test_automatic_rename_in_generated_cycle_remains_replayable(self):
        self.child['nodes'][1]['id'] = self.child['edges'][0]['to'] = 'prototype'
        ticket = self.start(root(generate()))
        result = self.execute(ticket)
        self.verify(result)
        self.assertIn('build/prototype_step', result['states'])
        self.assertIn('prototype', result['dynamic']['build']['reply']['graph'])
        self.assertIn('prototype_step', result['dynamic']['build']['repairs'][0])

    def test_operator_edit_before_generation_keeps_corrected_version(self):
        from test_run_repair import payload
        import engine
        g = simple()
        g['nodes'].append(generate(generator='folders', out='array'))
        g['edges'].append({'from':'clean','to':'build','port':'clean','type':'text','when':'always'})
        runtime = self.studio.engine
        self.key = runtime.create(g, {'in': ' Mint '}, [])
        runtime.advance(self.key, step=True)
        runtime.action(self.key, 'resume', step=True)
        paused = runtime.advance(self.key, step=True)
        self.assertEqual(paused['status'], 'paused')
        p = self.window('repair-preview', id=self.key, node='clean', expected=len(paused['events']))
        self.window('repair-apply', **payload(p, mode='edit', extra=False, raw='"Garden"'))
        runtime.action(self.key, 'resume')
        runtime.advance(self.key)
        fresh = engine.Engine(self.studio.runs, self.fail)
        run = fresh.peek(self.key)
        self.assertEqual(run['dynamic']['build']['inputDigest'], graph.digest('Garden'))
        state = run['states']['build']
        fresh.action(self.key, 'dynamic-approve', 'build', state['token'],
                     candidate=state['candidate'], expected=len(run['events']))
        fresh.advance(self.key)
        done = runtime.peek(self.key)
        self.assertEqual(done['states']['build']['output'][0]['path'], 'garden/brief')
        self.verify(done)
        changed = deepcopy(done)
        next(e for e in changed['events'] if e['event']=='amend')['version'] = 'f'*64
        with self.assertRaises(ValueError):
            packet.evidence(changed)

    def test_skipped_conditional_halt_keeps_result_and_reservation_order(self):
        self.child = examples.cycle('Conditional stop', [
            examples.node('source','Condition','input',0,out='boolean'),
            examples.node('pass','Continue','script',1,out='boolean',op='identity',arg=''),
            examples.node('end','Stop','halt',1,out='none',mode='soft',reason='Stopped by a condition.')],
            [('source','pass'),('source','end')])
        self.child['edges'][1]['when'] = 'true'
        g = root(generate(allowHalt=True, out='boolean'),kind='boolean')
        self.verify(self.execute(self.start(g, False)))
        stopped = self.execute(self.start(g, True))
        self.assertEqual(stopped['status'],'halted')
        self.assertNotIn('output',stopped['states']['build'])

    def test_approval_while_limited_preserves_hold_and_other_work(self):
        g = root(generate('first'),generate('second'))
        self.key = self.window('start',graph=g,inputs={'seed':'Mint'},grants=['inference'],callLimit=1)['id']
        run = self.read()
        self.assertEqual(run['status'], 'limited')
        ticket, = decisions.pending(run)
        key = ticket['node']
        with patch.object(self.studio, 'schedule', side_effect=AssertionError('hold')):
            self.window('action', id=self.key,node=key,token=ticket['token'],command='dynamic-approve',
                        candidate=run['states'][key]['candidate'],expected=len(run['events']))
        after = self.read()
        self.assertEqual(after['callHold'],run['callHold'])
        self.assertEqual(after['status'],'limited')
        self.assertEqual(len(self.calls),1)

    def test_parallel_human_before_halt_blocks_forwarding(self):
        n = examples.node
        self.child = examples.cycle('Parallel stop', [
            n('source','Condition','input',0,out='boolean'),
            n('pass','Continue','script',1,out='boolean',op='identity',arg=''),
            n('ask','Approve stop','human',1,300,out='boolean',prompt='Ready to stop?'),
            n('end','Stop','halt',2,out='none',mode='soft',reason='Stop')],
            [('source','pass'),('source','ask'),('ask','end')])
        self.child['edges'][-1]['when'] = 'true'
        g = root(generate(allowHalt=True,out='boolean'),kind='boolean')
        g['nodes'].append(n('next','Downstream','script',2,out='boolean',op='identity',arg=''))
        g['edges'].append({'from':'build','to':'next','port':'build','when':'always','type':'boolean'})
        for value in (True,False):
            run = self.execute(self.start(g, value))
            self.assertEqual(run['states']['build/pass']['status'], 'completed')
            self.assertNotIn('output',run['states']['build'])
            self.assertEqual(run['states']['next']['attempts'],0)
            ticket, = decisions.pending(run)
            self.window('action', id=self.key,node=ticket['node'],token=ticket['token'],command='approve')
            done = self.read()
            if value:
                self.assertEqual(done['status'],'halted')
                self.assertEqual(done['states']['next']['attempts'],0)
            else:
                self.verify(done)
                self.assertIs(done['states']['next']['output'],False)

    def test_decline_returns_to_saved_plan(self):
        choice = self.start(root(generate()))
        result = self.execute(dict(choice, command='dynamic-reject'))
        self.assertEqual(result['states']['build']['status'], 'failed')
        self.assertFalse(result['dynamic']['build']['approved'])
        self.assertNotIn('build/clean', result['states'])
        self.assertFalse(decisions.pending(result))
        self.assertEqual(len(self.calls), 1)
        with self.assertRaises(ValueError):
            self.window('action', **choice)

    def test_script_keeps_its_own_consent(self):
        self.child = flow()
        with patch('local_script.invoke', side_effect=AssertionError('early script')):
            ticket = self.start(root(generate(allowScripts=True)), 'Mint')
            run = self.execute(ticket)
            task, = decisions.pending(run)
            self.assertEqual((task['node'], task['mode']), ('build/work', 'program'))
            preview = self.window('program-preview', id=self.key, node=task['node'],
                                  token=task['token'], expected=len(run['events']))
            self.assertEqual(preview['argv'], ['Mint'])
        self.window('program-run', confirmed=True, **{k:preview[k] for k in
                    ('id', 'node', 'token', 'ticket', 'expected', 'material')})
        done = self.read()
        self.verify(done)
        self.assertEqual(done['states']['build']['output'], 'Mint:Mint')

    def test_child_approval_is_separate(self):
        self.child = examples.cycle('Decision', [
            examples.node('source','Text','input',0),
            examples.node('ask','Confirm','human',1,prompt='Confirm text?')], [('source','ask')])
        run = self.execute(self.start(root(generate())))
        task, = decisions.pending(run)
        self.assertEqual(task['node'], 'build/ask')
        self.window('action', command='approve', id=self.key, node=task['node'], token=task['token'])
        self.verify(self.read())
