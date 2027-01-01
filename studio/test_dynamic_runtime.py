"""Offline Dynamic Cycle execution, crash, scope and admission tests."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import call_limit
import dynamic_cycle
import engine
from examples import cycle, node
import graph


def generate(key='build', generator='agent', out='text', **options):
    config = dict(goal='Make a small plan', guidance='', generator=generator,
                  maxSteps=34, maxIterations=0, allowInference=False, allowScripts=False, allowHalt=False)
    config.update(options)
    return node(key, 'Plan', 'dynamic', 1, out=out, **config)


def root(*nodes, kind='text'):
    return cycle('Root', [node('seed', 'Seed', 'input', 0, out=kind), *nodes],
                 [('seed', n['id']) for n in nodes])


def simple(op='trim', name='Clean'):
    return cycle(name, [node('in', 'Input', 'input', 0),
                        node('clean', 'Text', 'script', 1, op=op, arg='')], [('in', 'clean')])


def proposal(g):
    return dict(graph=json.dumps(g, indent=2)), dict(simulated=True)


def approve(runtime, run, key='build', command='dynamic-approve', **options):
    state = run['states'][key]
    data = dict(node=key, token=state['token'], candidate=state['candidate'], expected=len(run['events']))
    return runtime.action(run['id'], command, **dict(data, **options))


class Runtime(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.calls = []
        self.child = simple()
        self.runtime = engine.Engine(self.home, self.invoke)

    def invoke(self, prompt, schema, cancel):
        self.calls.append(prompt)
        self.assertEqual(schema, dynamic_cycle.schema())
        return proposal(self.child)

    def start(self, g, value=' Mint ', limit=None):
        key = self.runtime.create(g, {'seed':value}, graph.effects(g), call_limit=limit)
        return self.runtime.advance(key)

    def test_immutable_parent_saved_reply_one_use_and_restart(self):
        g = root(generate())
        before = deepcopy(g)
        waiting = self.start(g, limit=1)
        self.assertEqual(waiting['status'], 'waiting')
        self.assertEqual(waiting['dynamic']['build']['reply'], proposal(self.child)[0])
        self.assertFalse(any('/' in k for k in waiting['states']))
        self.assertEqual(waiting['callBudget']['used'], 1)
        self.assertEqual(len(self.calls), 1)
        for bad in (dict(candidate='1'*64), dict(expected=1), dict(token='stale')):
            with self.assertRaises(ValueError):
                approve(self.runtime, waiting, **bad)
        with self.assertRaises(ValueError):
            self.runtime.action(waiting['id'], 'approve', 'build', waiting['states']['build']['token'])
        resumed = engine.Engine(self.home, self.fail)
        self.assertEqual(resumed.advance(waiting['id']), waiting)
        accepted = approve(resumed, waiting)
        with self.assertRaises(ValueError):
            approve(resumed, waiting)
        self.assertTrue(accepted['dynamic']['build']['approved'])
        self.assertIn('build/clean', accepted['states'])
        restarted = engine.Engine(self.home, self.fail)
        result = restarted.advance(waiting['id'])
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['graph'], before)
        self.assertEqual(result['digest'], graph.digest(before))
        self.assertEqual(result['states']['build']['output'], 'Mint')
        self.assertEqual(result['states']['build']['attempts'], 1)
        self.assertEqual(result['states']['build/clean']['version'], next(
            e['resultVersion'] for e in result['events'] if e['event'] == 'completed' and e['node'] == 'build'))
        self.assertEqual(restarted.peek(waiting['id']), result)
        self.assertEqual(restarted.advance(waiting['id']), result)

    def test_two_folder_plans_no_regeneration_and_downstream(self):
        g = cycle('Brief', [node('seed','PRD','input',0), generate(generator='folders',out='array'),
                           node('total','Count','script',2,out='number',op='count',arg='')],
                  [('seed','build'),('build','total')])
        pins = set()
        for project in ('Mint', 'Sage'):
            waiting = self.start(g, '# ' + project + '\n## Release')
            pins.add(waiting['dynamic']['build']['pin'])
            with patch.object(dynamic_cycle, 'generate_folders', side_effect=AssertionError('regenerated')):
                reopened = engine.Engine(self.home, self.fail)
                approve(reopened, waiting)
                result = reopened.advance(waiting['id'])
                self.assertEqual(result['status'], 'completed')
                self.assertEqual(result['states']['total']['output'], 4)
                self.assertEqual(result['states']['build']['output'][0]['path'], project.lower()+'/brief')
        self.assertEqual(len(pins), 2)
        self.assertEqual(self.calls, [])

    def test_repeated_expansions_use_exact_incoming_versions(self):
        body = root(generate(maxSteps=2))
        g = cycle('Twice', [node('seed','Input','input',0),node('passes','Twice','repeat',1,
                  pin=graph.digest(body),limit=2)], [('seed','passes')], [body])
        first = self.start(g, limit=2)
        a,b = 'passes:1/build', 'passes:2/build'
        approve(self.runtime, first, a)
        second = self.runtime.advance(first['id'])
        self.assertEqual(second['status'], 'waiting')
        self.assertNotEqual(first['dynamic'][a]['candidate'], second['dynamic'][b]['candidate'])
        self.assertEqual(second['dynamic'][b]['inputDigest'], graph.digest('Mint'))
        approve(self.runtime, second, b)
        result = self.runtime.advance(first['id'])
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['states']['passes']['output'], 'Mint')
        import packet
        packet.evidence(result)
        self.assertEqual(result['callBudget']['used'], 2)
        self.assertEqual(len(self.calls), 2)

    def test_reject_preserves_other_hold_and_no_retry(self):
        g = root(generate('first'),generate('second'))
        run = self.start(g,limit=1)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(run['status'],'limited')
        first, = run['dynamic']
        rejected = approve(self.runtime,run,first,'dynamic-reject')
        self.assertEqual(rejected['callHold'],run['callHold'])
        self.assertEqual(self.runtime.peek(run['id'])['states'][first]['status'],'failed')
        with self.assertRaises(ValueError):
            self.runtime.action(run['id'],'retry',node=first,expected=len(rejected['events']))
        self.runtime.action(run['id'],'extend',token=run['callHold']['token'],add=1)
        result=self.runtime.advance(run['id'])
        self.assertEqual(result['callBudget']['used'],2)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(len(result['dynamic']),2)

    def test_child_model_charged_to_parent_and_human_waits(self):
        self.child=cycle('Write',[node('input','Value','input',0),
                       node('draft','Agent','agent',1,out='object',prompt='Summarize',fields=['text']),
                       node('review','Approve','human',2,out='object',prompt='Approve?')],
                         [('input','draft'),('draft','review')])
        waiting=self.start(root(generate(out='object',allowInference=True)),limit=1)
        approve(self.runtime,waiting)
        limited=self.runtime.advance(waiting['id'])
        self.assertEqual(limited['callHold']['node'],'build/draft')
        self.assertEqual(len(self.calls),1)
        self.runtime.action(waiting['id'],'extend',token=limited['callHold']['token'],add=1)
        self.runtime.invoke=lambda *args,**kwargs: ({'text':'Note'}, dict(simulated=True))
        gate=self.runtime.advance(waiting['id'])
        self.assertEqual(gate['status'],'waiting')
        self.assertEqual(gate['callBudget']['used'],2)
        self.runtime.action(waiting['id'],'approve','build/review',gate['states']['build/review']['token'])
        done=self.runtime.advance(waiting['id'])
        self.assertEqual(done['states']['build']['output'],{'text':'Note'})
        import packet
        packet.evidence(done)

    def test_uncertain_and_crash_before_response_never_repeat(self):
        def disconnected(*args, **kwargs):
            raise RuntimeError('No response')
        self.runtime.invoke=disconnected
        uncertain=self.start(root(generate()),limit=1)
        self.assertEqual(uncertain['status'],'uncertain')
        state=uncertain['states']['build']
        with self.assertRaises(ValueError):
            self.runtime.action(uncertain['id'],'retry','build',state['token'],'Check')
        with patch.object(self.runtime,'_execute',side_effect=SystemExit):
            key=self.runtime.create(root(generate()),{'seed':'x'},['inference'],call_limit=2)
            with self.assertRaises(SystemExit):
                self.runtime.advance(key)
        self.runtime.invoke=self.fail
        recovered=self.runtime.advance(key)
        self.assertEqual(recovered['states']['build']['status'],'uncertain')
        self.assertEqual(self.runtime.peek(key)['callBudget']['used'],1)

    def test_script_needs_own_approval_and_halt_scope(self):
        self.child=cycle('Code',[node('start','Value','input',0),
                    node('code','Run','program',1,source='exit 1',language='bash',stdin='start',argv=[],
                         timeout=2,maxBytes=100)], [('start','code')])
        denied=self.start(root(generate()))
        self.assertEqual(denied['status'],'failed')
        self.assertEqual(denied['states']['build']['rejectedPlan']['graph'],self.child)
        accepted=self.start(root(generate(allowScripts=True)))
        approve(self.runtime,accepted)
        paused=self.runtime.advance(accepted['id'])
        self.assertEqual(paused['states']['build/code']['status'],'waiting')
        self.assertEqual(paused['states']['build/code']['attempts'],0)
        self.child=cycle('Stop',[node('start','Value','input',0),
                       node('pass','Keep','script',1,op='identity',arg=''),
                       node('end','Stop','halt',1,out='none',reason='Stop this run.')],
                      [('start','pass'),('start','end')])
        self.assertEqual(self.start(root(generate()))['status'],'failed')
        g=root(generate(allowHalt=True))
        with self.assertRaises(ValueError):
            self.runtime.create(g,{'seed':'x'},['inference'])
        proposal_run=self.start(g)
        approve(self.runtime,proposal_run)
        halted=self.runtime.advance(proposal_run['id'])
        self.assertEqual(self.runtime.peek(halted['id'])['status'],'halted')
        self.assertEqual(halted['halt']['node'],'build/end')
        self.assertNotIn('output',halted['states']['build'])

    def test_tampered_or_missing_record_fails_closed(self):
        waiting=self.start(root(generate()))
        approved=approve(self.runtime,waiting)
        for mutate in (lambda r: r.pop('dynamic'),
                       lambda r: r['dynamic'].clear(),
                       lambda r: r['dynamic']['build'].update(pin='f'*64),
                       lambda r: r['dynamic']['build']['graph'].update(name='other'),
                       lambda r: r['dynamic']['build'].update(approved=False),
                       lambda r: r['dynamic']['build'].update(inputDigest='0'*64),
                       lambda r: r['states']['seed'].update(output='other'),
                       lambda r: r['states'].pop('build/clean'),
                       lambda r: r['events'].pop(),
                       lambda r: r['events'][-1].update(candidate='not the plan')):
            changed=deepcopy(approved)
            mutate(changed)
            with self.assertRaises(ValueError):
                engine._Plan.for_run(changed)

    def test_reservations_are_composed_before_dispatch(self):
        for args in [(generate('one',maxSteps=127),generate('two',maxSteps=127)),
                     (generate('one',maxIterations=128),generate('two',maxIterations=129))]:
            with self.assertRaisesRegex(ValueError,'256'):
                root(*args)
        g=root(generate(maxSteps=254,maxIterations=256))
        self.assertEqual(graph.validate(g),g)
        with self.assertRaises(ValueError):
            self.runtime.create_once(g,{'seed':'x'},['inference'],'1'*32,reference='3'*64)
        self.assertNotEqual(call_limit.request(g,{'seed':'x'},['inference'],False),
                            graph.digest([g,{'seed':'x'},['inference'],False]))
        self.assertFalse(self.calls)

    def test_over_limit_and_invalid_results_never_dispatch(self):
        for child, options in [(simple(),{'maxSteps':1}), (simple(),{'out':'array'}), (root(generate()),{})]:
            self.child=child
            run=self.start(root(generate(**options)),limit=1)
            self.assertEqual(run['status'],'failed')
            self.assertFalse(run['dynamic'])
            self.assertEqual(run['callBudget']['used'],1)
            self.assertFalse(any('/' in k for k in run['states']))

    def test_concurrent_generators_and_halt_during_dispatch(self):
        g = root(generate('a'), generate('b'), generate('c'))
        barrier = threading.Barrier(2)
        def concurrent(prompt, schema, cancel):
            self.calls.append(prompt)
            barrier.wait(timeout=5)
            return proposal(simple())
        self.runtime.invoke = concurrent
        run = self.start(g, limit=2)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(run['callBudget']['used'], 2)
        self.assertEqual(set(run['dynamic']), {'a', 'b'})
        self.assertEqual(run['callHold']['node'], 'c')

        signal, halted = threading.Event(), threading.Event()
        class Controlled(engine.Engine):
            def _execute(self, path, plan, key, snapshot, values):
                if key == 'flag':
                    if not signal.wait(5):
                        raise AssertionError('Generator did not enter')
                    super()._execute(path, plan, key, snapshot, values)
                    halted.set()
                else:
                    super()._execute(path, plan, key, snapshot, values)

        def late(prompt, schema, cancel):
            signal.set()
            self.assertTrue(halted.wait(5))
            self.assertTrue(cancel())
            return proposal(simple())
        self.runtime = Controlled(self.home, late)
        g = cycle('Race', [node('seed', 'Input', 'input', 0), generate(),
                           node('flag', 'Text', 'script', 1, op='identity', arg=''),
                           node('stop', 'Stop', 'halt', 2, out='none', mode='hard', reason='Stop.')],
                  [('seed', 'build'), ('seed', 'flag'), ('flag', 'stop')])
        stopped = self.start(g, limit=1)
        self.assertEqual(stopped['status'], 'halted')
        self.assertFalse(stopped['dynamic'])
        self.assertEqual(stopped['halt']['pending'], [])
        self.assertEqual(stopped['halt']['acknowledged'], ['build'])
        self.assertEqual(stopped['states']['build']['lateResult'], proposal(simple())[0])
        self.assertEqual(self.runtime.peek(stopped['id']), stopped)
        self.assertEqual(self.runtime.advance(stopped['id']), stopped)

    def test_pause_and_simultaneous_approval_do_not_dispatch(self):
        wait = self.start(root(generate()))
        paused = self.runtime.action(wait['id'], 'pause')
        def decide():
            try:
                return approve(self.runtime, paused)['status']
            except ValueError:
                return 'stale'
        with ThreadPoolExecutor(2) as pool:
            results = [pool.submit(decide) for _ in range(2)]
            self.assertCountEqual([f.result(timeout=5) for f in results], ['paused', 'stale'])
        still = self.runtime.advance(wait['id'])
        self.assertEqual(still['status'], 'paused')
        self.assertEqual(still['states']['build/in']['attempts'], 0)
        self.runtime.action(wait['id'], 'resume')
        done = self.runtime.advance(wait['id'])
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(len(self.calls), 1)

    def test_single_step_before_child_and_unknown_outcome(self):
        g = root(generate())
        key = self.runtime.create(g, {'seed':' Mint '}, ['inference'], call_limit=1)
        self.assertEqual(self.runtime.advance(key, step=True)['status'], 'paused')
        self.runtime.action(key, 'resume', step=True)
        wait = self.runtime.advance(key)
        self.assertEqual(wait['status'], 'paused')
        approve(self.runtime, wait)
        self.runtime.action(key, 'resume', step=True)
        child = self.runtime.advance(key)
        self.assertEqual(child['states']['build/in']['status'], 'completed')
        self.assertEqual(child['states']['build/clean']['status'], 'ready')
        self.runtime.action(key, 'resume')
        self.assertEqual(self.runtime.advance(key)['status'], 'completed')

    def test_branch_skip_and_nested_depth(self):
        g = cycle('Switch', [node('seed', 'Flag', 'input', 0, out='boolean'),generate()],
                  [('seed','build','value','true')])
        skipped = self.start(g, False, limit=1)
        self.assertEqual(skipped['status'], 'completed')
        self.assertEqual(skipped['callBudget']['used'], 0)
        self.assertFalse(skipped['dynamic'])
        child = simple()
        for i in range(7):
            child = cycle('Level' + str(i), [node('source','Value','input',0),
                      node('sub','Sub','cycle',1,pin=graph.digest(child))],
                      [('source','sub')], [child])
        self.child = child
        too_deep = self.start(root(generate()), limit=1)
        self.assertFalse(too_deep['dynamic'])
        self.assertEqual(too_deep['status'],'failed')
        self.assertIn('deep', too_deep['states']['build']['error'])

    def test_reject_change_of_approved_upstream(self):
        g = cycle('Changes', [node('seed','Input','input',0),
                     node('author','Agent','agent',1,out='object',fields=['title'],prompt='Title'),
                     node('approve','Review','human',2,out='object',prompt='Good?',target='author'),
                     generate(generator='folders',out='array')],
                  [('seed','author'),('author','approve'),('author','build')])
        self.runtime.invoke = lambda *a, **kw: ({'title':'Mint'}, dict(simulated=True))
        run = self.start(g, limit=1)
        with self.assertRaisesRegex(ValueError,'new run'):
            self.runtime.action(run['id'],'revise','approve',run['states']['approve']['token'],'Change')
        self.assertEqual(self.runtime.peek(run['id']),run)

    def test_no_late_child_completion_or_forged_approval_in_replay(self):
        run = self.start(root(generate()), limit=1)
        approve(self.runtime, run)
        completed = self.runtime.advance(run['id'])
        for pair in (('dynamic-approve', 'started'), ('completed', 'completed')):
            changed = deepcopy(completed)
            events = changed['events']
            first = next(i for i, e in enumerate(events) if e['event'] == pair[0] and
                         e['node'] == ('build' if pair[0] == 'dynamic-approve' else 'build/clean'))
            last = next(i for i, e in enumerate(events) if i > first and e['event'] == pair[1])
            events[first], events[last] = events[last], events[first]
            for i, e in enumerate(events, 1):
                e['seq'] = i
                if e['event'] == 'dynamic-approve':
                    e['expected'] = i - 1
            with self.assertRaises(ValueError):
                engine._Plan.for_run(changed)

    def test_allowance_admission_hold_prevents_generation(self):
        self.runtime.model_ready = lambda: False
        run = self.start(root(generate()), limit=1)
        self.assertEqual(run['status'], 'paused')
        self.assertEqual(run['callBudget']['used'], 0)
        self.assertFalse(self.calls)
        self.assertFalse(run['dynamic'])
