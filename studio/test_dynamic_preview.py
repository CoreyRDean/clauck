"""Review a generated child against its actual parent. All model calls are fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import builder
import engine
import graph
import packet
import rehearsal
from examples import cycle, node
from test_dynamic_runtime import approve, generate, root, simple


def missing(op='trim'):
    draft = simple(op)
    draft['edges'][0]['from'] = 'absent'
    return draft


def checked():
    return cycle('Check', [node('in', 'Title', 'input', 0),
        node('clean', 'Clean', 'script', 1, op='trim', arg=''),
        node('valid', 'Require a title', 'check', 2, op='nonempty', arg='')],
        [('in','clean'),('clean','valid')])


class PlanPreview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.calls = []
        self.host = app.Studio(Path(tmp.name), self.reply)
        self.addCleanup(self.host.stop)
        self.runtime = self.host.engine
        self.runtime.model_ready = lambda: True

    def reply(self, prompt, schema, cancel=None, **options):
        draft = dict(graph=graph.encode(self.draft).decode())
        editor = 'summary' in schema['properties']
        if editor:
            draft.update(summary='Check the title', question='')
        self.calls.append('editor' if editor else 'child')
        return draft, dict(simulated=True, tools=False, callDigest=graph.digest(prompt))

    def start(self, child, value=' Mint ', **options):
        self.draft = child
        parent = root(generate(**options))
        self.key = self.runtime.create(parent, {'seed':value}, graph.effects(parent), call_limit=1)
        self.run = self.runtime.advance(self.key)
        self.ticket = dict(id=self.key, node='build', expected=len(self.run['events']))
        return self.run['states']['build']

    def read(self):
        return self.host.request('read', dict(id=self.key,display=True), local_log=True)

    def preview(self, **changes):
        return self.host.request('dynamic-preview', dict(self.ticket, **changes), local_log=True)

    def save(self, **changes):
        return self.host.request('dynamic-repair', dict(self.ticket, **changes), local_log=True)

    def test_same_choice_as_builder_fresh_decision_and_no_extra_model_turn(self):
        for op, expected in [('trim','Mint'), ('upper',' MINT ')]:
            with self.subTest(op=op):
                self.calls.clear()
                self.draft = missing(op)
                original = deepcopy(self.draft)
                args = dict(graph=cycle('Clean', [self.draft['nodes'][0]], []),
                            intent='Check the title',mode='codex',keep=False)
                view = self.host.request('build-preview', args, local_log=True)
                with self.assertRaises(builder.InvalidProposal) as failure:
                    self.host.request('build',dict(args, ticket=view['ticket'], material=view['material'],
                                      confirmed=True, wireEditor='a'*32), local_log=True)
                issue = failure.exception.connection
                state = self.start(self.draft)
                self.assertEqual(state['status'], 'failed')
                self.assertIn('connection', state['error'])
                problem = self.read()['trace']['build']['planRepair']['connection']
                for field in ('missing','target','type','port','choices'):
                    self.assertEqual(problem[field], issue[field])
                before = self.runtime._path(self.key).read_bytes()
                with patch.object(engine.Engine,'advance',side_effect=AssertionError('dispatch')):
                    preview = self.preview(source='in')
                self.assertEqual(preview['trial']['status'],'completed')
                self.assertEqual(preview['trial']['output'],expected)
                self.assertEqual(preview['pin'],graph.digest(simple(op)))
                self.assertEqual(preview['attemptsLeft'],0)
                self.assertEqual(self.runtime._path(self.key).read_bytes(),before)
                self.assertEqual(self.draft, original)
                for options in [dict(source='clean'),dict(source='notThere'),dict(source='in',expected=0)]:
                    with self.assertRaises(ValueError):
                        self.preview(**options)
                for options in [dict(source='in'),dict(source='in',preview='0'*64),dict(source='absent',preview=preview['stamp'])]:
                    with self.assertRaises(ValueError):
                        self.save(**options)
                self.assertEqual(self.runtime.peek(self.key), self.run)
                self.save(source='in',preview=preview['stamp'])
                pending = engine.Engine(self.runtime.root, self.reply).peek(self.key)
                self.assertFalse(pending['dynamic']['build']['approved'])
                self.assertEqual(pending['dynamic']['build']['graph'],simple(op))
                self.assertEqual(pending['events'][:-1],self.run['events'])
                self.assertEqual(pending['states']['seed'],self.run['states']['seed'])
                record = pending['dynamic']['build']['replacement']
                self.assertEqual(record['expected'], self.ticket['expected'])
                failed = self.run['events'][record['failedAt'] - 1]
                self.assertEqual((failed['event'], failed['node'], failed['status']),
                                 ('error', 'build', 'failed'))
                self.assertEqual(self.run['events'][record['failedAt'] - 2]['response'], record['response'])
                self.assertEqual(pending['states']['build']['rejectedPlan']['graph'], original)
                self.assertNotIn('build/clean',pending['states'])
                with self.assertRaises(ValueError):
                    self.save(source='in',preview=preview['stamp'])
                approve(self.runtime,pending)
                done = self.runtime.advance(self.key)
                packet.evidence(done)
                self.assertEqual(done['states']['build']['output'],expected)
                self.assertEqual(self.calls,['editor','child'])

    def test_failed_check_matches_editor_and_never_approves_or_spends(self):
        state = self.start(checked(),value='   ')
        self.assertEqual(state['status'],'waiting')
        event = self.ticket['expected']
        report = self.preview(candidate=state['candidate'])
        trial = report['trial']
        self.assertEqual(trial['status'],rehearsal.preview(checked(), {'in':'   '})['status'])
        self.assertEqual(trial['status'],'failed')
        self.assertEqual(trial['issues'][0]['id'],'valid')
        self.assertEqual(trial['issues'][0]['sources'],['clean'])
        self.assertNotIn('output',trial)
        self.assertEqual(self.runtime.peek(self.key),self.run)
        for bad in [dict(candidate='0'*64), dict(candidate=state['candidate'],expected=event-1),
                    dict(source='in'),dict(reply={'graph':json.dumps(checked())})]:
            with self.assertRaises(ValueError):
                self.preview(**bad)
        approve(self.runtime,self.run)
        done = self.runtime.advance(self.key)
        self.assertEqual(done['states']['build/valid']['status'],'failed')
        self.assertEqual(self.calls,['child'])
        with self.assertRaises(ValueError):
            self.preview(candidate=state['candidate'],expected=len(done['events']))

    def test_manual_replacement_rechecks_output_and_does_not_keep_a_stale_preview(self):
        state = self.start(simple(),out='number')
        self.assertEqual(state['status'],'failed')
        with self.assertRaisesRegex(ValueError,'result'):
            self.preview(reply=dict(graph=json.dumps(simple())))
        change = simple()
        change['nodes'][1].update(out='number',config=dict(op='count',arg=''))
        draft = dict(graph=graph.encode(change).decode())
        report = self.preview(reply=draft)
        self.assertEqual(report['trial']['output'],6)
        self.assertEqual(report['outputType'],'number')
        changed = dict(graph=graph.encode(dict(change,name='Different')).decode())
        with self.assertRaises(ValueError):
            self.save(reply=changed,preview=report['stamp'])
        self.assertEqual(self.runtime.peek(self.key),self.run)
        self.save(reply=draft,preview=report['stamp'])
        self.assertFalse(self.runtime.peek(self.key)['dynamic']['build']['approved'])

    def test_required_resources_named_without_copying_an_unreadable_reply(self):
        child = cycle('Brief', [node('in','Source','input',0),
                      node('writer','Writing','agent',1,out='object',prompt='Private example',fields=['title'])],
                      [('in','writer')])
        for key in ('read_source','search_web','working_files'):
            child['nodes'][1]['config']['needs'] = {key:'required'}
            state = self.start(child,out='object',allowInference=True)
            self.assertIn(graph.NEEDS[key],state['error'])
            self.assertNotIn('Private example',str(self.run))
            self.assertNotIn('rejectedPlan',state)
            with self.assertRaisesRegex(ValueError,graph.NEEDS[key]):
                self.preview(reply=dict(graph=json.dumps(child)))
            self.assertEqual(self.runtime.peek(self.key),self.run)

    def test_failed_connection_preview_cannot_be_saved_as_a_repaired_plan(self):
        invalid = checked()
        invalid['edges'][0]['from'] = 'absent'
        self.start(invalid, value='  ')
        report = self.preview(source='in')
        self.assertEqual(report['trial']['status'], 'failed')
        self.assertEqual(report['trial']['issues'][0]['id'], 'valid')
        with self.assertRaisesRegex(ValueError, 'failed'):
            self.save(source='in', preview=report['stamp'])
        self.assertEqual(self.runtime.peek(self.key), self.run)
        self.assertEqual(self.calls, ['child'])

    @patch.object(rehearsal, 'STEP_BYTES', 4)
    def test_validate_complete_result_before_display_truncation(self):
        large = 'Mint leaves'
        state = self.start(simple(), value=large)
        import dynamic_cycle
        with patch.object(dynamic_cycle, 'validate_result', wraps=dynamic_cycle.validate_result) as validate:
            trial = self.preview(candidate=state['candidate'])['trial']
        self.assertEqual(trial['status'], 'completed')
        self.assertTrue(trial['outputOmitted'])
        self.assertNotIn('output', trial)
        validate.assert_called_once()
        self.assertEqual(validate.call_args.args[1], large)

    def test_ambiguous_or_conditioned_missing_wires_are_not_reconnected(self):
        conditioned = missing()
        conditioned['edges'][0]['when'] = 'only-true'
        multiple = checked()
        for n, edge in enumerate(multiple['edges']):
            edge['from'] = 'absent' + str(n)
        for child in (conditioned, multiple):
            state = self.start(child)
            self.assertEqual(state['status'], 'failed')
            self.assertNotIn('rejectedPlan', state)
            self.assertNotIn('connection', self.read()['trace']['build']['planRepair'])
            with self.assertRaises(ValueError):
                self.preview(source='in')
            self.assertEqual(self.runtime.peek(self.key), self.run)

    def test_preview_requires_an_idle_local_window_and_exact_draft(self):
        self.start(missing())
        request = dict(self.ticket, source='in')
        with self.assertRaises(ValueError):
            self.host.request('dynamic-preview', request)
        with self.assertRaises(ValueError):
            self.preview(source='in', reply={'graph':json.dumps(simple())})
        import dynamic_preview
        for field in ('needsBaseline', 'workerSettling', 'needsRecovery', 'queuedWork', 'halt'):
            with self.assertRaises(ValueError):
                dynamic_preview.inspect(dict(self.run, **{field:True}), request)
        changed = deepcopy(self.run)
        changed['states']['build']['rejectedPlan']['graph']['name'] = 'Changed'
        with self.assertRaises(ValueError):
            dynamic_preview.inspect(changed, request)
        self.assertEqual(self.runtime.peek(self.key), self.run)

class HaltPreview(unittest.TestCase):
    def test_halt_does_not_hide_a_failed_check_when_saving_a_reconnection(self):
        from types import SimpleNamespace
        import dynamic_cycle
        import dynamic_preview
        import dynamic_runtime

        parent = generate(allowHalt=True)
        broken = cycle('Check before stopping', [
            node('title','Title','input',0),
            node('stop','Stop','halt',2,out='none',reason='Branch ended.'),
            node('pause','Keep','script',1,op='identity',arg=''),
            node('verify','Require title','check',1,op='nonempty',arg='')],
            [('title','pause'),('pause','stop'),('title','verify')])
        broken['edges'][-1]['from'] = 'absent'
        repaired = dynamic_runtime._connect(broken, dynamic_runtime._choices(broken), 'title')
        wrapped = cycle('Nested checks', [
            node('title','Title','input',0),
            node('inner','Check title','cycle',1,pin=graph.digest(repaired))],
            [('title','inner')], [repaired])
        for candidate, key in [(repaired,'verify'),(wrapped,'inner/verify')]:
            for value, expected in [('', 'failed'),('Mint', 'halted')]:
                with self.subTest(key=key, value=value):
                    run = dict(id='test', digest='current', states={}, events=[])
                    initial = deepcopy(run)
                    plan = SimpleNamespace(nodes={'build':parent},
                                           inputs=lambda states,k: ({'seed':value},{}))
                    entry = dict(dynamic_cycle.admit(parent,'text',candidate,value=value),
                                 graph=candidate, versions={}, inputDigest=graph.digest(value),
                                 reply={'graph':graph.encode(candidate).decode()})
                    trial = dynamic_preview._trial(parent, entry, value)
                    self.assertEqual(trial['status'], expected)
                    token = dynamic_preview.stamp(run,'build',entry)
                    if expected == 'failed':
                        self.assertIn(key, [i['id'] for i in trial['issues'] if i['status']=='failed'])
                        with self.assertRaisesRegex(ValueError,'preview failed'):
                            dynamic_preview.confirm(run,plan,'build',entry,token)
                    else:
                        dynamic_preview.confirm(run,plan,'build',entry,token)
                    self.assertEqual(run, initial)
