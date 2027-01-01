"""Mutation tests for the durable records. All model responses are synthetic."""
import copy
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import unittest

import app
import audit
import builder
import engine
import examples
import graph
import packet


class Trace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        n = examples.node
        self.g = examples.cycle('A short note', [
            n('source', 'Request', 'input', 0, out='object'),
            n('agent', 'Draft', 'agent', 1, out='object', prompt='Write', fields=['first','second']),
            n('review', 'Review', 'review', 2, out='object', criteria=['One', 'Two'], target='agent'),
            n('decision', 'Decision', 'human', 3, out='object', prompt='Read', target='agent'),
            n('last', 'Use approved text', 'agent', 4, out='object', prompt='Read', fields=['first','second'])
        ], [('source','agent'),('agent','review'),('review','decision'),('decision','last')])
        self.calls = 0
        self.e = engine.Engine(tmp.name, self.infer)
        self.rid = self.e.create(self.g, {'source': {'z': 'q', 'a': 2}}, ['inference'])

    def infer(self, prompt, schema, cancel=None):
        self.calls += 1
        if 'pass' in schema['properties']:
            result = {'pass':True, 'evidence':'quote', 'feedback':'Synthetic judgment'}
        else:
            result = {'second':'unrelated', 'first':'quote'}
        return result, {'synthetic':True, 'callDigest':graph.digest(self.calls)}

    def complete(self, revisions=0):
        r = self.e.advance(self.rid)
        for i in range(revisions):
            self.e.action(self.rid, 'revise', 'decision', r['states']['decision']['token'], 'Change '+str(i))
            r = self.e.advance(self.rid)
        self.e.action(self.rid, 'approve', 'decision', r['states']['decision']['token'], 'For this note only')
        r = self.e.advance(self.rid)
        self.assertEqual(r['status'], 'completed')
        raw = packet.evidence(r)
        reopened = graph.loads(packet.verify(raw, packet.sha(raw))['journal.json'])
        self.assertEqual(packet.evidence(reopened), raw)
        return r

    def test_history_and_calls(self):
        r = self.complete(2)
        for kind, field, value in [
            ('created','digest','fake'), ('created','step', True), ('created','occurrence', 'f'*32),
            ('started','attempt',5), ('started','versions',{'x':'changed'}),
            ('completed','version','fake'), ('approve','actor','changed'),
            ('approve','graph','other'), ('approve','expiresAt',0),
            ('waiting','candidate','fake'), ('revise','note','substitution'),
            ('inference','role','review'), ('inference','response','c'*64),
            ('inference','configuration','c'*64), ('inference','request','a'*64),
            ('assessed','assessment',{}), ('invalidated','previous',{}),
        ]:
            with self.subTest(kind=kind,field=field):
                bad = copy.deepcopy(r)
                next(e for e in bad['events'] if e['event']==kind)[field] = value
                with self.assertRaises(ValueError):
                    packet.evidence(bad)
        self.assertEqual(self.calls,10)

    def test_missing_events_even_after_renumbering(self):
        r = self.complete()
        for kind in ('created','started','completed','inference','assessed','waiting','approve'):
            with self.subTest(kind=kind):
                bad = copy.deepcopy(r)
                bad['events'].remove(next(e for e in bad['events'] if e['event']==kind))
                for i, e in enumerate(bad['events'],1):
                    e['seq'] = i
                with self.assertRaises(ValueError):
                    packet.evidence(bad)

    def test_canonical_response_digest_checked_on_reopen(self):
        # Synthetic Codex-shaped metadata tests the consistency boundary only.
        r = self.complete()
        records = [e for e in r['events'] if e['event']=='inference']
        for event in records:
            event['provenance'].update(adapter='codex',outcome='completed',includedCheck=True,tools=False,
                                       ephemeral=True,structured=True,auth='chatgpt',outputDigest=event['response'])
        restored = graph.loads(graph.encode(r))
        self.assertEqual(packet.evidence(restored),packet.evidence(r))
        records[1]['provenance']['outputDigest']='0'*64
        with self.assertRaisesRegex(ValueError,'output digest'):
            packet.evidence(r)

    def test_reused_provenance(self):
        r = self.complete()
        calls = [e for e in r['events'] if e['event']=='inference']
        calls[1]['provenance'] = calls[0]['provenance']
        with self.assertRaisesRegex(ValueError, 'Duplicate inference'):
            packet.evidence(r)

    def with_report(self, revisions=0):
        self.e.advance(self.rid,True)
        self.e.action(self.rid,'resume')
        initial=self.e.advance(self.rid,True)
        self.e.attach(self.rid,'review',initial['states']['agent']['version'],'Independent observations')
        self.e.action(self.rid,'resume')
        return self.complete(revisions)

    def test_recovery_cannot_authorize_a_report(self):
        r=self.with_report()
        events=r['events']
        i=next(i for i,e in enumerate(events) if e['event']=='report')
        self.assertEqual(events[i-1]['event'],'settled')
        events[i-1]['event']='recovered'
        with self.assertRaisesRegex(ValueError,'Recovery'):
            audit.trace(r,engine._Plan(self.g))

    def test_report_requires_pause_and_existing_artifact(self):
        original=self.with_report()
        for event in ('created','resume'):
            with self.subTest(after=event):
                r=copy.deepcopy(original)
                events=r['events']
                report=next(e for e in events if e['event']=='report')
                events.remove(report)
                events.insert(1+max(i for i,e in enumerate(events) if e['event']==event),report)
                for i,e in enumerate(events,1):
                    e['seq']=i
                with self.assertRaisesRegex(ValueError,'external evidence'):
                    audit.trace(r,engine._Plan(self.g))

    def test_superseded_external_evidence_still_requires_attachment(self):
        r=self.with_report(1)
        events=r['events']
        events.remove(next(e for e in events if e['event']=='report'))
        for i,e in enumerate(events,1):
            e['seq']=i
            if e['event']=='assessed':
                e['assessment'].pop('reportDigest',None)
            if e['event']=='invalidated':
                for item in e['previous'].get('reviews',[]):
                    item.pop('reportDigest',None)
        with self.assertRaisesRegex(ValueError,'superseded|external evidence'):
            audit.trace(r,engine._Plan(self.g))

    def test_omitted_report_rejected(self):
        self.e.advance(self.rid, True)
        self.e.action(self.rid, 'resume')
        r = self.e.advance(self.rid, True)
        self.e.attach(self.rid, 'review', r['states']['agent']['version'], 'Evidence to consider')
        self.e.action(self.rid, 'resume')
        done = self.complete()
        done['states']['review'].pop('report')
        with self.assertRaises(ValueError):
            packet.evidence(done)

    def test_recalculated_output_still_requires_original_candidate(self):
        for last in ('review','decision','script','source'):
            with self.subTest(last=last):
                g=copy.deepcopy(self.g)
                if last=='script':
                    g=examples.library()[0]
                    inputs={'title':'Title'}
                    key='card'
                else:
                    ix=next(i for i,n in enumerate(g['nodes']) if n['id']==last)
                    g['nodes']=g['nodes'][:ix+1]
                    g['edges']=g['edges'][:ix]
                    inputs={'source':{'data':True}}
                    key=last
                rid=self.e.create(g,inputs,graph.effects(g))
                done=self.e.advance(rid)
                if last=='decision':
                    self.e.action(rid,'approve','decision',done['states']['decision']['token'])
                    done=self.e.advance(rid)
                audit.trace(done,engine._Plan(g))
                state=done['states'][key]
                state['output']='replacement' if last=='script' else {'first':'replacement','second':'unrelated'}
                state['version']=graph.digest([rid,key,state['attempts'],state['versions'],state['output']])
                for event in done['events']:
                    if event['node']==key and event['event'] in ('completed','approve'):
                        event['version']=state['version']
                with self.assertRaisesRegex(ValueError,'Replay|candidate'):
                    audit.trace(done,engine._Plan(g))

    def test_report_after_failed_assessment_is_too_late(self):
        self.e.advance(self.rid,True)
        self.e.action(self.rid,'resume')
        initial=self.e.advance(self.rid,True)
        self.e.attach(self.rid,'review',initial['states']['agent']['version'],'Independent observations')
        self.e.action(self.rid,'resume')
        def fail_once(prompt,schema,cancel):
            self.e.invoke=self.infer
            raise RuntimeError('simulated failure')
        self.e.invoke=fail_once
        hold=self.e.advance(self.rid)
        self.e.action(self.rid,'retry','review',hold['states']['review']['token'],'Considered duplicate')
        r=self.complete()
        events=r['events']
        attached=next(e for e in events if e['event']=='report')
        events.remove(attached)
        events.insert(next(i for i,e in enumerate(events) if e['event']=='retry'),attached)
        for i,e in enumerate(events,1):
            e['seq']=i
        with self.assertRaisesRegex(ValueError,'external evidence'):
            audit.trace(r,engine._Plan(self.g))

    def test_lost_approval_rejected_before_export(self):
        done = self.complete()
        approval = next(e for e in done['events'] if e['event']=='approve')
        approval['version'] = graph.digest('wrong')
        with self.assertRaises(ValueError):
            packet.evidence(done)

    def test_superseded_retry_and_gate_history(self):
        self.g['nodes'][3]['config']['expiresAfter'] = 10
        self.rid = self.e.create(self.g, {'source':{}}, ['inference'])
        with patch.object(self.e, 'invoke', side_effect=RuntimeError()):
            held = self.e.advance(self.rid)
        self.e.action(self.rid, 'retry', 'agent', held['states']['agent']['token'], 'Acknowledged')
        with patch('engine.time.time', return_value=100):
            run = self.complete(2)
        for node, field, value in [('agent', 'retries', 0), ('agent', 'retries', True),
                                   ('agent', 'revisions', 1), ('agent', 'revisions', False),
                                   ('decision', 'expiresAt', 111), ('decision', 'target', 'review'),
                                   ('decision', 'time', 110)]:
            with self.subTest(node=node, field=field):
                changed = copy.deepcopy(run)
                event = next(e for e in changed['events'] if e['node'] == node and
                             e['event'] == ('revise' if field == 'time' else 'invalidated'))
                record = event if field in ('target', 'time') else event['previous']
                record[field] = value
                with self.assertRaises(ValueError):
                    packet.evidence(changed)

    def test_review_revision_and_retry(self):
        attempt = 0
        def retry_then_fail(prompt, schema, cancel):
            nonlocal attempt
            attempt += 1
            if attempt == 1:
                raise RuntimeError()
            result, meta = self.infer(prompt,schema,cancel)
            if attempt == 3:
                result['pass'] = False
            return result,meta
        self.e.invoke = retry_then_fail
        early = self.e.advance(self.rid)
        self.e.action(self.rid,'retry','agent',early['states']['agent']['token'],'Acknowledged')
        bad = self.e.advance(self.rid)
        self.assertTrue(bad['states']['review']['denied'])
        self.e.action(self.rid,'revise','review',bad['states']['review']['token'],'Fix this.')
        done=self.complete()
        next(e for e in done['events'] if e['event']=='retry')['note']=' '
        with self.assertRaisesRegex(ValueError,'acknowledgment'):
            packet.evidence(done)

    def test_pause_rejects_unrelated_node(self):
        with self.assertRaisesRegex(ValueError,'run-level'):
            self.e.action(self.rid, 'pause', 'agent')
        self.assertEqual(len(self.e.read(self.rid)['events']),1)

    def test_acceptance_at_deadline_records_same_clock_sample(self):
        self.g['nodes'][3]['config']['expiresAfter'] = 10
        self.rid = self.e.create(self.g, {'source':{}},['inference'])
        with patch('engine.time.time',return_value=100):
            r = self.e.advance(self.rid)
        times = iter([109.9,110.1,110.2])
        with patch('engine.time.time',side_effect=lambda:next(times,111)):
            state=self.e.action(self.rid,'approve','decision',r['states']['decision']['token'])
        self.assertEqual(state['events'][-1]['time'],109.9)
        packet.evidence(self.e.advance(self.rid))

    def test_parent_change_retires_dependent_notes(self):
        n=examples.node
        g=examples.cycle('Revision',[
            n('raw','Input','input',0),
            n('first','First','agent',1,out='object',prompt='First',fields=['first','second']),
            n('next','Second','agent',2,out='object',prompt='Second',fields=['first','second']),
            n('gate','Decide','human',3,out='object',prompt='Check',target='next'),
            n('other','Decide again','human',4,out='object',prompt='Check upstream',target='first')
        ],[('raw','first'),('first','next'),('next','gate'),('gate','other')])
        rid = self.e.create(g, {'raw':'example'},['inference'])
        def act(what, node, note):
            r=self.e.advance(rid)
            self.e.action(rid,what,node,r['states'][node]['token'],note)
        act('revise','gate','Earlier feedback')
        act('approve','gate','Local test')
        act('revise','other','Changed source')
        r=self.e.read(rid)
        self.assertNotIn('feedback',r['states']['next'])
        self.assertIn('Earlier feedback',str(r['events']))
        act('approve','gate','New review')
        act('approve','other','Done')
        packet.evidence(self.e.advance(rid))

    def test_revision_uses_the_last_waiting_deadline(self):
        self.g['nodes'][3]['config']['expiresAfter'] = 10
        self.rid = self.e.create(self.g, {'source': {}}, ['inference'])
        with patch('engine.time.time', return_value=100):
            run = self.e.advance(self.rid)
        with patch('engine.time.time', return_value=110):
            self.e.action(self.rid, 'refresh', 'decision', run['states']['decision']['token'])
        with patch('engine.time.time', return_value=119):
            run = self.complete(1)
        for event, field, value in [('revise', 'time', 120), ('refresh', 'expiresAt', 121),
                                    ('refresh', 'expiresAt', 119.5)]:
            with self.subTest(event=event):
                changed = copy.deepcopy(run)
                next(e for e in changed['events'] if e['event'] == event)[field] = value
                with self.assertRaisesRegex(ValueError, 'deadline'):
                    packet.evidence(changed)
        packet.evidence(run)

    def test_deadline_must_match_the_gate_configuration(self):
        self.g['nodes'][3]['config']['expiresAfter'] = 10
        self.rid = self.e.create(self.g, {'source': {}}, ['inference'])
        with patch('engine.time.time', return_value=100):
            run = self.complete()
        for deadline in (None, 111):
            with self.subTest(deadline=deadline):
                changed = copy.deepcopy(run)
                for event in changed['events']:
                    if event['event'] in ('waiting', 'approve'):
                        event['expiresAt'] = deadline
                changed['states']['decision']['expiresAt'] = deadline
                with self.assertRaisesRegex(ValueError, 'deadline'):
                    packet.evidence(changed)

    def test_expired_then_refreshed(self):
        gate = self.g['nodes'][3]
        gate['config']['expiresAfter'] = 1
        self.rid = self.e.create(self.g, {'source':{}},['inference'])
        with patch('engine.time.time',return_value=10):
            r = self.e.advance(self.rid)
        with patch('engine.time.time',return_value=12):
            self.e.action(self.rid,'refresh','decision',r['states']['decision']['token'])
            self.complete()

    def test_two_studios_publish_same_graph(self):
        windows = [app.Studio(self.root/'workspace') for _ in range(2)]
        for w in windows:
            self.addCleanup(w.stop)
        with ThreadPoolExecutor(4) as pool:
            futures = [pool.submit(windows[i%2].request,'save',dict(graph=self.g)) for i in range(18)]
            self.assertTrue(all(f.result()['digest'] == graph.digest(self.g) for f in futures))
        self.assertEqual([p.read_bytes() for p in windows[0].library.iterdir()], [graph.encode(self.g)])

    def test_close_and_admission_are_serialized(self):
        import threading
        window=app.Studio(self.root/'app')
        entered, release=threading.Event(),threading.Event()
        create=window.engine.create_once
        def block(*args,**kwargs):
            result=create(*args,**kwargs)
            entered.set()
            self.assertTrue(release.wait(5))
            return result
        window.engine.create_once=block
        g=examples.library()[0]
        with ThreadPoolExecutor(2) as pool:
            work=pool.submit(window.request,'start',dict(graph=g,inputs={'title':'Small'},grants=[]))
            self.assertTrue(entered.wait(5))
            close=pool.submit(window.stop)
            release.set()
            rid=work.result(timeout=5)['id']
            close.result(timeout=5)
        self.assertIn(window.engine.read(rid)['status'],('completed','paused'))
        with self.assertRaisesRegex(ValueError,'closing'):
            window.request('start',dict(graph=g,inputs={'title':'Later'},grants=[]))
        self.assertEqual(len(list(window.runs.glob('*.json'))),1)

    def test_ambiguous_rename(self):
        g = examples.cycle('Example',[examples.node('graph','Input','input',0)],[])
        with self.assertRaises(ValueError):
            builder.local(g,',')
        with self.assertRaisesRegex(ValueError,'Ambiguous'):
            builder.local(g,'rename graph to Heading')
        self.assertEqual(builder.local(g,'rename node graph to Heading')['graph']['nodes'][0]['label'],'Heading')
        self.assertEqual(builder.local(g,'rename this workflow to Heading')['graph']['name'],'Heading')


if __name__ == '__main__':
    unittest.main()
