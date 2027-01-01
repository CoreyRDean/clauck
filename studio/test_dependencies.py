"""Tests for independent evidence, bounded correction and proposed work."""
import copy
import json
import tempfile
import unittest

import dependencies
import engine
from examples import node, cycle
import graph
import inspection
import packet


def task(key, needs=(), owner='reader', points=2):
    return dict(id=key,needs=list(needs),owner=owner,points=points,requirements=['R1'],
                tests=['A1'],output='Card',done='Verify title',risk='Lost note',rollback='Use original')


def sample():
    return dict(tasks=[task('A'),task('B',owner=' Reader '),task('C',['A'],owner='author'),
                       task('D',['B','C'],owner='writer',points=3)])


def contract():
    types={k:dict(type='string') for k in task('X')}
    types.update(points=dict(type='integer'))
    for k in ('needs','requirements','tests'):
        types[k]=dict(type='array',items=dict(type='string'))
    leaf=dict(type='object',required=list(types),properties=types,additionalProperties=False)
    return dict(version=1,schema=dict(type='object',additionalProperties=False,required=['tasks'],
                                     properties=dict(tasks=dict(type='array',items=leaf))))


def workflow():
    return cycle('Verify a work list',[
        node('inbox','Request','input',0),
        node('intact','Other result','script',1,330,op='trim',arg=''),
        node('plan','Draft','agent',1,out='object',prompt='Return tasks',fields=['tasks'],contract=contract()),
        node('analysis','Project effort','script',2,out='object',op='dependencies',arg='tasks',target='plan'),
        node('challenge','Challenge','agent',3,out='object',prompt='Check plan',fields=['finding']),
        node('support','Record','script',4,out='object',op='collect',arg=''),
        node('judge','Judge','review',5,out='object',target='plan',criteria=['Valid IDs','Feasible']),
        node('gate','Consider','human',6,out='object',target='plan',prompt='Review only.')
    ],[('inbox','plan'),('inbox','intact'),('plan','analysis'),('analysis','challenge'),('plan','challenge'),
       ('analysis','support'),('challenge','support'),('support','judge','context'),
       ('plan','judge','artifact'),('judge','gate')])


class Work(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls=[]
        self.value=sample()
        self.quote='Card'
        self.service=engine.Engine(folder.name,self.invoke)

    def invoke(self,prompt,schema,cancel):
        self.calls.append(prompt)
        if 'finding' in schema['properties']:
            return {'finding':'Separate proposal critique'},dict(simulated=True)
        if 'pass' in schema['properties']:
            return {'pass':True,'feedback':'Read two inputs','evidence':self.quote},dict(simulated=True)
        return self.value,dict(simulated=True)

    def test_reading_map_on_active_gate_and_replay(self):
        import archive_reader
        import examples
        g = examples.reading()
        rid = self.service.create(g, {'title':'Evening'}, [])
        run = self.service.advance(rid)
        token = run['states']['gate']['token']
        view = inspection.decision(run, 'gate', token)
        entry, = view['roadmaps']
        self.assertEqual(entry['node'], 'measured')
        self.assertEqual(entry['tasks'], run['states']['proposal']['output']['tasks'])
        self.assertEqual(entry['projection']['criticalPath'], ['Choose','Time','Review'])
        self.assertEqual(entry['projection']['simulation']['independent'], ['Room','Sound'])
        self.assertEqual(inspection.roadmaps(run, engine._Plan(g), {'title'}), [])
        for field, value in [('output',{}), ('versions',{}), ('version','wrong')]:
            damaged = copy.deepcopy(run)
            damaged['states']['measured'][field] = value
            with self.assertRaisesRegex(ValueError,'projection has changed'):
                inspection.roadmaps(damaged, engine._Plan(g))
            with self.assertRaisesRegex(ValueError,'projection has changed|Bundle was changed'):
                inspection.decision(damaged, 'gate', token)
        self.service.action(rid, 'approve', 'gate', token)
        proof = packet.evidence(self.service.advance(rid))
        self.assertEqual(archive_reader._read(proof)['roadmaps'], [entry])
        self.assertFalse(self.calls)

    def test_map_filters_unrelated_active_plans(self):
        g = cycle('Separate', [
            node('left','Left','input',0,out='object'),
            node('right','Right','input',0,out='object'),
            node('p','Map A','script',1,out='object',op='dependencies',arg='tasks'),
            node('q','Map B','script',1,out='object',op='dependencies',arg='tasks'),
            node('read','Read','human',2,out='object',prompt='Look at A')
        ], [('left','p'),('right','q'),('p','read')])
        rid = self.service.create(g, dict(left=sample(),right=dict(tasks=[task('Hidden')])), [])
        run = self.service.advance(rid)
        self.assertEqual(run['states']['q']['status'],'completed')
        view = inspection.decision(run, 'read', run['states']['read']['token'])
        self.assertEqual([p['node'] for p in view['roadmaps']], ['p'])
        self.assertNotIn('Hidden', json.dumps(view))

    def test_preview_uses_explicit_ids_and_keeps_descriptions(self):
        from copy import deepcopy
        import dependencies
        original = dict(sample(),roadmap='Plan')
        original['tasks'][0]['tests'] = ['T12A — Keep the last line.', 'Middle section must match']
        original['tasks'][1]['requirements'] = ['R11 — Verify file integrity']
        before = deepcopy(original)
        candidate, changes = dependencies.repair(original,'tasks')
        self.assertEqual(before,original)
        self.assertEqual([r['ref'] for r in changes],['T12A','Test.A.2','R11'])
        self.assertEqual([r['local'] for r in changes],[False,True,False])
        self.assertTrue(all(r['original'] in candidate['roadmap'] for r in changes))
        self.assertFalse(dependencies.repair(candidate, 'tasks'))
        self.assertFalse(dependencies.repair(sample(), 'tasks'))
        original['tasks'][0]['tests'] = ['T1 — First', 'T1 — Second']
        with self.assertRaises(ValueError):
            dependencies.repair(original, 'tasks')

    def test_projections(self):
        info=dependencies.analyze(sample(),'tasks')
        self.assertEqual(7,info['lowerBound'])
        refs=sample()
        refs['tasks'][0]['tests']=['AC01+','AC01-','AC01b']
        self.assertEqual(7,dependencies.analyze(refs,'tasks')['lowerBound'])
        self.assertEqual(7,info['scheduledSpan'])
        self.assertEqual(['A','C','D'],info['criticalPath'])
        self.assertEqual(['B'],info['simulation']['independent'])
        self.assertEqual(['B','C'],info['simulation']['readyAfterConfirmedCompletion'])
        self.assertEqual(9,info['simulation']['spanWithOnePointDelay'])
        self.assertEqual(6,len(info['rejected']))
        records=[task('step'+str(i),needs=['step'+str(i-1)] if i else []) for i in range(128)]
        self.assertEqual(dependencies.analyze({'tasks':records},'tasks')['scheduledSpan'],256)
        with self.assertRaises(ValueError):
            dependencies.analyze({'tasks':records+[task('over')]},'tasks')
        self.assertEqual(dependencies.project([task('one'),task('two',owner='  READER')])['scheduledSpan'],4)

    def test_damaged_plan(self):
        for patch in [dict(needs=['unknown']),dict(needs=['A']),dict(points=False),dict(approved=True),
                      dict(points=3.0),dict(points=0),dict(output=''),dict(needs=['B','B']),
                      dict(id='B'),dict(requirements=[]),dict(done=True),dict(rollback=None)]:
            value=sample()
            value['tasks'][0].update(patch)
            with self.assertRaises(ValueError):
                dependencies.analyze(value,'tasks')

    def test_revise_failed_script_preserves_independent_work_and_versioned_replay(self):
        self.value['tasks'][0]['needs']=['missing']
        rid=self.service.create(workflow(),{'inbox':'  Crop  '},['inference'])
        first=self.service.advance(rid)
        other=first['states']['intact']['version']
        held=first['states']['analysis']
        self.assertTrue(held['denied'])
        self.assertIn('unknown prerequisite',held['error'])
        self.assertEqual(1,len(self.calls))
        for command,token,note in [('retry',held['token'],'same'),('revise',held['token'],''),
                                   ('revise','old','different')]:
            with self.assertRaises(ValueError):
                self.service.action(rid,command,'analysis',token,note)
        self.value=sample()
        self.service.action(rid,'revise','analysis',held['token'],'Remove the invalid reference')
        waiting=self.service.advance(rid)
        self.assertEqual('waiting',waiting['status'],waiting['states']['analysis'])
        self.assertEqual(5,len(self.calls))
        for prompt in self.calls[-2:]:
            data=json.loads(prompt.split('\n')[-1])
            self.assertEqual(sample(),data['artifact'])
            evidence=data['sources']['supportingEvidence']
            self.assertEqual(graph.digest(sample()),evidence['analysis']['source'])
            self.assertIn('critique',evidence['challenge']['finding'])
        gate=waiting['states']['gate']
        decision=inspection.decision(waiting,'gate',gate['token'])
        self.assertEqual(decision['candidate'],sample())
        self.assertEqual(decision['roadmaps'][0]['tasks'], sample()['tasks'])
        self.assertEqual(decision['support'][0]['value']['analysis']['criticalPath'],['A','C','D'])
        pins={r['supportingVersion'] for r in decision['checks']}
        self.assertEqual(pins,{waiting['states']['support']['version']})
        self.service.action(rid,'revise','gate',gate['token'],'Clarify output')
        second=self.service.advance(rid)
        self.assertEqual(other,second['states']['intact']['version'])
        self.assertNotIn(second['states']['support']['version'],pins)
        self.service.action(rid,'approve','gate',second['states']['gate']['token'])
        done=self.service.advance(rid)
        self.assertEqual('completed',done['status'])
        proof=packet.evidence(done)
        self.assertEqual(9,len(self.calls))
        packet.verify(proof,packet.sha(proof))
        bad=copy.deepcopy(done)
        bad['states']['judge']['reviews'][0]['supportingVersion']=next(iter(pins))
        with self.assertRaises(ValueError):
            packet.evidence(bad)

    def test_context_is_never_the_artifact(self):
        self.quote='critique'
        rid=self.service.create(workflow(),{'inbox':'test'},['inference'])
        r=self.service.advance(rid)
        self.assertEqual('uncertain',r['states']['judge']['status'])
        self.assertEqual(0,r['states']['gate']['attempts'])

    def test_reject_external_or_skippable_evidence(self):
        for edge in [dict(port='other'),{'from':'plan'}]:
            g=workflow()
            next(e for e in g['edges'] if e['port']=='context').update(edge)
            with self.assertRaises(ValueError):
                graph.validate(g)
        g=workflow()
        g['edges'].append({'from':'inbox','to':'challenge','type':'text','when':'always','port':'other'})
        with self.assertRaisesRegex(ValueError,'derive only'):
            graph.validate(g)


    def test_documents(self):
        raw = json.dumps(dict(version=1,documents={'First.md':'/result/note','List.json':'/result/items'}))
        body = {'result':{'note':'Keep this exact.\r\n','items':[1,'two',False]}}
        info, data = packet.documents(body,raw)
        files = packet.verify(data,info['sha256'])
        self.assertEqual(files['First.md'],body['result']['note'].encode())
        self.assertEqual(graph.loads(files['List.json']),body['result']['items'])
        self.assertIn(b'\n- [First.md](First.md)\n',files['START-HERE.md'])
        with self.assertRaises(ValueError):
            packet.documents(dict(result=dict(body['result'],note='text\0')),raw)
        self.assertEqual(len(data),info['bytes'])
        for name in ('../a.md','x/y.txt','Foo.command','START-HERE.md','manifest.json','first.md'):
            with self.assertRaises(ValueError):
                packet.documents(body,raw.replace('List.json',name))
        with self.assertRaises(ValueError):
            packet.documents(body,raw.replace('/result/note','/result/items'))
        with self.assertRaises(ValueError):
            packet.documents(body,raw.replace('/result/note','/result/missing'))
        g = cycle('Read together',[
            node('result','Input','input',0,out='object'),
            node('zip','Reopen','script',1,out='object',op='documents',arg=raw),
            node('gate','Consider','human',2,out='object',prompt='Review only')
        ],[('result','zip'),('zip','gate')])
        rid=self.service.create(g,body,[])
        waiting=self.service.advance(rid)
        token=waiting['states']['gate']['token']
        decision=inspection.decision(waiting,'gate',token)
        self.assertEqual(decision['candidate'],info)
        import base64
        review=inspection.decision(waiting,'gate',token,'zip')
        self.assertEqual(base64.b64decode(review['data']),data)
        with self.assertRaises(ValueError):
            inspection.bundles(waiting)
        self.service.action(rid,'approve','gate',token)
        done=self.service.advance(rid)
        archives=inspection.bundles(done)
        self.assertEqual(len(archives),1)
        self.assertEqual(base64.b64decode(inspection.bundles(done,archives[0])['data']),data)
        with self.assertRaises(ValueError):
            inspection.bundles(done,dict(archives[0],sha256='a'*64))
        broken=copy.deepcopy(done)
        broken['events']=[e for e in broken['events'] if e['event']!='approve']
        self.assertFalse(inspection.bundles(broken))
        partial=copy.deepcopy(done)
        partial['states']['gate']['output'].pop('documents')
        self.assertFalse(inspection.bundles(partial))
        with self.assertRaises(ValueError):
            inspection.bundles(partial,archives[0])
        packet.evidence(done)

    def test_required_condition_controls_data_and_calls(self):
        for when in ('only-true','only-false'):
            g=cycle('Optional check',[
                node('message','Message','input',0),
                node('condition','Ask?','input',0,380,'boolean'),
                node('ask','Ask','agent',1,out='object',prompt='Summarize',fields=['finding']),
                node('result','Record','script',2,out='object',op='collect',arg='')
            ],[('message','ask'),('condition','ask','flag',when),('message','result'),('ask','result')])
            for condition in (True,False):
                count=len(self.calls)
                key=self.service.create(g,dict(message='Text',condition=condition),['inference'])
                done=self.service.advance(key)
                asked=condition==(when=='only-true')
                self.assertEqual('completed',done['status'])
                self.assertEqual(asked, 'ask' in done['states']['result']['output'])
                self.assertEqual(count+int(asked), len(self.calls))
                packet.evidence(done)
        g['edges'][0]['when']='only-true'
        with self.assertRaises(ValueError):
            graph.validate(g)

    def test_duplicate_control_is_acyclic_without_the_duplicate(self):
        from unittest.mock import patch
        original=dependencies.validate
        def broken(tasks):
            normalized=[dict(t,needs=list(dict.fromkeys(t['needs']))) for t in tasks]
            return original(normalized)
        with patch('dependencies.validate',broken):
            for size in (1,4,128):
                with self.subTest(size=size), self.assertRaisesRegex(ValueError,'duplicate prerequisite'):
                    dependencies.analyze(dict(tasks=[task('Leaf'+str(i)) for i in range(size)]),'tasks')

    def test_skipped_author_skips_all_support_and_review(self):
        g=workflow()
        g['nodes'].append(node('condition','Draft?','input',0,580,'boolean'))
        g['edges'].append({'from':'condition','to':'plan','type':'boolean','when':'only-true','port':'guard'})
        rid=self.service.create(g,dict(inbox='test',condition=False),['inference'])
        done=self.service.advance(rid)
        self.assertEqual('completed',done['status'])
        for key in ('plan','analysis','challenge','support','judge','gate'):
            self.assertEqual('skipped',done['states'][key]['status'])
        self.assertFalse(self.calls)
        packet.evidence(done)

    def test_flat_bundle_limits_and_mac_name_collisions(self):
        def make(ports):
            return cycle('Bundle',[
                node('source','Source','input',0),
                node('archive','Archive','script',1,out='object',op='bundle',arg='')
            ],[('source','archive',p) for p in ports])
        acceptable=['f'+str(i) for i in range(510)]
        make(acceptable)
        values=dict.fromkeys(acceptable,'source')
        info,data=packet.bundle(values)
        self.assertEqual(len(packet.verify(data,info['sha256'])),511)
        for bad in (['A','a'],['Manifest'],acceptable+['more']):
            with self.assertRaises(ValueError):
                make(bad)
            with self.assertRaises(ValueError):
                packet.bundle(dict.fromkeys(bad,'x'))
