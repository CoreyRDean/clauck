"""A fresh review passed, but its downstream audit lacks the correction record."""
from copy import deepcopy
import json

import engine
import graph
import review_recheck
from unittest.mock import Mock
import packet
import test_review_links
from test_run_repair import payload


class CorrectionRecord(test_review_links.ReviewCase):
    def setUp(self):
        super().setUp()
        self.dispute = False
        self.fail_once = False

    def invoke(self, prompt, schema, cancel=None, **opts):
        output, meta = super().invoke(prompt, schema, cancel, **opts)
        if 'result' in output and self.fail_once:
            self.fail_once = False
            raise TimeoutError('Synthetic interruption')
        if 'result' in output and self.fixed:
            evidence = self.calls[-1].get('studioCorrection', {})
            supplied = evidence.get('suppliedToAuthor', {})
            if self.dispute or not supplied.get('excerpts'):
                output.update(result='RETURN',reason='The label assumes the previous feedback was supplied.')
        return output, meta

    def blocked(self):
        self.start()
        self.forward()
        self.send(payload(self.view('gate')))
        self.runtime.advance(self.key)
        old = self.forward()
        v = self.view('gate')
        self.fixed = True
        note = ('Private operator aside.\nPrevious check received "RETURN". Rule was Equals text "OK".'
                '\nreason — Check the missing units\nCheck 2 — Add a unit')
        self.send(payload(v, note=note, draftReader=v['draftReader']['choice']))
        r = self.runtime.advance(self.key)
        self.assertEqual(r['status'],'failed')
        self.assertTrue(r['states']['gate']['denied'])
        self.assertTrue(all(c['pass'] for c in r['states']['inspect']['reviews']))
        self.assertEqual(r['events'][:len(old['events'])], old['events'])
        self.assertTrue(self.calls[-1]['studioReview'][0]['draftOnly'])
        self.assertNotIn('studioCorrection', self.calls[-1])
        return r, self.view('gate')

    def reconcile(self, view):
        return payload(view, mode='reconcile', extra=False, correction=view['correction']['ticket'])

    def test_one_comparison_instead_of_revising_a_passing_draft(self):
        before, v = self.blocked()
        self.assertIn('correction',v)
        record = v['correction']['record']
        self.assertEqual(record['previousReview']['failedCriteriaForwarded'],[1,2])
        self.assertEqual(record['currentDraftVersion'],v['version'])
        self.assertEqual(record['suppliedToAuthor']['repair']['localCheck'],'')
        self.assertNotIn('Private operator aside',json.dumps(record))
        self.assertNotIn('Never disclose',json.dumps(record))
        self.assertNotIn('A'*100,json.dumps(record))
        self.assertEqual(len(record['suppliedToAuthor']['excerpts']),2)
        self.assertEqual(record['suppliedToAuthor']['comparisonInNote'],
                         dict(actual='RETURN', rule='Equals text', expected='OK'))
        item = self.reconcile(v)
        count = len(self.calls)
        self.send(item)
        with self.assertRaises(ValueError):
            self.send(item)
        done = self.complete()
        self.assertEqual(len(self.calls),count+1)
        self.assertEqual(self.calls[-1]['studioCorrection'],record)
        self.assertEqual(done['events'][:len(before['events'])],before['events'])
        for key in ('text','owner','unrelated','write','source','inspect'):
            self.assertEqual(done['states'][key],before['states'][key])
        self.assertEqual(done['callBudget']['used'],before['callBudget']['used']+1)
        self.assertEqual(done['states']['compare']['attempts'],before['states']['compare']['attempts']+1)
        import attempt_history
        report = attempt_history.describe(done)
        self.assertEqual(report['kinds']['comparison'], 1)
        self.assertEqual(report['attempts'][-1]['kind'], 'comparison')
        self.assertEqual(report['attempts'][-1]['node'], 'compare')
        self.assertNotIn('Private operator aside', str(report))
        self.assertNotIn('Private operator aside', json.dumps(self.calls[-1]))
        for change in ('binding','draft','scope','old-note','request'):
            changed=deepcopy(done)
            e=next(e for e in changed['events'] if e['event']=='reconcile')
            if change=='old-note':
                changed['states']['write']['feedback'][-1]['note']='omitted'
            elif change=='request':
                next(x for x in reversed(changed['events']) if x['event']=='inference')['request']='a'*64
            else:
                e['decision'][change]='a'*64
            with self.assertRaises(ValueError,msg=change):
                packet.evidence(changed)

    def test_an_unresolved_claim_stays_blocked_without_a_second_offer(self):
        before,v=self.blocked()
        self.dispute=True
        self.send(self.reconcile(v))
        after=self.runtime.advance(self.key)
        self.assertEqual(after['status'],'failed')
        self.assertTrue(after['states']['gate']['denied'])
        self.assertEqual(after['states']['accept']['attempts'],0)
        self.assertEqual(before['states']['inspect'],after['states']['inspect'])
        again=self.view('gate')
        self.assertIsNone(again.get('correction'))
        self.assertTrue(again['historyCompared'])
        self.assertEqual(again['checkDetail']['count'],3)
        with self.assertRaises(ValueError):
            self.send(payload(again,mode='reconcile',extra=False,correction=v['correction']['ticket']))
        self.assertEqual(self.runtime.peek(self.key),after)

    def test_requires_exact_consent_and_an_unchanged_snapshot(self):
        before,v=self.blocked()
        sends=self.scheduled.call_count
        for args in (dict(note='replace this'),dict(extra=True),dict(raw='other'),dict(confirmed=False),
                     dict(correction=''),dict(mode='revise'),dict(proof='fake'),dict(repeatConfirmed=True),
                     dict(draftReader=v['draftReader']['choice']),dict(query='another'),dict(version='stale')):
            with self.assertRaises(ValueError, msg=str(args)):
                self.send(dict(self.reconcile(v),**args))
        self.assertEqual(before,self.runtime.peek(self.key))
        self.assertEqual(self.scheduled.call_count,sends)

    def test_expired_consent_cannot_resend_history_after_uncertainty(self):
        _,v=self.blocked()
        self.fail_once=True
        self.send(self.reconcile(v))
        timed=self.runtime.advance(self.key)
        self.assertEqual(timed['status'],'uncertain')
        self.assertIn('studioCorrection', self.calls[-1])
        with self.assertRaises(ValueError):
            self.send(self.reconcile(v))
        self.assertEqual(timed,self.runtime.peek(self.key))
        self.runtime.action(self.key,'retry','compare',timed['states']['compare']['token'],
                            'Synthetic result checked. Accept possible duplicate charge.')
        again=self.runtime.advance(self.key)
        self.assertNotIn('studioCorrection', self.calls[-1])
        self.assertEqual(again['status'],'failed')
        self.assertFalse(self.view('gate').get('correction'))

    def test_do_not_offer_a_recheck_that_can_never_obtain_the_required_tools(self):
        import agent_files
        from unittest.mock import patch
        g = test_review_links.workflow()
        next(n for n in g['nodes'] if n['id']=='compare')['config']['needs'] = dict(working_files='required')
        create = self.runtime.create_once
        def begin(*a,**kw):
            key,fresh = create(*a,**kw)
            self.runtime.work_grant = agent_files.Grant(self.home, self.runtime.peek(key),
                                                        dict(files=True, web=False, calls=2, kib=32))
            return key,fresh
        def respond(*a,**kw):
            out,meta = self.invoke(*a,**kw)
            return out,dict(meta,tools=bool(kw.get('reader')))
        with patch.object(test_review_links,'workflow',return_value=g), \
                patch.object(self.runtime,'create_once',side_effect=begin), \
                patch.object(self.runtime,'invoke',side_effect=respond):
            saved, view = self.blocked()
        self.assertNotIn('correction',view)
        with self.assertRaisesRegex(ValueError,'unavailable'):
            self.send(payload(view,mode='reconcile',extra=False,correction='b'*64))
        self.assertEqual(self.runtime.peek(self.key),saved)

    def test_optional_work_tools_do_not_prevent_a_recheck(self):
        from unittest.mock import patch
        g = test_review_links.workflow()
        next(n for n in g['nodes'] if n['id']=='compare')['config']['needs'] = dict(working_files='optional')
        with patch.object(test_review_links,'workflow',return_value=g):
            _, view = self.blocked()
        self.assertIn('correction',view)
        self.send(self.reconcile(view))
        self.complete()

    def test_saved_recheck_waits_for_resume_and_excludes_work_tools(self):
        before,_=self.blocked()
        count=len(self.calls)
        self.runtime.action(self.key,'pause')
        v=self.view('gate')
        self.scheduled.reset_mock()
        result=self.send(self.reconcile(v))
        self.assertTrue(result['paused'])
        self.scheduled.assert_not_called()
        self.assertEqual(self.runtime.peek(self.key)['status'],'paused')
        self.assertEqual(len(self.calls), count)
        # A clean runtime reads the stored decision. No in-memory approval is borrowed.
        fresh=engine.Engine(self.runtime.root,self.invoke)
        self.assertEqual(fresh.peek(self.key), self.runtime.peek(self.key))
        fresh.agent_grant = self.host.agent_grants[self.key]
        fresh.work_grant = Mock()
        fresh.work_grant.scope.return_value=None
        fresh.work_grant.open.return_value=None
        self.runtime=fresh
        fresh.action(self.key,'resume')
        result=self.complete()
        self.assertEqual(len(self.calls), count+1)
        self.assertEqual(before['states']['write'],result['states']['write'])
        self.assertFalse(any(call.args[1]=='compare' for call in fresh.work_grant.open.call_args_list))

    def test_only_current_unedited_claims_with_an_exact_author_receipt(self):
        run,v=self.blocked()
        plan=engine._Plan.for_run(run)
        for issue in ('request','output','input','extra','simulatedBinding','displaced','unknown'):
            trial=deepcopy(run)
            states=trial['states']
            if issue in ('request','simulatedBinding'):
                call=next(e for e in reversed(trial['events']) if e['event']=='inference' and e['node']=='write')
                call['request' if issue=='request' else 'response']='c'*64
            elif issue=='output':
                states['write']['editedByOperator']='old draft'
            elif issue=='input':
                states['source']['versions']['card']='not the current draft'
            elif issue=='extra':
                states['write']['feedback'][-1]['repair']['extra']=True
            elif issue=='displaced':
                states['accept']['status']='completed'
            else:
                states['compare']['status']='uncertain'
            self.assertIsNone(review_recheck.offer(trial,plan,'gate'),issue)
        self.assertEqual(self.runtime.peek(self.key),run)

    def test_excerpts_are_verified_not_recovered_from_free_text(self):
        before=dict(states=dict(review={'reviews':[]},compare={'output':{
            'reason':'genuine earlier words and an omitted tail', 'unseen':'hidden', 'flag':False}}))
        text='reason — genuine earlier words … [excerpt]\\nunseen — made up\\nprivate'
        excerpts=review_recheck._excerpts(before,'review','compare',text)
        self.assertEqual(excerpts,[dict(source='audit',field='reason',text='genuine earlier words',partial=True)])
        self.assertFalse(review_recheck._excerpts(before,'review','compare','reason — false … [excerpt]'))
