"""Attempt budgets count durable starts. These tests never invoke a provider."""
import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import engine
from examples import cycle, node
import graph
import packet


def parallel():
    return cycle('Labels', [
        node('note','Note','input',0),
        node('left','Left','agent',1,50,'object',prompt='Write left',fields=['label']),
        node('right','Right','agent',1,310,'object',prompt='Write right',fields=['label']),
        node('other','Local','script',2,410,op='trim',arg=''),
        node('both','Join','script',3,out='object',op='collect',arg='')
    ],[('note','left'),('note','right'),('note','other'),('left','both'),('right','both'),('other','both')])


class Limits(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.calls=[]
        self.service=engine.Engine(self.root,self.answer)
        self.input=dict(note='  July ')
        self.grants=['inference']

    def answer(self,prompt,schema,cancel):
        self.calls.append(prompt)
        if 'pass' in schema['properties']:
            return {'pass': True,'feedback':'Simulated','evidence':'July'},dict(simulated=True)
        return {'label':'July'},dict(simulated=True)

    def create(self,n,g=None):
        return self.service.create(g or parallel(),self.input,self.grants,call_limit=n)

    def test_limit_bounds_and_zero_permits_independent_local_work(self):
        for n in ('1',False,1.0,-1,2**53,{}):
            with self.subTest(n=n),self.assertRaises(ValueError):
                self.create(n)
        rid=self.create(0)
        first=self.service.advance(rid)
        self.assertEqual(first['status'],'limited')
        self.assertEqual(first['states']['other']['output'],'July')
        hold=first['callHold']
        self.assertEqual(self.service.read(rid),first)
        self.service.action(rid,'pause')
        self.service.action(rid,'resume')
        self.assertEqual(self.service.advance(rid)['callHold'],hold)
        self.assertFalse(self.calls)
        for amount in (True,False,1.0,'2',0,-1,2**53,None):
            with self.assertRaises(ValueError):
                self.service.action(rid,'extend',token=hold['token'],add=amount)
        with self.assertRaises(ValueError):
            self.service.action(rid,'extend',token='other',add=1)
        self.service.action(rid,'cancel')
        with self.assertRaises(ValueError):
            self.service.action(rid,'extend',token=hold['token'],add=1)
        self.assertFalse(self.calls)

    def test_large_caps_round_trip_and_reject_overflow(self):
        maximum = 2**53 - 1
        for limit in (100000, 100001, maximum):
            rid = self.create(limit)
            reopened = engine.Engine(self.root, self.answer).read(rid)
            self.assertEqual(reopened['callBudget'], dict(initial=limit, maximum=limit, used=0))
        self.assertFalse(self.calls)
        rid = self.create(1)
        token = self.service.advance(rid)['callHold']['token']
        with self.assertRaises(ValueError):
            self.service.action(rid, 'extend', token=token, add=maximum)
        self.service.action(rid, 'extend', token=token, add=maximum-1)
        done = engine.Engine(self.root, self.answer).advance(rid)
        self.assertEqual(done['callBudget'], dict(initial=1, maximum=maximum, used=2))
        self.assertEqual(len(self.calls), 2)
        proof = packet.evidence(done)
        packet.verify(proof, packet.sha(proof))
        # Even a consistent arithmetic sum must stay in the safe integer range.
        event = next(e for e in done['events'] if e['event'] == 'extend')
        event.update(add=maximum, maximum=maximum+1)
        done['callBudget']['maximum'] = maximum+1
        with self.assertRaises(ValueError):
            packet.evidence(done)

    def test_saturate_parallel_work_restart_and_duplicate_extension(self):
        rid=self.create(1)
        with ThreadPoolExecutor(4) as pool:
            results=list(pool.map(self.service.advance,[rid]*4))
        self.assertEqual(len(self.calls),1)
        self.assertEqual(len({r['callHold']['token'] for r in results}),1)
        self.assertEqual(results[0]['callBudget'],dict(initial=1,maximum=1,used=1))
        token=results[0]['callHold']['token']
        self.service=engine.Engine(self.root,self.answer)

        def extend(_):
            try:
                self.service.action(rid,'extend',token=token,add=1)
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(extend,range(4))),1)
        self.assertEqual(len(self.calls),1)
        self.assertEqual((rid,False),self.service.create_once(parallel(),self.input,self.grants,rid,call_limit=1))
        for cap in (2,None,0):
            with self.assertRaises(ValueError):
                self.service.create_once(parallel(),self.input,self.grants,rid,call_limit=cap)
        done=self.service.advance(rid)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(done['status'],'completed')
        self.assertEqual(done['callBudget'],dict(initial=1,maximum=2,used=2))
        proof=packet.evidence(done)
        self.assertEqual(packet.evidence(graph.loads(packet.verify(proof,packet.sha(proof))['journal.json'])),proof)
        for field in ('maximum','used','initial'):
            wrong=copy.deepcopy(done)
            wrong['callBudget'][field]+=1
            with self.assertRaises(ValueError):
                packet.evidence(wrong)
        for field in ('previous','add','maximum','hold','actor','graph'):
            wrong=copy.deepcopy(done)
            next(e for e in wrong['events'] if e['event']=='extend')[field]=None
            with self.subTest(field=field), self.assertRaises(ValueError):
                packet.evidence(wrong)

    def test_replay_cannot_reuse_an_earlier_hold(self):
        rid=self.create(0)
        for _ in range(2):
            held=self.service.advance(rid)
            self.service.action(rid,'extend',token=held['callHold']['token'],add=1)
        done=self.service.advance(rid)
        packet.evidence(done)
        holds=[e for e in done['events'] if e['event'] in ('limited','extend')]
        self.assertEqual(len(holds),4)
        for e in holds[2:]:
            e['hold']=holds[0]['hold']
        with self.assertRaisesRegex(ValueError,'hold'):
            packet.evidence(done)

    def test_caps_reconcile_each_model_before_execution(self):
        import call_limit
        rid=self.create(1)
        held=self.service.advance(rid)
        for tamper in ('swap','skip','boolean'):
            bad=copy.deepcopy(held)
            if tamper=='swap':
                bad['states']['left']['attempts']=0
                bad['states']['right']['attempts']=1
            elif tamper=='skip':
                next(e for e in bad['events'] if e['event']=='started' and e['node']=='left')['attempt']=2
            else:
                bad['states']['left']['attempts']=True
            with self.subTest(tamper=tamper),self.assertRaisesRegex(ValueError,'attempt'):
                call_limit.verify(bad, {'left','right'})

    def test_review_repair_does_not_refund_calls(self):
        g=cycle('Review', [
            node('note','Note','input',0),
            node('draft','Draft','agent',1,out='object',prompt='Draft',fields=['label']),
            node('review','Check','review',2,out='object',target='draft',criteria=['Month','Spelling']),
            node('gate','Approve','human',3,out='object',target='draft',prompt='Read')
        ],[('note','draft'),('draft','review'),('review','gate')])
        rid=self.create(2,g)
        partial=self.service.advance(rid)
        self.assertEqual('review',partial['callHold']['node'])
        self.assertEqual(len(partial['states']['review']['reviews']),1)
        self.service.action(rid,'extend',token=partial['callHold']['token'],add=1)
        wait=self.service.advance(rid)['states']['gate']
        self.service.action(rid,'revise','gate',wait['token'],'Check spelling again')
        lim=self.service.advance(rid)
        self.assertEqual(len(self.calls),3)
        self.assertEqual(lim['callHold']['node'],'draft')
        self.service.action(rid,'extend',token=lim['callHold']['token'],add=3)
        gate=self.service.advance(rid)['states']['gate']
        self.service.action(rid,'approve','gate',gate['token'])
        done=self.service.advance(rid)
        self.assertEqual(done['callBudget']['used'],6)
        packet.evidence(done)

    def test_uncertain_and_interrupted_reservations_are_spent(self):
        for mode in ('disconnect','interruption'):
            rid=self.create(1)
            if mode=='interruption':
                real=self.service._execute
                def disappear(path,plan,key,snapshot,values):
                    if engine.uses_model(plan.nodes[key]):
                        raise OSError('synthetic process interruption')
                    return real(path,plan,key,snapshot,values)
                with patch.object(self.service,'_execute',disappear):
                    with self.assertRaises(OSError):
                        self.service.advance(rid)
            else:
                self.service.invoke=lambda *args,**kwargs:(_ for _ in ()).throw(RuntimeError('unknown'))
                self.service.advance(rid)
            self.service=engine.Engine(self.root,self.answer)
            r=self.service.read(rid)
            self.assertEqual('uncertain',r['status'])
            state=r['states']['left']
            self.assertEqual(r['callBudget']['used'],1)
            with self.assertRaises(ValueError):
                self.service.action(rid,'retry','left',state['token'])
            self.service.action(rid,'retry','left',state['token'],'Synthetic interruption acknowledged')
            lim=self.service.advance(rid)
            self.assertEqual(lim['status'],'limited')
            self.service.action(rid,'extend',token=lim['callHold']['token'],add=2)
            done=self.service.advance(rid)
            self.assertEqual(done['callBudget']['used'],3)
            packet.evidence(done)

    def test_model_designed_gate_shares_capacity_with_parallel_approval(self):
        from test_decisions import designed, workflow
        for mode in ('guided','adaptive'):
            seen=[]
            def design(prompt,schema,cancel):
                seen.append(prompt)
                return designed(mode=='adaptive'),dict(simulated=True)
            self.service.invoke=design
            rid=self.service.create(workflow(mode),{'left':'North','right':'South'},
                                    self.grants,call_limit=0)
            hold=self.service.advance(rid)
            self.assertEqual(hold['callHold']['node'],'decide')
            self.assertEqual(hold['states']['approve']['status'],'waiting')
            self.assertFalse(seen)
            self.service.action(rid,'approve','approve',hold['states']['approve']['token'])
            new=self.service.advance(rid)
            with self.assertRaises(ValueError):
                self.service.action(rid,'extend',token=hold['callHold']['token'],add=1)
            self.service.action(rid,'extend',token=new['callHold']['token'],add=1)
            idea=self.service.advance(rid)['states']['decide']
            answers={'reply':'two'}
            if mode=='guided':
                answers['scope']='Public notes'
            self.service.action(rid,'respond','decide',idea['token'],answers=answers,
                                candidate=graph.digest(idea['candidate']))
            done=self.service.advance(rid)
            self.assertEqual(done['callBudget']['used'],1)
            self.assertEqual(len(seen),1)
            packet.evidence(done)

    def test_not_sent_and_retry_are_separate_attempts(self):
        class NotSent(Exception):
            attempted=False
            code='unavailable'
        def unavailable(*args,**kwargs):
            raise NotSent()
        self.service.invoke=unavailable
        rid=self.create(1)
        r=self.service.advance(rid)
        self.assertEqual(r['states']['left']['status'],'failed')
        self.assertEqual(r['callBudget']['used'],1)
        self.assertEqual(r['status'],'limited')
        self.service.action(rid,'retry','left',expected=r['events'][-1]['seq'])
        blocked=self.service.advance(rid)
        self.assertEqual(blocked['status'],'limited')
        self.assertEqual(blocked['states']['left']['attempts'],1)
        self.service.invoke=self.answer
        self.service.action(rid,'extend',token=blocked['callHold']['token'],add=2)
        done=self.service.advance(rid)
        self.assertEqual(done['callBudget']['used'],3)
        self.assertEqual(len(self.calls),2)
        packet.evidence(done)

    def test_checkpoint_failure_before_dispatch(self):
        rid=self.create(1)
        save=engine._save
        def fail(path,r):
            if r['callBudget']['used']:
                raise OSError('storage full')
            save(path,r)
        with patch('engine._save',fail),self.assertRaises(OSError):
            self.service.advance(rid)
        self.assertFalse(self.calls)
        self.assertEqual(self.service.read(rid)['callBudget']['used'],0)
        self.assertEqual(self.service.advance(rid)['status'],'limited')

    def test_cancellation_during_call_never_admits_the_next_model(self):
        arrived,released=threading.Event(),threading.Event()
        def delay(*args,**kwargs):
            arrived.set()
            released.wait(3)
            return self.answer(*args,**kwargs)
        self.service.invoke=delay
        rid=self.create(1)
        with ThreadPoolExecutor(1) as pool:
            result=pool.submit(self.service.advance,rid)
            self.assertTrue(arrived.wait(2))
            self.service.action(rid,'cancel')
            released.set()
            run=result.result(4)
        self.assertEqual(run['status'],'cancelled')
        self.assertEqual(run['callBudget']['used'],1)
        self.assertEqual(run['states']['right']['attempts'],0)
        self.assertNotIn('output',run['states']['left'])
