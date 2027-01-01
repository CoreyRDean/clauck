"""End-to-end review recovery, including earlier journal formats. All model calls are synthetic."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import engine
import evidence_scope
import examples
import graph
import packet
import review_links
from test_run_repair import payload


def workflow(*, direct=True):
    n = examples.node
    return examples.cycle('Packing label', [
        n('text','Brief','input',0),
        n('unrelated','Preserve request','script',1,375,op='trim',arg=''),
        n('owner','Owner review','human',1,prompt='Use this brief?'),
        n('write','Write label','agent',2,out='object',prompt='Write a weight label.',fields=['label']),
        n('source','Check the label alone','agent',3,out='object',prompt='Copy the printed weight.',
          fields=['reported'],access=dict(tools=[],instructions=[])),
        n('inspect','Check both','review',4,out='object',target='write',
          criteria=['Has a unit','Shows total','Can be read']),
        n('compare','Compare with request','agent',5,out='object',prompt='Explain discrepancies',
          fields=['result','reason','other']),
        n('field','Extract result','script',6,op='field',arg='result'),
        n('gate','Require agreement','check',7,op='equals',arg='OK',target='write'),
        n('accept','Accept this result','human',8,prompt='Accept?',target='write')
    ], [('text','owner'),('text','unrelated'),('owner','write'),('write','source','card'),
        ('write','inspect','artifact'),('source','inspect','context'),('inspect','compare','checked'),
        ('source' if direct else 'owner','compare','memo'),('compare','field'),('field','gate'),('gate','accept')])


class ReviewCase(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name)
        self.calls = []
        self.fixed = False
        self.host = app.Studio(self.home, self.invoke)
        self.addCleanup(self.host.stop)
        self.runtime = self.host.engine
        work = patch.object(self.host,'schedule')
        self.scheduled = work.start()
        self.addCleanup(work.stop)

    def invoke(self,prompt,schema,cancel=None,**opts):
        data = json.loads(prompt.splitlines()[-1])
        self.calls.append(data)
        label = '45 kg' if self.fixed else '45'
        if 'label' in schema['properties']:
            out = dict(label=label)
        elif 'reported' in schema['properties']:
            out = dict(reported=label)
        elif 'pass' in schema['properties']:
            ok = self.fixed or data['criterion']=='Can be read'
            out = {'pass':ok, 'evidence':label, 'feedback':'Clear' if ok else 'Add a unit'}
        else:
            out = dict(result='OK' if self.fixed else 'RETURN',reason='Check the missing units',other='A'*4400)
        return out, dict(tools=False, synthetic=True,callDigest=graph.digest([len(self.calls)]))

    def start(self, direct=True):
        self.key,_ = self.runtime.create_once(workflow(direct=direct),{'text':'Weight'},['inference'],'4'*32,call_limit=42)
        ticket = self.host.request('agent-review',dict(id=self.key),local_log=True)['ticket']
        self.host.request('agent-reconnect',dict(id=self.key,accessConsent=dict(ticket=ticket,confirmed=True)),local_log=True)
        self.runtime.agent_grant = self.host.agent_grants[self.key]
        r = self.runtime.advance(self.key)
        self.runtime.action(self.key,'approve','owner',r['states']['owner']['token'],'Never disclose this note')
        r = self.runtime.advance(self.key)
        self.assertTrue(r['states']['inspect']['denied'])
        return r

    def view(self,key):
        r=self.runtime.peek(self.key)
        return self.host.request('repair-preview',dict(id=self.key,node=key,expected=len(r['events'])),local_log=True)

    def send(self,item):
        return self.host.request('repair-apply',item,local_log=True)

    def forward(self):
        v=self.view('inspect')
        self.send(payload(v,mode='exception',extra=False,exception=v['exception']))
        return self.runtime.advance(self.key)

    def complete(self):
        r=self.runtime.advance(self.key)
        self.assertEqual(r['status'],'waiting',[(k,v.get('error')) for k,v in r['states'].items()])
        self.runtime.action(self.key,'approve','accept',r['states']['accept']['token'],'')
        done=self.runtime.advance(self.key)
        packet.evidence(done)
        return done


class ReviewLinks(ReviewCase):
    def test_legacy_return_carries_links_to_review_and_audit_without_prior_decisions_in_reader(self):
        with patch.object(review_links,'applies',return_value=False):
            self.start()
            first=self.forward()
            self.assertNotIn('studioReview',self.calls[-1])
            self.send(payload(self.view('gate')))
            self.runtime.advance(self.key)
            second=self.forward()
        view=self.view('gate')
        info=view['checkDetail']
        self.assertEqual(info['count'],2)
        self.assertEqual((info['field'],info['expected'],info['actual']),('result','OK','RETURN'))
        self.assertEqual(info['rows'][0]['value'],'Check the missing units')
        self.assertTrue(info['rows'][1]['value'].endswith('[excerpt]'))
        self.assertEqual([e['number'] for e in info['exceptions']],[1,2])
        self.assertFalse(info['link']['draftOnly'])
        self.assertIn('upstreamDecisions',self.calls[1])
        self.assertEqual(info['link']['supportingInputVersion'],view['version'])
        for args in ({},{'draftReader':dict(review='inspect',reader='write')},
                     {'draftReader':None},{'draftReader':view['draftReader']['choice'],'mode':'edit'}):
            with self.assertRaises(ValueError):
                self.send(payload(view,**args))
        self.assertEqual(second,self.runtime.peek(self.key))
        self.fixed=True
        selected=payload(view,draftReader=view['draftReader']['choice'],note='Check the missing units')
        self.send(selected)
        with self.assertRaises(ValueError): self.send(selected)
        done=self.complete()
        seq=done['states']
        for k in ('text','owner','unrelated'):
            self.assertEqual(first['states'][k],seq[k])
        self.assertEqual(done['events'][:len(second['events'])],second['events'])
        self.assertEqual(done['callBudget']['used'],18)
        self.assertNotIn('Never disclose this note',json.dumps(self.calls))
        self.assertEqual(self.calls[-6]['feedback'][-1]['note'],'Check the missing units')
        self.assertEqual(self.calls[-5],dict(feedback=[],inputs=dict(card={'label':'45 kg'})))
        for d in self.calls[-4:]:
            link,=d['studioReview']
            self.assertTrue(link['draftOnly'] and link['simulated'])
            self.assertEqual(link['supportingInputVersion'],seq['write']['version'])
            self.assertEqual(link['artifactVersion'],seq['write']['version'])
            self.assertEqual(link['artifactSHA256'],graph.digest(seq['write']['output']))
            self.assertEqual(link['supportingVersion'],seq['source']['version'])
            self.assertNotEqual(link['supportingVersion'],link['artifactVersion'])
        self.assertEqual(link['failedCriteriaForwarded'],[])
        self.assertEqual(link['reviewVersion'],seq['inspect']['version'])
        self.assertEqual(seq['inspect']['output'],seq['write']['output'])
        for mode in ('stale','method','reader','decision'):
            changed=deepcopy(done)
            if mode=='stale':
                changed['states']['source']['versions']['card']=view['version']
            elif mode=='decision':
                changed['states']['write']['feedback'][-1]['repair']['draftReader']['reader']='owner'
            else:
                role='source' if mode=='reader' else 'inspect'
                last=next(e for e in reversed(changed['events']) if e['node']==role and e['event']=='started')
                del last['linkMethod']
            with self.assertRaises(ValueError,msg=mode): packet.evidence(changed)

    def test_fresh_review_keeps_exception_distinct_from_pass(self):
        self.start()
        r=self.forward()
        record=self.calls[-1]['studioReview'][0]
        self.assertEqual(record['failedCriteriaForwarded'],[1,2])
        self.assertFalse(record['draftOnly'])
        visited = deepcopy(r)
        engine._event(visited, evidence_scope.VISIT, 'source', step='failed')
        plan = engine._Plan.for_run(visited)
        self.assertEqual(review_links.link(visited,plan,'inspect',visited['states']['inspect']['versions'])['supportingVersion'],
                         record['supportingVersion'])
        current=self.host.request('read',dict(id=self.key,display=True),local_log=True)
        self.assertEqual(current['trace']['inspect']['readerLink']['artifactVersion'],r['states']['write']['version'])
        public=self.host.request('read',dict(id=self.key,display=True))
        self.assertNotIn('readerLink',public['trace']['inspect'])
        self.assertEqual(record['supportingVersion'],r['states']['source']['version'])
        for mode in ('edited','wire','version','changed'):
            bad=deepcopy(r)
            s=bad['states']
            if mode=='edited': s['source']['editedByOperator']='an earlier draft'
            if mode=='wire': s['source']['versions']['card']='different'
            if mode=='version': s['inspect']['versions']['context']='different'
            if mode=='changed': s['source']['output']['reported']='changed'
            self.assertIsNone(review_links.link(bad,engine._Plan.for_run(bad),'inspect',s['inspect']['versions']))
        self.fixed=True
        self.send(payload(self.view('gate'),note='Add units'))
        self.complete()
        self.assertIn('upstreamDecisions',self.calls[-5])
        self.assertFalse(self.calls[-1]['studioReview'][0]['draftOnly'])

    def test_unrelated_context_is_not_bound_to_the_audit(self):
        self.start(direct=False)
        self.forward()
        self.assertNotIn('studioReview',self.calls[-1])
        self.assertIsNone(self.view('gate')['checkDetail']['link'])

    def test_only_a_new_revision_can_change_reader_scope(self):
        self.start()
        view=self.view('inspect')
        self.assertEqual(view['readerCalls'],1)
        option=view['draftReader']['choice']
        for mode in ('recheck','exception'):
            with self.assertRaises(ValueError):
                self.send(payload(view,mode=mode,draftReader=option))
        self.send(payload(view,mode='recheck',note='Check the unit'))
        self.runtime.advance(self.key)
        self.assertFalse(self.calls[-1]['studioReview'][0]['draftOnly'])
        view=self.view('inspect')
        self.fixed=True
        self.send(payload(view,draftReader=option,repeatConfirmed=True))
        self.complete()
        self.assertTrue(self.calls[-1]['studioReview'][0]['draftOnly'])
