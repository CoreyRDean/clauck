import tempfile
import unittest
from pathlib import Path

import app
import builder
import engine
import examples
import graph


class Integration(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.home = Path(self.folder.name)
        self.calls = []

    def fake(self, prompt, schema, cancel):
        self.assertFalse(cancel())
        self.calls.append(prompt)
        fields = schema['properties']
        if 'season' in fields:
            return {'season':'spring'}, {'simulated': True}
        if 'sentence' in fields:
            return {'sentence':'Spring buds are visible.'}, {'simulated': True}
        if 'pass' in fields:
            return {'pass': True, 'evidence':'buds', 'feedback':'quotes cue'}, {'simulated': True}
        raise AssertionError('Unexpected inference')

    def test_two_distinct_reviews_and_selected_file_approval(self):
        import base64
        import inspection
        import packet

        inputs = dict(artifact='Tin lighthouse', collector='A red lighthouse.\r\nUnknown maker.')
        source = dict(name=inputs['artifact'], paragraph=inputs['collector'])
        calls = []

        def fixture(prompt, schema, cancel):
            row = graph.loads(prompt.split('\n')[-1])
            calls.append(row)
            if 'criterion' in row:
                self.assertEqual(row['sources']['inputs']['source'], source)
                return dict(evidence='lighthouse', feedback='Fixture only', **{'pass':True}), dict(simulated=True)
            self.assertEqual(row['inputs']['source'],source)
            if 'brief' in schema['properties']:
                return {'brief':'Tin lighthouse. Maker unknown.'}, dict(simulated=True)
            self.assertEqual(row['inputs']['approved']['brief'], 'Tin lighthouse. Maker unknown.')
            self.assertEqual(len(row['upstreamDecisions']), 1)
            label = 'The collector recalls “A red lighthouse.”' if row['feedback'] else 'A red lighthouse.'
            return dict(label=label), dict(simulated=True)

        engine1 = engine.Engine(self.home, fixture)
        g = examples.exhibit()
        rid = engine1.create(g, inputs, ['inference'], call_limit=4)
        first = engine1.advance(rid)
        self.assertEqual(len(calls), 2)
        self.assertEqual(first['states']['label']['attempts'], 0)
        engine1.action(rid, 'approve', 'approved', first['states']['approved']['token'])
        ready = engine1.advance(rid)
        self.assertEqual(len(calls), 4)
        prior = ready['states']['save']['token']
        old = ready['states']['documents']['output']
        engine1.action(rid, 'revise', 'save', prior, 'Attribute the quote')
        limit = engine1.advance(rid)
        self.assertEqual(limit['status'], 'limited')
        resumed = engine.Engine(self.home, fixture)
        resumed.action(rid, 'extend', token=limit['callHold']['token'], add=2)
        revised = resumed.advance(rid)
        self.assertEqual(ready['states']['approved'],revised['states']['approved'])
        self.assertNotEqual(old['sha256'],revised['states']['documents']['output']['sha256'])
        with self.assertRaises(ValueError):
            resumed.action(rid, 'approve', 'save', prior)
        resumed.action(rid, 'approve', 'save', revised['states']['save']['token'])
        done = resumed.advance(rid)
        self.assertEqual(len(calls), 6)
        receipt, = inspection.bundles(done)
        self.assertEqual(receipt['gate'], 'save')
        raw = base64.b64decode(inspection.bundles(done, receipt)['data'])
        docs = packet.verify(raw,receipt['sha256'])
        self.assertEqual(docs['Collector.txt'], inputs['collector'].encode())
        self.assertIn(b'collector recalls', docs['Gallery.md'])
        packet.evidence(done)

    def test_example_runs(self):
        studio = app.Studio(self.home, self.fake)
        self.addCleanup(studio.pool.shutdown)
        graphs = {g['name']: g for g in studio.bootstrap()['graphs']}
        card, route, mixed = (graphs[n] for n in ('Title workshop','Review router','Field notes'))
        service = studio.engine
        key = service.create(card, {'title':' Herb garden '}, [])
        paused = service.advance(key, True)
        self.assertEqual('paused', paused['status'])
        original = paused['states']['title']['version']
        service = engine.Engine(studio.runs, self.fake)
        service.action(key, 'resume')
        done = service.advance(key)
        self.assertEqual(done['states']['card']['output'], 'HERB GARDEN · Source length 11')
        expanded = service.advance(service.create(card, {'title':' ß '}, []))
        self.assertEqual(expanded['states']['card']['output'], 'SS · Source length 1')
        self.assertEqual(done['states']['title']['version'], original)
        self.assertEqual(done['states']['clean/trim']['output'], 'Herb garden')
        for value in (False, True):
            key = service.create(route, {'ready':value}, [])
            snapshot = service.advance(key)
            if value:
                self.assertEqual(snapshot['status'], 'waiting')
                service.action(key, 'approve', 'gate', snapshot['states']['gate']['token'])
                snapshot = service.advance(key)
            self.assertEqual(snapshot['states']['decision']['output'], {'gate':True} if value else {'defer':False})
        self.assertEqual(self.calls, [])
        with self.assertRaises(ValueError):
            service.create(mixed, {'note':'April'}, [])
        key = service.create(mixed, {'note':'April'}, ['inference'])
        initial = service.advance(key)
        self.assertEqual(initial['status'], 'waiting', initial['states'])
        self.assertEqual(len(self.calls), 3)
        token = initial['states']['accept']['token']
        service.action(key, 'revise', 'accept', token, 'Mention spring')
        revised = service.advance(key)
        self.assertEqual(len(self.calls), 5)
        self.assertIn('Mention spring', self.calls[-2])
        with self.assertRaises(ValueError):
            service.action(key, 'approve', 'accept', token)
        service.action(key, 'approve', 'accept', revised['states']['accept']['token'])
        self.assertEqual(service.advance(key)['status'], 'completed')

    def test_unapplied_proposal_round_trip(self):
        import json
        graph_before = examples.library()[0]
        def model(prompt,schema,cancel):
            self.assertFalse(cancel())
            self.calls.append(prompt)
            changed = dict(graph_before, name='Redraft', packages={})
            reply = dict(graph=json.dumps(changed,indent=3), summary='Edit title', question='')
            return reply, dict(simulated=True, privateUnknown='untrusted')
        studio=app.Studio(self.home,model)
        self.addCleanup(studio.stop)
        data=dict(intent='Revise',graph=graph_before,mode='codex',share=True)
        def submit(request):
            view=studio.request('build-preview',request)
            return studio.request('build',dict(request, ticket=view['ticket'], material=view['material'],
                                               confirmed=True))
        self.assertNotIn('receipt',submit(data))
        self.assertEqual(studio.request('proposals',{})['items'],[])
        proposed=submit(dict(data,keep=True))
        key=proposed['receipt']
        record=graph.loads((studio.proposals/(key+'.json')).read_bytes())
        self.assertIn('\n   ',record['reply']['graph'])
        self.assertNotIn('privateUnknown',str(record))
        self.assertFalse(list(studio.runs.iterdir()))
        self.assertFalse(list(studio.library.iterdir()))
        other=app.Studio(self.home,None)
        self.addCleanup(other.stop)
        self.assertEqual(other.request('proposals',{})['items'][0]['receipt'],key)
        recovered=other.request('proposal',dict(receipt=key))
        self.assertEqual(recovered['source'],graph_before)
        self.assertEqual(recovered['graph'],proposed['graph'])
        self.assertTrue(recovered['sameInstructions'])
        self.assertEqual(len(self.calls),2)
        record['reply']['summary']='Another change'
        (studio.proposals/(key+'.json')).write_bytes(graph.encode(record))
        with self.assertRaisesRegex(ValueError,'changed'):
            other.request('proposal',dict(receipt=key))
        self.assertEqual(other.request('proposals',{})['items'],[])
        with self.assertRaises(ValueError):
            other.request('proposal',dict(receipt='../other'))

    def test_no_silent_model(self):
        studio = app.Studio(self.home, self.fake)
        self.addCleanup(studio.pool.shutdown)
        g = studio.bootstrap()['graphs'][0]
        for text in ('Please figure this out', 'Send this to a friend', 'Add a human gate and publish'):
            reply = studio.request('build', dict(graph=g,intent=text))
            self.assertTrue(reply['question'])
            self.assertEqual(reply['graph'], g)
        first = builder.local(g, 'Trim text, uppercase it, then ask for approval')['graph']
        new = builder.local(first, 'Rename step1 to Clean')['graph']
        self.assertEqual(new['nodes'][1]['label'], 'Clean')
        self.assertFalse(self.calls)
        pin = studio.request('save', dict(graph=new))['digest']
        self.assertEqual(pin, graph.digest(studio.bootstrap()['graphs'][-1]))


class Replay(unittest.TestCase):
    def test_replay(self):
        import packet
        import copy
        with tempfile.TemporaryDirectory() as folder:
            service = engine.Engine(folder, None)
            g = builder.local(examples.library()[0], 'Add a human gate')['graph']
            key = service.create(g, {'title':'Herb'}, [])
            r = service.advance(key)
            with self.assertRaises(ValueError):
                packet.evidence(r)
            service.action(key,'approve','step1',r['states']['step1']['token'])
            done = service.advance(key)
            archive = packet.evidence(done)
            self.assertEqual(packet.verify(archive, packet.sha(archive))['graph.json'], graph.encode(g))
            for field in ('version','output'):
                bad = copy.deepcopy(done)
                bad['states']['card'][field] = 'edit'
                with self.assertRaises(ValueError):
                    packet.evidence(bad)
            done['events'] = [e for e in done['events'] if e['event'] != 'approve']
            with self.assertRaises(ValueError):
                packet.evidence(done)

    def test_bundle(self):
        import packet
        values = {'notes': {'title':'Example'}}
        info, data = packet.bundle(values)
        self.assertEqual(info['bytes'],len(data))
        self.assertEqual(packet.verify(data, info['sha256'])['notes.json'],graph.encode(values['notes']))
        with self.assertRaises(ValueError):
            packet.verify(data[:-10],info['sha256'])


if __name__ == '__main__':
    unittest.main()
