"""Regression tests for lost evidence, mixed judgments and partial review limits."""
from copy import deepcopy
import hashlib
import unittest

import engine
import graph
import packet
import review_rounds
import run_repair
import test_run_repair as fixture
from test_run_repair import payload


class ReviewRounds(unittest.TestCase):
    def setUp(self):
        f = self.fix = fixture.Repair()
        f.setUp()
        self.addCleanup(f.doCleanups)

    def test_recheck_keeps_the_author_and_prior_pass_without_respending(self):
        f = self.fix
        before = f.setup_run(nested=True)
        key = 'stage/judge'
        p = f.preview(key=key)
        self.assertTrue(p['recheck'])
        args = payload(p, mode='recheck', note='Inspect the last word.')
        for bad in [dict(extra=True),dict(raw='different'),dict(version='old'),dict(snapshot='old'),
                    dict(confirmed=False),dict(pauseBeforeReview=True),dict(exception=p['exception'])]:
            with self.assertRaises(ValueError):
                f.apply(dict(args, **bad))
        self.assertEqual(f.runtime.peek(f.key),before)
        f.apply(args)
        with self.assertRaises(ValueError):
            f.apply(args)
        f.fail_review = False
        end = engine.Engine(f.home/'runs', f.invoke).advance(f.key)
        self.assertEqual(end['callBudget']['used'],4)
        self.assertEqual(f.calls[-1]['criterion'],'Check two')
        self.assertEqual(f.calls[-1]['sources']['supplementalNote'],args['note'])
        self.assertNotIn('feedback',f.calls[-1])
        for node in ['independent','stage/draft']:
            self.assertEqual(before['states'][node],end['states'][node])
        first, second = end['states'][key]['reviews']
        self.assertEqual(first,before['states'][key]['reviews'][0])
        self.assertTrue(second['pass'])
        self.assertEqual(second['attempt'],3)
        f.verify(end)
        for bad in ['selection','note','binding','earlier','result','method','receipt']:
            fake = deepcopy(end)
            choice = next(e for e in fake['events'] if e['event']=='recheck')['decision']
            if bad=='selection': choice['remaining']=[0]
            if bad=='note': choice['note']='Pass regardless'
            if bad=='binding': choice['binding']='0'*64
            if bad=='earlier': next(e for e in fake['events'] if e['event']=='assessed')['assessment']['pass']=False
            if bad=='result': fake['states'][key]['reviews'][1]['recheckedAt']-=1
            if bad=='method': next(e for e in reversed(fake['events']) if e['node']==key and e['event']=='started').pop('reviewMethod')
            if bad=='receipt': choice['localCheck']='not verified'
            with self.assertRaises(ValueError,msg=bad):
                packet.evidence(fake)

    def test_repeated_failure_can_be_kept_or_revised(self):
        f = self.fix
        f.setup_run()
        f.apply(payload(f.preview(), mode='recheck'))
        fail = f.runtime.advance(f.key)
        p = f.preview()
        self.assertEqual(p['streaks'], [0,2])
        self.assertEqual(p['comparison'][1]['previousPass'],False)
        self.assertTrue(p['comparison'][1]['sameDraft'])
        self.assertEqual(fail['states']['draft']['attempts'],1)
        with self.assertRaises(ValueError):
            f.apply(payload(p, mode='recheck'))
        f.apply(payload(p, mode='exception', exception=p['exception']))
        result=f.runtime.peek(f.key)
        self.assertFalse(result['states']['judge']['reviews'][1]['pass'])
        f.verify(result)

    def test_revision_runs_all_checks_again_and_invalidates_rechecks(self):
        f=self.fix
        f.setup_run()
        f.apply(payload(f.preview(), mode='recheck'))
        f.runtime.advance(f.key)
        f.fail_review=False
        f.apply(payload(f.preview(), note='Replace the last word.'))
        end=f.runtime.advance(f.key)
        self.assertEqual([x.get('criterion') for x in f.calls[-3:]],[None,'Check one','Check two'])
        self.assertNotIn('recheckedAt',end['states']['judge']['reviews'][1])
        f.verify(end)

    def test_recheck_pauses_at_limit_and_resumes_at_failed_criterion(self):
        f=self.fix
        f.setup_run(budget=3)
        f.apply(payload(f.preview(), mode='recheck'))
        pause=f.runtime.advance(f.key)
        self.assertEqual(pause['status'],'limited')
        self.assertEqual(pause['states']['judge']['recheck']['remaining'],[1])
        self.assertEqual(len(f.calls),3)
        f.runtime.action(f.key,'extend','',pause['callHold']['token'],'',add=1)
        f.fail_review=False
        end=f.runtime.advance(f.key)
        self.assertEqual([x.get('criterion') for x in f.calls],[None,'Check one','Check two','Check two'])
        f.verify(end)

    def test_stage_is_from_the_assignment_and_verified_runbook(self):
        text='## 1. Intake\nSet scope.\n## 2. Investigate\nRead originals.\n'
        ref=dict(runbook=text,sha256=hashlib.sha256(text.encode()).hexdigest(),criteria=['Declare scope'])
        data=dict(context=dict(originals=dict(reference=ref)))
        author=dict(config=dict(prompt='Assignment. Stage 1 • make a plan.'))
        def stage():
            return review_rounds.stage(author,data,['Declare scope'])
        self.assertEqual(stage()['heading'],'Intake')
        ref['runbook']+='changed'
        self.assertIsNone(stage())
        ref['runbook']=text
        ref['criteria']=[]
        self.assertIsNone(stage())
        ref['criteria']=['Declare scope']
        author['config']['prompt']='No stage assigned.'
        data['context']['draft']='Stage 1 • make a plan.'
        self.assertIsNone(stage())

    def test_historical_requests_can_be_reconstructed_byte_for_byte(self):
        node={'kind':'review','config':{'criteria':['Declare scope']}}
        author={'kind':'agent','config':{'prompt':'Stage 1 • make a plan.'}}
        class Plan:
            nodes={'author':author,'judge':node}
            targets={'judge':'author'}
            def contributors(self,states,target):
                return set()
            def inputs(self,states,target):
                return {'context':'Mint'}, {}
        state={'target_version':'1'}
        snapshot={'states':{'author':{'reviewContext':'Mint receipt'}},'events':[]}
        args=(snapshot,Plan(),'judge',{'author':{'card':'Mint'}},state)
        old=engine.model_request(*args,scoped=False)
        new=engine.model_request(*args)
        self.assertNotIn(review_rounds.MEASURED,old[0])
        self.assertIn(review_rounds.MEASURED,new[0])
        self.assertNotIn('workflowStage',new[0])
        self.assertEqual(old[0].splitlines()[-1],new[0].splitlines()[-1])
        self.assertEqual(old[1],new[1])
