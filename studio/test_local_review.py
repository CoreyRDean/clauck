"""A local correction never spends attempts. Only a fresh, explicit extension can continue."""
from copy import deepcopy
import json
from unittest.mock import patch
import unittest

import app
import audit
import engine
import examples
import graph
from test_run_repair import Repair as _Base, payload


class LocalReview(unittest.TestCase):
    setUp = _Base.setUp
    preview = _Base.preview
    apply = _Base.apply

    def invoke(self, prompt, schema, cancel, **extra):
        request = json.loads(prompt.splitlines()[-1])
        self.calls.append(request)
        if 'pass' in schema['properties']:
            number = request['criterion']
            reason = self.issues.get(number)
            result = {'pass': not reason, 'evidence': 'Mint', 'feedback': reason or 'Covered.'}
        else:
            result = {'card': 'Mint 1'}
        return result, {'synthetic': True, 'callDigest': graph.digest(len(self.calls))}

    def start(self, budget=3, paired=False):
        n = examples.node
        nodes = [
            n('source','Approved input','input',0),
            n('draft','Write','agent',1,out='object',fields=['card'],prompt='Draft'),
            n('judge','Check','review',2,out='object',target='draft',criteria=['Control','Policy']),
            n('gate','Final decision','human',3,out='object',prompt='Approve the exact result?',target='draft')]
        wires = [('source','draft'), ('draft','judge'), ('judge','gate')]
        if paired:
            nodes.append(n('extra','Inspect','review',2,350,out='object',target='draft',criteria=['Delivery']))
            wires.append(('draft','extra'))
        for i in range(13):
            key = 'keep'+str(i)
            nodes.append(n(key,'Keep '+str(i),'script',1,600+150*i,op='upper',arg=''))
            wires.append(('source',key))
        g = examples.cycle('Preserve the accepted work',nodes,wires)
        self.issues = {'Control':'Wrong button','Policy':'Policy missing','Delivery':'Incomplete inventory'}
        self.key,_ = self.runtime.create_once(g,{'source':'Mint'},['inference'],'b'*32,call_limit=budget)
        run = self.runtime.advance(self.key)
        self.assertEqual(run['status'],'failed')
        self.assertEqual(run['states']['judge']['status'],'failed')
        return run

    def correction(self, view, version=2, **kwargs):
        return payload(view,mode='edit',raw=json.dumps({'card':'Mint '+str(version)}),**kwargs)

    def display(self, host=None, *, local=True, display=True):
        return (host or self.host).request('read', dict(id=self.key, display=display), local_log=local)

    def test_saved_parallel_review_count_survives_lost_response_and_reload(self):
        self.start(budget=4, paired=True)
        self.apply(self.correction(self.preview(), reviewLimit=True))  # Response discarded.
        saved = self.runtime.peek(self.key)
        self.assertNotIn('savedReviewChecks', saved)
        self.assertEqual(saved['callHold']['node'], 'judge')
        self.assertEqual(self.display().get('savedReviewChecks'), 3)
        reopened = app.Studio(self.home, self.invoke)
        self.addCleanup(reopened.stop)
        self.assertEqual(self.display(reopened).get('savedReviewChecks'), 3)
        self.assertNotIn('savedReviewChecks', self.display(local=False))
        self.assertNotIn('savedReviewChecks', self.display(display=False))
        self.assertEqual(reopened.engine.peek(self.key), saved)
        self.schedule.assert_not_called()
        self.assertEqual(len(self.calls), 4)
        self.runtime.action(self.key, 'extend', token=saved['callHold']['token'],
                            expected=len(saved['events']), add=1)
        self.assertNotIn('savedReviewChecks', self.display())
        later = self.runtime.advance(self.key)
        self.assertEqual(later['status'], 'limited')
        self.assertEqual(len(self.calls), 5)
        self.assertNotIn('savedReviewChecks', self.display())

    def test_saved_count_rejects_unbound_display_data_and_competing_work(self):
        self.start(budget=4, paired=True)
        self.apply(self.correction(self.preview(), reviewLimit=True))
        saved = self.runtime.peek(self.key)
        with patch.dict(self.host.active, {self.key: object()}):
            self.assertNotIn('savedReviewChecks', self.display())
        with patch.object(self.host.turns, 'for_run', return_value=dict(state='queued')):
            self.assertNotIn('savedReviewChecks', self.display())
        # Extra journal fields are never authoritative, even with a valid hold.
        forged = dict(saved, savedReviewChecks=99)
        with patch.object(self.runtime, 'peek', side_effect=lambda *a, **kw: deepcopy(forged)):
            self.assertEqual(self.display()['savedReviewChecks'], 3)
            self.assertNotIn('savedReviewChecks', self.display(local=False))
        boundary = next(i for i,e in enumerate(saved['events']) if e['event'] == 'invalidated') - 1
        for case, change in [
            ('broken sequence', lambda r: r['events'][boundary].update(seq=len(r['events'])+1)),
            ('previous version', lambda r: r['events'][-2].update(previousVersion='a'*64)),
            ('current version', lambda r: r['events'][-2].update(version='b'*64)),
            ('operator', lambda r: r['events'][-2].update(actor='other')),
            ('invalidated scope', lambda r: r['events'][-3].update(target='extra')),
            ('correction', lambda r: r['events'][-2].update(correction='c'*64)),
            ('draft', lambda r: r['states']['draft']['output'].update(card='Changed')),
            ('hold binding', lambda r: r['callHold'].update(token='d'*32)),
            ('hold target', lambda r: r['callHold'].update(node='extra')),
            ('hold limit', lambda r: r['events'][-1].update(maximum=7)),
            ('partial review', lambda r: r['states']['extra'].update(recheck={})),
            ('competing step', lambda r: r['states'].update(keep3=engine._ready())),
            ('needs recovery', lambda r: r.update(needsRecovery='e'*64)),
        ]:
            with self.subTest(case=case):
                observed = deepcopy(forged)
                change(observed)
                with patch.object(self.runtime, 'peek', return_value=observed):
                    self.assertNotIn('savedReviewChecks', self.display())
        self.assertEqual(self.runtime.peek(self.key), saved)
        self.schedule.assert_not_called()
        self.assertEqual(len(self.calls), 4)

    def test_zero_budget_save_for_review_reload_and_choose_exactly_two(self):
        old = self.start()
        info = self.preview()
        self.assertEqual(info['kept'],14)
        costs = info['localReview']
        self.assertEqual((costs['checks'],costs['short'],costs['canAsk']),(2,2,True))
        self.assertEqual(old,self.runtime.peek(self.key))
        data = self.correction(info,reviewLimit=True)
        saved = self.apply(data)
        self.schedule.assert_not_called()
        held = self.runtime.peek(self.key)
        self.assertEqual(held['status'],'limited')
        self.assertEqual(self.display().get('savedReviewChecks'), 2)
        self.assertEqual(held['callBudget'],old['callBudget'])
        self.assertEqual(saved['reviewLimit'],dict(node='judge',expected=len(held['events']),checks=2))
        self.assertEqual(len(self.calls),3)
        self.assertEqual(held['states']['draft']['editedByOperator'],info['version'])
        self.assertFalse(held['states']['judge'].get('reviews'))
        for key, item in held['states'].items():
            if key.startswith('keep') or key=='source':
                self.assertEqual(item,old['states'][key])
        # Lost reply and stale approvals cannot change or double-fund the saved correction.
        with self.assertRaises(ValueError):
            self.apply(data)
        grant=dict(token=held['callHold']['token'],add=2,expected=len(held['events']))
        with self.assertRaises(ValueError):
            self.runtime.action(self.key,'extend',**dict(grant,expected=info['expected']))
        self.assertEqual(self.runtime.peek(self.key),held)
        self.issues.clear()
        self.runtime.action(self.key,'extend',**grant)
        with self.assertRaises(ValueError):
            self.runtime.action(self.key,'extend',**grant)
        final = self.runtime.advance(self.key)
        self.assertEqual(len(self.calls),5)
        self.assertEqual(final['callBudget'],dict(initial=3,maximum=5,used=5))
        self.assertEqual(final['states']['gate']['status'],'waiting')
        self.assertEqual(final['states']['draft']['attempts'],1)
        self.assertEqual(final['grants'],old['grants'])
        self.runtime.action(self.key,'approve','gate',final['states']['gate']['token'])
        completed=self.runtime.advance(self.key)
        self.assertEqual(completed['status'],'completed')
        audit.trace(completed,engine._Plan.for_run(completed))

    def test_save_paused_never_adds_attempts_and_rejects_stale_or_identical_edits(self):
        old=self.start()
        info=self.preview()
        for data in (self.correction(info,1,reviewLimit=True),self.correction(info,reviewLimit=1),
                     self.correction(info,reviewLimit=True,pauseBeforeReview=True),
                     payload(info,reviewLimit=True),self.correction(info,version=3,reviewLimit='yes')):
            with self.assertRaises(ValueError):
                self.apply(data)
        self.assertEqual(old,self.runtime.peek(self.key))
        self.assertTrue(self.apply(self.correction(info,pauseBeforeReview=True))['paused'])
        with self.assertRaises(ValueError):
            self.apply(self.correction(info,3,reviewLimit=True))
        self.schedule.assert_not_called()
        paused=self.runtime.peek(self.key)
        self.assertEqual(paused['status'],'paused')
        self.assertNotIn('callHold',paused)
        self.assertEqual(paused['callBudget'],old['callBudget'])
        engine._binding(paused)
        reopened=engine.Engine(self.runtime.root,self.invoke)
        self.assertEqual(reopened.peek(self.key),paused)

    def test_limit_review_does_not_overtake_or_join_queued_work(self):
        from run_queue import Entry
        old = self.start()
        data = self.correction(self.preview(),reviewLimit=True)
        with self.assertRaisesRegex(ValueError,'current window'):
            self.apply(dict(data,whenBusy='queue'))
        turns = self.host.turns
        pending = Entry(self.key,'Earlier edit',None)
        with self.host.mutex:
            turns.jobs[self.key] = pending
            try:
                with self.assertRaisesRegex(ValueError,'queued work'):
                    self.apply(data)
                self.assertIs(turns.jobs[self.key],pending)
            finally:
                del turns.jobs[self.key]
        self.assertEqual(self.runtime.peek(self.key),old)
        self.schedule.assert_not_called()

    def test_partial_budget_never_invents_an_extension(self):
        old=self.start(budget=4)
        info=self.preview()
        cost=info['localReview']
        self.assertEqual((cost['checks'],cost['short'],cost['canAsk']),(2,1,False))
        with self.assertRaises(ValueError):
            self.apply(self.correction(info,reviewLimit=True))
        self.assertEqual(old,self.runtime.peek(self.key))
        self.apply(self.correction(info))
        run=self.runtime.advance(self.key)
        self.assertEqual(run['status'],'limited')
        self.assertEqual(run['callBudget']['used'],4)
        self.assertEqual(len(run['states']['judge']['reviews']),1)

    def test_three_issues_in_parallel_new_reason_and_resolved_checks(self):
        self.start(budget=4,paired=True)
        info=self.preview()
        group=info['localReview']
        self.assertEqual((group['checks'],group['short']),(3,3))
        self.assertEqual({r['id'] for r in group['reviews']},{'judge','extra'})
        self.apply(self.correction(info,reviewLimit=True))
        hold=self.runtime.peek(self.key)
        self.issues={'Policy':'Wrong policy version','Delivery':'Incomplete inventory'}
        self.runtime.action(self.key,'extend',token=hold['callHold']['token'],add=3,expected=len(hold['events']))
        run=self.runtime.advance(self.key)
        self.assertEqual(run['status'],'failed')
        updated=self.preview()
        groups={row['id']:row for row in updated['localReview']['reviews']}
        self.assertEqual(groups['judge']['changes'],['passed','changed'])
        self.assertEqual(groups['extra']['changes'],['recurring'])
        self.assertEqual(updated['kept'],14)
        self.assertEqual(len(self.calls),7)
        self.assertEqual(run['states']['draft']['attempts'],1)
        self.assertEqual(run['states']['gate']['status'],'ready')
        engine._binding(run)
        self.assertEqual(run,self.runtime.peek(self.key))

    def test_passage_only_requires_one_literal_in_the_exact_saved_version(self):
        old = self.start()
        info = self.preview()
        patch = dict(field='card', before='Mint', after='Local mint')
        data = payload(info,mode='edit',passage=patch,pauseBeforeReview=True)
        for invalid in (None,{},dict(patch,field='other'),dict(patch,after=2),dict(patch,before=''),
                        dict(patch,before='Missing'),dict(patch,before='mint'),dict(patch,after='Mint'),
                        dict(patch,extra=1),dict(patch,after='Test\r\n'),dict(patch,after='x'*graph.LIMIT)):
            with self.subTest(kind=type(invalid)),self.assertRaises(ValueError):
                self.apply(dict(data,passage=invalid))
        for invalid in (dict(data,mode='revise'),dict(data,version='e'*64),
                        dict(data,raw='{"card":"other"}'),dict(data,node='gate')):
            with self.assertRaises(ValueError):
                self.apply(invalid)
        for raw in ('{"card":"Draft","card":"Duplicate"}','{"card":"x"','{"card":true}', '{"card":"x","extra":"y"}'):
            with self.assertRaises(ValueError):
                self.apply(payload(info,mode='edit',raw=raw,pauseBeforeReview=True))
        self.assertEqual(self.runtime.peek(self.key),old)
        self.assertTrue(self.apply(data)['paused'])
        with self.assertRaises(ValueError):
            self.apply(data)
        corrected = self.runtime.peek(self.key)
        self.assertEqual(corrected['states']['draft']['output'],{'card':'Local mint 1'})
        self.assertEqual(corrected['callBudget'],old['callBudget'])
        engine._binding(corrected)
        self.schedule.assert_not_called()

    def test_literal_text_deletion_overlaps_and_unrelated_fields(self):
        from run_repair import _passage
        patch = dict(field='',before='aa',after='')
        self.assertEqual(_passage('z aa\n🙂',patch),'z \n🙂')
        with self.assertRaises(ValueError):
            _passage('aaa',patch)
        original = {'body':'old','other':{'body':'old'},'value':9.0}
        result = _passage(original,dict(field='body',before='old',after='new'))
        self.assertEqual(result,dict(original,body='new'))
        self.assertEqual(original['body'],'old')
        for wrong in ('other','other.body','value'):
            with self.assertRaises(ValueError):
                _passage(original,dict(field=wrong,before='old',after='new'))

del _Base
