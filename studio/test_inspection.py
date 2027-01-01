import tempfile
import unittest
from pathlib import Path

import app
import examples
import graph
import inspection
import packet


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.calls = []

        def fake(prompt, schema, cancel):
            self.calls.append(prompt)
            if 'pass' in schema['properties']:
                return dict(evidence='Result', feedback='Quoted title', **{'pass': True}), {'synthetic': True}
            return {'title': 'Result'}, {'synthetic': True}

        self.studio = app.Studio(Path(self.folder.name), fake)
        self.addCleanup(self.studio.pool.shutdown)
        n = examples.node
        self.g = examples.cycle('Private packet', [
            n('inbox', 'Inbox', 'input', 0, out='object'),
            n('title', 'Title', 'agent', 1, out='object', prompt='Title', fields=['title']),
            n('audit', 'Assess', 'review', 2, out='object', criteria=['Check title'], target='title'),
            n('zip', 'Freeze', 'script', 3, out='object', op='bundle', arg=''),
            n('gate', 'Consider', 'human', 4, out='object', prompt='Review', target='title')
        ], [('inbox','title'), ('title','audit'), ('audit','zip'), ('zip','gate')])

    def test_constraints_before_submission(self):
        plan = self.studio.request('validate', {'graph': self.g})['plan']
        self.assertEqual([v['node'] for v in plan['calls']], ['title','audit'])
        self.assertEqual(plan['turns'], 2)
        for text in ['{"a":0,"a":1}', '{"b":9007199254740993}', '1', 'true', '{"x":[1e999]}']:
            with self.assertRaises(ValueError):
                self.studio.request('start', dict(graph=self.g, rawInputs={'inbox': text}, grants=['inference']))
        self.assertEqual([], self.calls)
        self.assertEqual([], list(self.studio.runs.iterdir()))
        self.assertEqual({'inbox': {'a': 1}}, inspection.parse_inputs(self.g, {'inbox': '{"a":1}'}))

    def test_positional_feedback_only_for_the_reviewed_value(self):
        n = examples.node
        g = examples.cycle('Same candidate', [
            n('brief', 'Brief', 'input', 0),
            n('title', 'Title', 'agent', 1, out='object', prompt='Title', fields=['title']),
            n('gate', 'Consider', 'human', 2, out='object', prompt='Review', target='title')
        ], [('brief','title'), ('title','gate')])
        e = self.studio.engine
        rid = e.create(g, {'brief': 'Example'}, ['inference'])
        gate = e.advance(rid)['states']['gate']
        view = self.studio.request('decision', dict(id=rid, node='gate', token=gate['token']))
        self.assertTrue(view['targetIsCandidate'])
        self.assertEqual(view['targetLabel'], 'Title')
        self.assertEqual(view['target'], 'title')

    def test_read_exact_candidate(self):
        e = self.studio.engine
        rid = e.create(self.g, {'inbox': {}}, ['inference'])
        waiting = e.advance(rid)
        target = waiting['states']['gate']
        args = dict(id=rid,node='gate',token=target['token'])
        result = self.studio.request('decision', args)
        self.assertEqual(len(result['checks']), 1)
        self.assertEqual(result['originals'][0]['key'],'inbox')
        self.assertIsNone(result['previous'])
        self.assertEqual(result['originals'][0]['digest'],graph.digest({}))
        self.assertEqual(result['digest'], graph.digest(target['candidate']))
        self.assertEqual(result['bundles'][0]['sha256'], target['candidate']['sha256'])
        self.assertEqual(result['target'], 'title')
        self.assertFalse(result['targetIsCandidate'])
        for op in ('bundle','evidence'):
            with self.assertRaises(ValueError):
                self.studio.request(op, dict(args, bundle='zip'))
        with self.assertRaises(ValueError):
            self.studio.request('bundle', dict(args, bundle='other', confirmPrivate=True))
        body = self.studio.request('bundle', dict(args, bundle='zip', confirmPrivate=True))
        self.assertEqual(body['sha256'],packet.sha(packet.bundle({'audit': {'title':'Result'}})[1]))
        self.assertEqual(2, len(self.calls))
        e.action(rid,'revise','gate',target['token'],'Check again')
        new=e.advance(rid)
        updated=inspection.decision(new,'gate',new['states']['gate']['token'])
        self.assertEqual(updated['previous']['value'],result['candidate'])
        self.assertEqual(updated['previous']['digest'],result['digest'])
        self.assertEqual(updated['previous']['versions'], result['versions'])
        self.assertEqual(updated['previous']['occurrence'], result['occurrence'])
        self.assertGreater(updated['occurrence'], result['occurrence'])
        self.assertEqual(updated['previous']['note'],'Check again')
        self.assertEqual(updated['originals'],result['originals'])
        new['inputs']['inbox']={'other': True}
        with self.assertRaisesRegex(ValueError, 'Original input changed'):
            inspection.decision(new,'gate',new['states']['gate']['token'])
        with self.assertRaisesRegex(ValueError, 'Decision has changed'):
            self.studio.request('decision', args)
        target['candidate'] = {'text': 'different'}
        with self.assertRaises(ValueError):
            inspection.decision(waiting, 'gate', target['token'])

    def test_private_download_rechecks_later_assessments(self):
        # The dependency order is independent of the node list order.
        self.g['nodes'][2],self.g['nodes'][3] = self.g['nodes'][3],self.g['nodes'][2]
        e = self.studio.engine
        rid = e.create(self.g, {'inbox': {}}, ['inference'])
        waiting = e.advance(rid)
        token = waiting['states']['gate']['token']
        self.assertTrue(inspection.decision(waiting,'gate',token,'zip')['data'])
        waiting['states']['audit']['reviews'][0]['version'] = '0'*64
        for download in (None,'zip'):
            with self.assertRaisesRegex(ValueError,'stale assessment'):
                inspection.decision(waiting,'gate',token,download)

    def test_standard_revision_limit_requires_explicit_consent(self):
        import engine
        e = self.studio.engine
        rid = e.create(self.g, {'inbox':{}}, ['inference'])
        for i in range(engine.MAX_REVISIONS+1):
            waiting = e.advance(rid)
            token = waiting['states']['gate']['token']
            can_revise = inspection.decision(waiting,'gate',token)['canRevise']
            self.assertEqual(can_revise,i<engine.MAX_REVISIONS)
            if can_revise:
                e.action(rid,'revise','gate',token,'Check again')

    def test_extra_revision_is_one_decision_only_and_preserves_attempts(self):
        import copy
        from unittest.mock import patch
        e = self.studio.engine
        rid = e.create(self.g, {'inbox': {}}, ['inference'], call_limit=8)
        previous = '0' * 64
        for count in range(4):
            run = e.advance(rid)
            token = run['states']['gate']['token']
            data = dict(id=rid, command='revise', node='gate', token=token, note='Try again')
            view = inspection.decision(run, 'gate', token)
            if count < 2:
                self.assertNotIn('extraRevision', view)
                e.action(rid, 'revise', 'gate', token, data['note'])
                continue
            self.assertEqual(view['revisionCount'], count)
            self.assertNotEqual(previous, view['extraRevision'])
            for invalid in (data, dict(data, extraRevision=previous), dict(data, extraRevision=True)):
                with self.assertRaises(ValueError):
                    self.studio.request('action', invalid, local_log=True)
            previous = view['extraRevision']
            data.update(extraRevision=previous)
            with self.assertRaises(ValueError):
                self.studio.request('action', data)
            with patch.object(self.studio, 'schedule') as schedule:
                self.studio.request('action', data, local_log=True)
                with self.assertRaises(ValueError):
                    self.studio.request('action', data, local_log=True)
                schedule.assert_called_once()
            fresh = e.peek(rid)
            self.assertEqual(fresh['callBudget'], run['callBudget'])
            self.assertEqual(fresh['grants'], run['grants'])
            self.assertEqual(fresh['events'][-1]['extraRevision'], previous)
        limited = e.advance(rid)
        self.assertEqual(limited['status'], 'limited')
        self.assertEqual(len(self.calls), 8)
        self.assertEqual(limited['callBudget'], dict(initial=8, maximum=8, used=8))

        e.action(rid, 'extend', token=limited['callHold']['token'], add=2)
        waiting = e.advance(rid)
        e.action(rid, 'approve', 'gate', waiting['states']['gate']['token'])
        done = e.advance(rid)
        packet.evidence(done)
        for altered in (None, 'f' * 64):
            changed = copy.deepcopy(done)
            event = next(ev for ev in changed['events'] if 'extraRevision' in ev)
            if altered is None:
                del event['extraRevision']
            else:
                event['extraRevision'] = altered
            with self.assertRaisesRegex(ValueError, 'Revision budget|Extra revision'):
                packet.evidence(changed)

    def test_recheck_source_bytes_against_independent_pin(self):
        import copy
        import json
        import intake
        root = Path(self.folder.name)
        originals = root/'corpus'
        originals.mkdir()
        (originals/'one.md').write_bytes(b'First\n\nMiddle\n\nLast\n')
        inventory = root/'manifest'
        inventory.write_text(json.dumps(intake.scan(originals)[0]))
        pin = intake.sha(inventory.read_bytes())
        request = intake.prepare(originals, inventory, pin, 'Compare the supplied notes')
        self.assertTrue(request['control']['retainedLastLine'])
        self.assertTrue(request['control']['rejected'])
        check = examples.node('proof', 'Originals', 'check', 1, out='object', op='sources', arg=pin)
        self.assertEqual(graph.compute(check, {'request': request}), request)
        for change in ('missing', 'additional', 'edited', 'ledger'):
            stale = copy.deepcopy(request)
            if change == 'missing':
                stale['units'] = []
            elif change == 'additional':
                stale['units'] *= 2
            elif change == 'edited':
                stale['units'][0]['text'] = 'First\n\nLast\n'
            else:
                stale['inventoryText'] += ' '
                stale['inventorySHA'] = intake.sha(stale['inventoryText'].encode())
            with self.assertRaises(ValueError):
                graph.compute(check, {'request': stale})

    def test_occurrence_and_concurrent_redelivery(self):
        from concurrent.futures import ThreadPoolExecutor
        e = self.studio.engine
        occurrence = '1'*32
        def submit():
            return e.create_once(self.g, {'inbox': {}}, ['inference'], occurrence)
        with ThreadPoolExecutor(4) as pool:
            outcomes = [pool.submit(submit) for _ in range(8)]
        self.assertEqual(sum(f.result()[1] for f in outcomes), 1)
        with self.assertRaisesRegex(ValueError,'occurrence conflicts'):
            e.create_once(self.g, {'inbox': {'changed': True}}, ['inference'], occurrence)
        e.advance(occurrence)
        self.assertEqual(submit(), (occurrence,False))
        self.assertEqual(len(self.calls),2)

    def test_expired_approval_and_selective_decision_context(self):
        from unittest.mock import patch
        e = self.studio.engine
        n = examples.node
        g = examples.cycle('Time limit', [
            n('source','Start','input',0), n('gate','Permit','human',1,prompt='Private comparison only',expiresAfter=600),
            n('next','Compare','agent',2,out='object',prompt='Answer',fields=['title']),
            n('review','Assess','review',3,out='object',criteria=['Check'],target='next')
        ], [('source','gate'),('gate','next'),('next','review')])
        rid = e.create(g, {'source': 'May'}, ['inference'])
        wait = e.advance(rid)['states']['gate']
        with patch('engine.time.time', return_value=wait['expiresAt'] + 10):
            before = e.peek(rid)
            for command in ('approve','reject','revise'):
                with self.assertRaisesRegex(ValueError, 'expired'):
                    e.action(rid, command, 'gate', wait['token'])
                self.assertEqual(before,e.peek(rid))
            updated = e.action(rid, 'refresh', 'gate', wait['token'])
            with self.assertRaisesRegex(ValueError, 'stale'):
                e.action(rid, 'approve', 'gate', wait['token'])
            e.action(rid, 'approve', 'gate', updated['states']['gate']['token'], 'Private note stays here')
        self.assertEqual(e.advance(rid)['status'],'completed')
        self.assertEqual(len(self.calls),2)
        for prompt in self.calls:
            self.assertIn('upstreamDecisions',prompt)
            self.assertIn('Private comparison only',prompt)
            self.assertNotIn('Private note stays here',prompt)
        g['nodes'][1]['config']['expiresAfter'] = True
        with self.assertRaises(ValueError):
            graph.validate(g)

    def test_builder_cannot_start_after_close(self):
        self.studio.stop()
        with self.assertRaisesRegex(ValueError,'closing'):
            self.studio.request('build',dict(graph=self.g,intent='Rename this graph',mode='codex'))
        self.assertFalse(self.calls)

    def test_indirect_inference_consumers(self):
        n=examples.node
        g=examples.cycle('Forward', [
            n('first','Input','input',0),n('gate','Allow','human',1,prompt='Use in the next steps'),
            n('trim','Trim','script',2,op='trim',arg=''),
            n('next','Next','agent',3,out='object',prompt='Read',fields=['reply'])
        ], [('first','gate'),('gate','trim'),('trim','next')])
        e=self.studio.engine
        rid=e.create(g,{'first':'Example'},['inference'])
        waiting=e.advance(rid)
        result=inspection.decision(waiting,'gate',waiting['states']['gate']['token'])
        self.assertEqual([n['node'] for n in result['downstream']],['trim'])
        self.assertEqual([n['node'] for n in result['possibleCalls']],['next'])

    def test_native_prompt_requires_explicit_answer(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        for code, reply, ok in [(0,b'TRIAL\n',75),(0,b'TRIAL45\n',45),(1,b'TRIAL45\n',None),
                                (1,b'TRIAL\n',None),(0,b'trial\n',None),(0,b'',None),(0,b'TRIAL0\n',None)]:
            with patch.object(app.subprocess,'run',return_value=SimpleNamespace(returncode=code,stdout=reply)):
                self.assertEqual(app.confirm_native_trial(),ok)

    def test_builder_errors_distinguish_preflight_and_dispatch(self):
        for attempted in (True,False):
            problem = app.codex_adapter.AdapterError('timeout',attempted)
            report = app.adapter_failure(problem)
            self.assertIs(report['attempted'],attempted)
            self.assertEqual('may have started' in report['error'],attempted)

    def test_stopped_builder_reports_hold_without_guessing_attempt(self):
        route = app.codex_adapter.GuardedTrial()
        for attempted in (True, False):
            problem = app.codex_adapter.AdapterError('service_policy', attempted)
            report = app.adapter_failure(problem)
            self.assertEqual('may have started' in report['error'], attempted)
            self.assertNotIn('retrying', report['error'])
        issue = app.codex_adapter.AdapterError('service_error', True)
        self.assertFalse(app.adapter_failure(issue, route).get('providerHold'))
        route.stopped = True
        report = app.adapter_failure(issue, route)
        self.assertEqual(report['providerHold'], 'trial_stopped')
        self.assertEqual(report['code'], 'service_error')
        self.assertIs(report['attempted'], True)

    def test_a_new_trial_cannot_verify_a_previous_turn_by_echoing_its_reference(self):
        from unittest.mock import patch
        storage = app.trial_state
        with patch.object(storage, 'STORE', Path(self.folder.name)/'trial'):
            self.assertTrue(app.trial_start_allowed())
            self.assertFalse(storage.STORE.exists())
            with storage.locked() as ledger:
                ledger.begin()
                first = ledger.pending()
            with patch.object(app.subprocess, 'run') as dialog, patch('builtins.input') as ask:
                self.assertFalse(app.trial_start_allowed())
                dialog.assert_not_called()
                ask.assert_not_called()
            self.assertEqual(first, storage.inspect_pending())
            self.assertEqual(self.calls, [])

    def test_close_surfaces_unreadable_or_unwritten_checkpoint(self):
        from unittest.mock import patch
        rid=self.studio.engine.create(self.g, {'inbox': {}}, ['inference'])
        self.studio.active[rid]=1
        with patch.object(self.studio.engine,'read',side_effect=OSError('unavailable')):
            with self.assertRaisesRegex(RuntimeError,'journal checkpoint'):
                self.studio.stop()
        with patch.object(self.studio.engine,'action',side_effect=OSError('write failed')):
            with self.assertRaisesRegex(RuntimeError,'safe stop'):
                self.studio.stop()
        self.assertEqual(self.studio.engine.read(rid)['status'],'ready')
        self.assertFalse(self.calls)

    def test_close_checkpoints_only_owned_work(self):
        import threading
        stop = threading.Event()
        entered = threading.Event()
        def wait(prompt, schema, cancel):
            entered.set()
            if not stop.wait(timeout=5):
                raise RuntimeError('worker timeout')
            return {'title':'Result'}, {'synthetic':True}
        self.studio.engine.invoke = wait
        idle = self.studio.engine.create(self.g, {'inbox': {}}, ['inference'])
        busy = self.studio.request('start',dict(graph=self.g, inputs={'inbox':{}},grants=['inference']))['id']
        self.assertTrue(entered.wait(3))
        timer = threading.Timer(.2,stop.set)
        timer.start()
        self.studio.stop()
        timer.join()
        snapshot=self.studio.engine.read(busy)
        self.assertEqual(snapshot['status'],'paused')
        self.assertEqual(snapshot['states']['title']['status'],'completed')
        self.assertEqual(snapshot['states']['audit']['attempts'],0)
        self.assertEqual(self.studio.engine.read(idle)['status'],'ready')

    def test_bound_report(self):
        e = self.studio.engine
        rid = e.create(self.g, {'inbox':{}}, ['inference'])
        e.advance(rid,step=True)
        e.action(rid,'resume')
        paused=e.advance(rid,step=True)
        version = paused['states']['title']['version']
        with self.assertRaisesRegex(ValueError,'stale'):
            e.attach(rid,'audit','0'*64,'Irrelevant')
        e.attach(rid,'audit',version,'Explicit external observation')
        with self.assertRaisesRegex(ValueError,'precede'):
            e.attach(rid,'audit',version,'Substitution')
        e.action(rid,'resume')
        waiting=e.advance(rid)
        self.assertIn('Explicit external observation',self.calls[-1])
        e.action(rid,'approve','gate',waiting['states']['gate']['token'])
        done=e.advance(rid)
        packet.evidence(done)
        done['states']['audit']['report']['text']='Substitution'
        with self.assertRaises(ValueError):
            packet.evidence(done)
