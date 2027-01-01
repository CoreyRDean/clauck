import copy
import json
from pathlib import Path
import tempfile
import unittest

import builder
import engine
import examples
import graph
import inspection
import packet

node, cycle = examples.node, examples.cycle


def repeat(child, count, name='Repeat'):
    return cycle(name, [
        node('initial','Start','input',0),
        node('repeat','One at a time','repeat',1,pin=graph.digest(child),limit=count),
        node('done','Finish','script',2,op='identity',arg='')
    ], [('initial','repeat'),('repeat','done')], [child])


def body(human=False):
    nodes=[node('start','Value','input',0),
           node('mark','Mark','loop',1,op='append',arg='!',until='',limit=1)]
    edges=[('start','mark')]
    if human:
        nodes.append(node('gate','Accept','human',2,prompt='Review each pass'))
        edges.append(('mark','gate'))
    return cycle('Mark text',nodes,edges)


class Repetition(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.e = engine.Engine(Path(self.tmp.name), None)

    def test_zero_and_max(self):
        for count in [0,1,25,26]:
            g = repeat(body(),count)
            rid = self.e.create(g, {'initial':'x'}, [])
            run = self.e.advance(rid)
            self.assertEqual(run['states']['done']['output'],'x'+'!'*count)
            self.assertEqual(len(run['states']),3+count*2)
            raw = packet.evidence(run)
            self.assertTrue(packet.verify(raw,packet.sha(raw)))
        for invalid in (-1,257,True,1.0):
            with self.assertRaises(ValueError):
                repeat(body(),invalid)
        with self.assertRaises(ValueError):
            repeat(repeat(body(),25),25,'Outer')

    def test_both_shared_limits_at_once(self):
        child = body()
        pin = graph.digest(child)
        nodes = [node('start','Input','input',0),
                 node('batch','Batch','repeat',1,pin=pin,limit=126),
                 node('tail','Tail','loop',2,op='trim',arg='',limit=4,until=''),
                 node('out','Result','script',3,op='identity',arg='')]
        g = cycle('Full', nodes, [('start','batch'),('batch','tail'),('tail','out')], [child])
        self.assertEqual(inspection.summary(g)['expanded'], 256)
        for index, value, reason in [(1,127,'expanded nodes'), (2,5,'iterations')]:
            changed = copy.deepcopy(g)
            changed['nodes'][index]['config']['limit'] = value
            with self.assertRaisesRegex(ValueError, reason):
                graph.validate(changed)
        # Zero passes do not exempt the immutable definition from validation.
        g['nodes'][1]['config']['limit'] = 0
        g['packages'][pin]['nodes'][1]['config']['limit'] = 2
        with self.assertRaisesRegex(ValueError, 'changed package'):
            graph.validate(g)

    def test_zero_body_at_expansion_boundary(self):
        child = body()
        nodes = [node('s'+str(i),'Start','input',0) for i in range(255)]
        nodes.append(node('rep','Repeat','repeat',1,pin=graph.digest(child),limit=0))
        g = cycle('Boundary',nodes,[('s0','rep')],[child])
        self.assertEqual(len(engine._Plan(g).nodes),256)
        nodes[-1]['config']['limit']=1
        with self.assertRaisesRegex(ValueError,'256'):
            cycle('Overflow',nodes,[('s0','rep')],[child])

    def test_nested_decision_restart_and_cancel(self):
        g = repeat(body(True),2)
        rid = self.e.create(g,{'initial':'x'},[])
        first = self.e.advance(rid)
        one,two = 'repeat:1/gate','repeat:2/gate'
        self.assertEqual(first['status'],'waiting')
        self.assertEqual(first['states'][one]['candidate'],'x!')
        self.assertEqual(first['states'][two]['status'],'ready')
        token = first['states'][one]['token']
        self.e.action(rid,'approve',one,token)
        service = engine.Engine(self.tmp.name,None)
        second = service.advance(rid)
        self.assertEqual(second['states'][two]['candidate'],'x!!')
        with self.assertRaisesRegex(ValueError,'stale'):
            service.action(rid,'approve',two,token)
        self.assertEqual(second['states'][one]['attempts'],1)
        self.assertEqual(inspection.summary(g)['gates'][1]['node'],two)
        cancelled = service.action(rid,'cancel')
        self.assertEqual(cancelled['states'][one]['status'],'completed')
        self.assertEqual(cancelled['states'][two]['status'],'cancelled')
        self.assertEqual(cancelled['states']['done']['status'],'cancelled')
        with self.assertRaises(ValueError):
            packet.evidence(cancelled)

    def test_no_revalidation_explosion_with_zero_repeats(self):
        from unittest.mock import patch
        child=body()
        for depth in range(6):
            pin=graph.digest(child)
            nodes=[node('initial','Input','input',0)]
            links=[]
            previous='initial'
            for j in range(6):
                key='rep'+str(j)
                nodes.append(node(key,'Repeat','repeat',j+1,pin=pin,limit=0))
                links.append((previous,key))
                previous=key
            child=cycle('Nest '+str(depth),nodes,links,[child])
        with patch.object(graph, '_contract', wraps=graph._contract) as check:
            graph.validate(child)
            self.assertEqual(check.call_count,6*7+2)
        self.assertEqual(len(engine._Plan(child).nodes),7)

    def test_incompatible_and_shared_budget(self):
        child = cycle('Count', [node('raw','Text','input',0),
                      node('n','Characters','script',1,out='number',op='count',arg='')],[('raw','n')])
        with self.assertRaises(ValueError):
            repeat(child,2)
        inner = body()
        inner['nodes'][-1]['config']['limit']=25
        with self.assertRaisesRegex(ValueError,'iterations'):
            repeat(inner,10)

    def test_long_config_is_retained_locally(self):
        g = examples.library()[2]
        secret = 'Omitted configuration. '*200
        g['nodes'][1]['config']['prompt']=secret
        before = copy.deepcopy(g)
        def model(prompt,schema):
            self.assertNotIn(secret,prompt)
            draft=json.loads(prompt[len(builder.RULES):])['current']
            draft['name']='New name'
            return {'graph':json.dumps(draft),'summary':'Test rename','question':''}, {'synthetic':True}
        proposal=builder.propose(g,'Rename this graph',model)
        self.assertEqual(g,before)
        self.assertEqual(proposal['graph'],dict(before,name='New name'))
        def mutate(prompt,schema):
            reply,meta=model(prompt,schema)
            graph=json.loads(reply['graph'])
            graph['nodes'][1]['config']={'prompt':'replaced','fields':['season']}
            reply['graph']=json.dumps(graph)
            return reply,meta
        # A guessed prompt is discarded locally and the exact private settings
        # return with the proposed rename. The change must be visible for review.
        fixed=builder.propose(g,'Rename this graph',mutate)
        self.assertEqual(fixed['graph'],dict(before,name='New name'))
        self.assertIn('Kept the private settings', fixed['summary'])
        self.assertNotIn(secret, fixed['summary'])
        def alter_schema(prompt,schema):
            reply,meta=mutate(prompt,schema)
            changed=json.loads(reply['graph'])
            changed['nodes'][1]['config']['fields']=['new_field']
            return dict(reply,graph=json.dumps(changed)),meta
        with self.assertRaisesRegex(ValueError,'retained'):
            builder.propose(g,'Rename this graph',alter_schema)
