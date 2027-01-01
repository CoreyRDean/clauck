"""Corrections preserve prior work without a live provider or any personal state."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import audit
import engine
import examples
import graph
import inspection
import packet
from ref_tools import Reader
import run_repair


def payload(info, **extra):
    data = {k: info[k] for k in ('id', 'node', 'expected', 'snapshot', 'version')}
    data.update(mode='revise', extra=info['extra'], confirmed=True, note='', raw='', proof='', query='')
    data.update(extra)
    return data


class Repair(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name)
        self.calls = []
        self.fail_review = True
        self.host = app.Studio(self.home, self.invoke)
        self.addCleanup(self.host.stop)
        self.runtime = self.host.engine
        schedule = patch.object(self.host, 'schedule')
        self.schedule = schedule.start()
        self.addCleanup(schedule.stop)

    def invoke(self, prompt, schema, cancel, **extra):
        self.calls.append(json.loads(prompt.splitlines()[-1]))
        if 'pass' in schema['properties']:
            ok = self.calls[-1]['criterion'] != 'Check two' or not self.fail_review
            result = {'pass': ok, 'evidence': 'Mint', 'feedback': 'Good.' if ok else 'Show a source.'}
        else:
            result = {'card': 'Mint ' + str(len(self.calls))}
        return result, {'synthetic': True, 'callDigest':graph.digest(len(self.calls))}

    def setup_run(self, *, budget=20, nested=False, reference=None, access=None):
        n = examples.node
        g = examples.cycle('Notes', [
            n('inbox', 'Source', 'input', 0),
            n('draft', 'Write', 'agent', 1, out='object', fields=['card'],prompt='Draft'),
            n('judge', 'Check', 'review', 2, out='object', target='draft',criteria=['Check one', 'Check two'])
        ], [('inbox','draft'),('draft','judge')])
        if access is not None:
            g['nodes'][1]['config']['access'] = access
        if nested:
            pin = graph.digest(g)
            parent = examples.cycle('Whole', [
                n('source','Plant','input',0), n('independent','Different lane','script',1,450,op='upper',arg=''),
                n('stage','Notes','cycle',1,out='object',pin=pin),
                n('result','Result','script',2,op='field',arg='card')
            ], [('source','stage'), ('source','independent'), ('stage','result')],[g])
            g = parent
        self.key, _ = self.runtime.create_once(g, {'source' if nested else 'inbox':'Mint'}, ['inference'],
                                               'a'*32, call_limit=budget, reference=reference)
        if access is not None:
            ticket = self.host.request('agent-review', dict(id=self.key), local_log=True)['ticket']
            self.host.request('agent-reconnect', dict(id=self.key, accessConsent=dict(
                ticket=ticket, confirmed=True)), local_log=True)
            self.runtime.agent_grant = self.host.agent_grants[self.key]
        result = self.runtime.advance(self.key)
        self.assertEqual(result['status'],'failed')
        return result

    def preview(self, run=None, key='judge'):
        if run is None: run = self.runtime.peek(self.key)
        return self.host.request('repair-preview',dict(id=self.key, node=key, expected=run['events'][-1]['seq']),local_log=True)

    def apply(self, data):
        return self.host.request('repair-apply', data, local_log=True)

    def run_until_limit(self):
        run = self.setup_run()
        for _ in range(2):
            self.runtime.action(self.key,'revise','judge',run['states']['judge']['token'],'Work on it.')
            run = self.runtime.advance(self.key)
        return run

    def test_author_tools_can_change_without_a_new_run_event(self):
        run = self.setup_run()
        info = self.preview()
        data = payload(info, workRevision=None)
        def save(expected):
            choices = dict(policy=dict(web=True,files=False,calls=7,kib=8),terms=['Street trees'],
                           confirmed=True)
            return self.host.request('work-tools',dict(id=self.key, seq=info['expected'],
                                     workTools=choices, expected=expected),local_log=True)['revision']
        first = save(None)
        self.assertIsNotNone(first)
        with self.assertRaisesRegex(ValueError, 'Agent tools changed'):
            self.host.request('repair-measure', data, local_log=True)
        data['workRevision'] = first
        self.host.request('repair-measure', data, local_log=True)
        second = save(first)
        self.assertNotEqual(first, second)
        with self.assertRaisesRegex(ValueError, 'Agent tools changed'):
            self.apply(data)
        self.schedule.assert_not_called()
        self.assertEqual(run, self.runtime.peek(self.key))
        self.apply(dict(data, workRevision=second))
        self.assertEqual(self.schedule.call_count, 1)
        self.assertNotIn(second, json.dumps(self.runtime.peek(self.key)))

    def test_operator_exception_keeps_failures_and_author_without_spending_another_turn(self):
        run = self.setup_run(nested=True)
        info = self.preview(key='stage/judge')
        self.assertEqual(info['exception']['failed'], [2])
        data = payload(info, mode='exception', extra=False, exception=info['exception'])
        for change in [dict(extra=True),dict(confirmed=False),dict(exception=None),
                       dict(exception=dict(info['exception'],failed=[1])),
                       dict(repeatConfirmed=True),dict(raw='{}'),dict(mode='revise'),dict(note='Send it')]:
            with self.assertRaises(ValueError):
                self.apply(dict(data,**change))
        with self.assertRaises(ValueError):
            self.host.request('repair-apply',data)
        self.assertEqual(self.runtime.peek(self.key), run)
        self.apply(data)
        with self.assertRaises(ValueError):
            self.apply(data)
        self.assertEqual(self.schedule.call_count, 1)
        final = self.runtime.advance(self.key)
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['callBudget'], run['callBudget'])
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(final['states']['result']['output'], 'Mint 1')
        self.assertEqual(final['states']['stage/draft'], run['states']['stage/draft'])
        review = final['states']['stage/judge']
        self.assertEqual(review['reviews'], run['states']['stage/judge']['reviews'])
        self.assertFalse(review['reviews'][1]['pass'])
        self.assertNotIn('token', review)
        raw = packet.evidence(final)
        self.assertEqual(graph.loads(packet.verify(raw, packet.sha(raw))['journal.json']), final)
        for bad in ('actor','graph','failed','binding','seq','pass','drop','orphan'):
            fake = deepcopy(final)
            state = fake['states']['stage/judge']
            event = next(e for e in fake['events'] if e['event']=='review-exception')
            if bad in ('actor','graph'): event[bad]='wrong'
            if bad=='failed': state['reviewException'][bad]=[1]
            if bad=='binding': event['decision'][bad]='f'*64
            if bad=='seq': state['reviewException'][bad]=False
            if bad=='pass': state['reviews'][1]['pass']=True
            if bad=='drop': del state['reviewException']
            if bad=='orphan': event['event']='settled'
            with self.assertRaises(ValueError, msg=bad): packet.evidence(fake)

    def test_keep_findings_at_terminal_review_never_schedules_another_call(self):
        run = self.run_until_limit()
        info = self.preview()
        data = payload(info, mode='exception', extra=False, exception=info['exception'])
        with patch.object(run_repair.provider_review, 'reason', return_value='prior_attempt'):
            with self.assertRaises(ValueError):
                self.apply(data)
        self.assertEqual(self.runtime.peek(self.key), run)
        self.apply(data)
        final = self.runtime.peek(self.key)
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(self.schedule.call_count, 0)
        self.assertEqual(final['states']['judge']['reviewException']['failed'], [2])
        self.assertEqual(final['callBudget'], run['callBudget'])
        packet.evidence(final)

    def test_operator_exception_is_visible_at_the_next_manual_decision(self):
        n = examples.node
        g = examples.cycle('Review and ask', [
            n('seed', 'Source', 'input', 0),
            n('draft', 'Write', 'agent', 1, out='object', fields=['card'],prompt='Draft'),
            n('judge', 'Check', 'review', 2, out='object', target='draft',criteria=['Check two']),
            n('person', 'Human', 'human', 3, out='object', prompt='Decide')
        ], [('seed','draft'),('draft','judge'),('judge','person')])
        self.key = self.runtime.create(g, {'seed':'Mint'}, ['inference'])
        self.runtime.advance(self.key)
        info=self.preview()
        self.apply(payload(info, mode='exception', exception=info['exception']))
        ready=self.runtime.advance(self.key)
        self.assertEqual(ready['status'],'waiting')
        token = ready['states']['person']['token']
        view = inspection.decision(ready,'person',token)
        self.assertTrue(view['checks'][0]['exception'])
        self.assertFalse(view['checks'][0]['pass'])
        self.runtime.action(self.key, 'approve', 'person', token, 'Acknowledged.')
        packet.evidence(self.runtime.advance(self.key))

    def test_specific_extra_revision_needs_current_approval_and_preserves_cap_and_feedback(self):
        run = self.run_until_limit()
        info = self.preview()
        self.assertEqual(info['repeated'],1)
        self.assertTrue(info['extra'])
        self.assertEqual(info['kept'],1)
        with self.assertRaisesRegex(ValueError,'limit reached'):
            self.runtime.action(self.key,'revise','judge',run['states']['judge']['token'],'Again')
        for bad in (dict(extra=False),dict(extra=1),dict(confirmed=False),dict(version='old'),dict(proof='forged')):
            with self.assertRaises(ValueError):self.apply(payload(info,repeatConfirmed=True,**bad))
        self.assertEqual(self.runtime.peek(self.key),run)
        self.apply(payload(info, repeatConfirmed=True))
        with self.assertRaises(ValueError):self.apply(payload(info, repeatConfirmed=True))
        self.assertEqual(self.schedule.call_count,1)
        self.fail_review = False
        final = self.runtime.advance(self.key)
        self.assertEqual(final['states']['inbox'],run['states']['inbox'])
        self.assertEqual(final['callBudget'],dict(initial=20,maximum=20,used=12))
        self.assertEqual(final['states']['draft']['revisions'],3)
        self.assertEqual(self.calls[-3]['feedback'][0]['findings'],[run['states']['judge']['reviews'][1]])
        self.assertEqual(len(self.calls[-3]['feedback']),1)
        self.assertEqual(self.calls[-3]['feedback'][0]['note'],'')
        self.assertEqual(self.calls[-3]['priorNotes'],['Work on it.']*2)
        self.verify(final)
        for change in ('extra','repair'):
            broken = deepcopy(final)
            event = next(e for e in broken['events'] if e.get('extra') is True)
            event[change] = False
            with self.assertRaises(ValueError):audit.trace(broken,engine._Plan(broken['graph']))

    def test_repeat_needs_explicit_boolean_or_new_material(self):
        original = self.run_until_limit()
        info = self.preview()
        self.assertEqual(info['previousFailed'], 3)
        self.assertIsNone(info['currentReads'])
        self.assertEqual(info['authorInstructions'], '')
        self.assertFalse(info['previousReceipt'])
        for options in [{}, {'note': '   '}, {'repeatConfirmed': True, 'pauseBeforeReview': True},
                        *[dict(repeatConfirmed=v) for v in (None, False, 1, 'true')]]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.apply(payload(info, **options))
        self.schedule.assert_not_called()
        self.assertEqual(original, self.runtime.peek(self.key))
        self.apply(payload(info, note='Use the supplied measurement.'))
        self.runtime.advance(self.key)
        self.assertEqual(self.preview()['previousFailed'], 4)
        previous = self.runtime.peek(self.key)
        prior = [e['previous'] for e in previous['events']
                 if e['event']=='invalidated' and e['node']=='judge']
        prior[-2]['reviews'][0]['pass'] = False  # A different failure did not fix Check two.
        self.assertEqual(run_repair._previous_failed(previous, 'judge'), 4)
        prior[-2]['reviews'][1]['pass'] = True
        self.assertEqual(run_repair._previous_failed(previous, 'judge'), 2)

    def test_pause_after_nested_edit_binds_report_before_review(self):
        original = self.setup_run(nested=True)
        info = self.preview(original, 'stage/judge')
        edit = dict(mode='edit', raw='{"card":"Mint with a measurement"}')
        for value in (1, 'true', None):
            with self.assertRaises(ValueError):
                self.apply(payload(info, pauseBeforeReview=value, **edit))
        self.assertEqual(original, self.runtime.peek(self.key))
        with patch('provider_review._read_account', side_effect=AssertionError('No account read')), \
             patch('codex_adapter._process', side_effect=AssertionError('No provider process')):
            result = self.apply(payload(info, pauseBeforeReview=True, **edit))
        self.assertTrue(result['paused'])
        self.schedule.assert_not_called()
        saved = self.runtime.peek(self.key)
        self.assertEqual(saved['status'], 'paused')
        self.assertEqual(saved['callBudget'], original['callBudget'])
        self.assertEqual(saved['states']['stage/judge']['status'], 'ready')
        details = inspection.trace(saved, engine._Plan(saved['graph']))
        self.assertTrue(details['stage/draft']['verified'])
        self.assertEqual(details['stage/judge']['eligible'], 'ready')
        with self.assertRaises(ValueError):
            self.runtime.attach(self.key, 'stage/judge', info['version'], 'Stale.')
        version = saved['states']['stage/draft']['version']
        attached = self.runtime.attach(self.key, 'stage/judge', version, 'Independent observation.')
        self.runtime.action(self.key, 'resume', expected=attached['events'][-1]['seq'])
        self.fail_review = False
        self.verify(self.runtime.advance(self.key))

    def test_reference_requests_and_reads_follow_exact_author_attempt(self):
        self.runtime.reader_factory = lambda *_: Reader({'S1/note.md': b'Mint'})
        def answer(prompt, schema, cancel, *, reader):
            if 'pass' in schema['properties'] or not self.calls:
                reader.call('list_sources', {})
                reader.call('search_sources', {'query':'Mint'})
                reader.call('read_source', {'id':'S1/absent.md'})
                reader.call('read_source', {'id':'S1/note.md'})
            value, meta = self.invoke(prompt, schema, cancel)
            return value, dict(meta, tools=True)
        self.runtime.invoke = answer
        run = self.setup_run(nested=True, reference='b'*64)
        info = self.preview(run, 'stage/judge')
        self.assertEqual(info['authorInstructions'], 'Draft')
        with self.assertRaises(ValueError):
            self.host.request('repair-preview', {k:info[k] for k in ('id', 'node', 'expected')})
        self.assertEqual((info['reads'], info['currentReads'], info['previousFailed']), (4, 1, 1))
        self.assertEqual(info['currentCoverage'], dict(documents=1, bytes=4, searches=1, passages=1))
        plan = engine._Plan(run['graph'])
        for kind, field, invalid in [('inference','response','0'*64), ('started','versions',{}),
                                     ('inference','evidence',None), ('reference','evidenceDigest','0'*64)]:
            damaged = deepcopy(run)
            next(e for e in damaged['events'] if e['node']=='stage/draft' and e['event']==kind)[field] = invalid
            with self.subTest(field=field):
                self.assertEqual(run_repair._reference_usage(damaged, plan, 'stage/draft'), (4, None))
        legacy = deepcopy(run)
        legacy['events'] = [e for e in legacy['events'] if e['event'] != 'reference']
        for event in legacy['events']:
            event.pop('referenceMode', None)
            if event['event'] == 'inference':
                event.update(engine.reference_record(legacy, event['node'], event['attempt'], event['evidence']))
        self.assertEqual(run_repair._reference_usage(legacy, plan, 'stage/draft'), (4, 1))
        self.apply(payload(info))
        self.runtime.advance(self.key)
        info = self.preview(key='stage/judge')
        self.assertEqual((info['reads'], info['currentReads'], info['previousFailed']), (4, 0, 2))
        with self.assertRaisesRegex(ValueError, 'same checks'):
            self.apply(payload(info))
        self.assertEqual(info['currentCoverage'], dict(documents=0, bytes=0, searches=0, passages=0))
        with self.assertRaisesRegex(ValueError, 'same checks'):
            self.apply(payload(info, note='Try again'))
        checked = dict(text='Bound local check.', count=2, receiptRows=2, receiptHashes='full',
                       controlPassed=True)
        with patch('source_checks.inspect_sources', return_value=checked):
            data = {k:info[k] for k in ('id','node','expected','snapshot')}
            receipt = self.host.request('repair-sources', dict(data, query=''), local_log=True)
            for field, value in [('controlPassed', False), ('receiptRows', 1), ('receiptHashes', 'prefix')]:
                partial = dict(checked, **{field: value})
                with patch('source_checks.inspect_sources', return_value=partial):
                    preview = self.host.request('repair-sources', dict(data, query=''), local_log=True)
                    self.assertFalse(preview['complete'])
                    with self.assertRaisesRegex(ValueError, 'same checks'):
                        self.apply(payload(info, proof=preview['proof']))
            self.assertTrue(receipt['complete'])
            self.assertFalse(receipt['sameReceipt'])
            self.apply(payload(info, proof=receipt['proof']))
        self.runtime.advance(self.key)
        info = self.preview(key='stage/judge')
        self.assertTrue(info['previousReceipt'])
        self.assertEqual(self.calls[-3]['feedback'][-1]['repair']['localCheck'], checked['text'])
        with patch('source_checks.inspect_sources', return_value=checked):
            data = {k:info[k] for k in ('id','node','expected','snapshot')}
            repeated = self.host.request('repair-sources', dict(data, query=''), local_log=True)
            self.assertTrue(repeated['sameReceipt'])
            with self.assertRaisesRegex(ValueError, 'same checks'):
                self.apply(payload(info, proof=repeated['proof']))
        self.assertEqual(self.calls[-1]['sources']['localCheck'], receipt['text'])
        with self.assertRaisesRegex(ValueError, 'same checks'):
            self.apply(payload(info))
        self.apply(payload(info, mode='edit', extra=False, raw='{"card":"Mint corrected"}'))
        self.runtime.advance(self.key)
        info = self.preview(key='stage/judge')
        self.assertFalse(info['previousReceipt'])
        self.assertEqual(info['previousFailed'], 4)
        self.assertIsNone(info['currentReads'])
        self.assertEqual(info['reads'], 4)

    def verify(self, run):
        self.assertEqual(run['status'],'completed')
        audit.trace(run, engine._Plan(run['graph']))
        zip_data = packet.evidence(run)
        self.assertEqual(run, graph.loads(packet.verify(zip_data, packet.sha(zip_data))['journal.json']))

    def test_repeated_reference_check_attaches_exact_reviewed_receipt_to_both_roles(self):
        import zipfile
        from ref_grants import Store

        def answer(prompt, schema, cancel, *, reader):
            value, meta = self.invoke(prompt, schema, cancel)
            return value, dict(meta, tools=True)

        self.runtime.invoke = answer
        paths, selected = [], []
        for i, count in enumerate((21, 26), 1):
            path = self.home.resolve() / ('archive%d.zip' % i)
            with zipfile.ZipFile(path, 'w') as archive:
                for j in range(count):
                    name = 'notes/%02d.md' % j
                    archive.writestr(name, b'Mint plant\nSupport here.\nLast line.')
                    selected.append('S%d/%s' % (i, name))
            paths.append(str(path))
        store = Store(self.home)
        token = store.prepare(paths)['token']
        receipt = store.bind(token, 'a' * 32, selected)
        n = examples.node
        g = examples.cycle('Index', [
            n('inbox', 'Source', 'input', 0, out='object'),
            n('validate', 'Validate', 'check', 1, out='object', op='sources', arg=''),
            n('draft', 'Write', 'agent', 2, out='object', fields=['card'], prompt='Draft'),
            n('judge', 'Check', 'review', 3, out='object', target='draft', criteria=['Check one', 'Check two'])
        ], [('inbox','validate'), ('validate','draft'), ('draft','judge')])
        inputs = {'inbox': app._reference_index(len(selected), 'Use the supplied notes.')}
        self.key, _ = self.runtime.create_once(g, inputs, ['inference'], 'a' * 32, call_limit=12,
                                               reference=receipt)
        self.runtime.advance(self.key)
        self.apply(payload(self.preview()))
        self.runtime.advance(self.key)
        info = self.preview()
        self.assertEqual(info['previousFailed'], 2)
        self.assertEqual(info['currentCoverage']['documents'], 0)
        data = {key:info[key] for key in ('id','node','expected','snapshot')}
        evidence = self.host.request('repair-sources', dict(data, query='Mint'), local_log=True)
        self.assertTrue(evidence['complete'])
        self.assertEqual((evidence['receiptRows'], evidence['matches']), (47, 4))
        self.assertEqual(len(self.calls), 6)
        with self.assertRaises(ValueError):
            self.apply(payload(info, query='missing', proof=evidence['proof']))
        self.assertEqual(self.preview()['snapshot'], info['snapshot'])
        self.apply(payload(info, query='Mint', proof=evidence['proof'], note='Explain the limits.'))
        self.assertEqual(len(self.calls), 6)
        final = self.runtime.advance(self.key)
        self.assertEqual(final['status'], 'failed')
        self.assertTrue(final['states']['judge']['denied'])
        self.assertEqual(self.calls[-3]['feedback'][-1]['repair']['localCheck'], evidence['text'])
        for check in self.calls[-2:]:
            self.assertEqual(check['sources']['localCheck'], evidence['text'])
        audit.reference_trace(final, engine._Plan(g))
        # An informed choice can still proceed without evidence, with the ordinary cap.
        self.apply(payload(self.preview(), repeatConfirmed=True, note='Different approach.'))
        self.assertEqual(len(self.calls), 9)
        self.assertEqual(self.runtime.peek(self.key)['callBudget']['maximum'], 12)
        self.fail_review = False
        completed = self.runtime.advance(self.key)
        self.assertNotIn('localCheck', self.calls[-1]['sources'])
        self.assertEqual(completed['status'], 'completed')
        audit.trace(completed, engine._Plan(g))

    def test_manual_nested_edit_keeps_sibling_calls_and_prior_version(self):
        original = self.setup_run(nested=True)
        info = self.preview(original,'stage/judge')
        self.assertEqual(info['kept'],3)
        self.assertEqual([s['id'] for s in info['affected'] if s['turns']],['stage/draft','stage/judge'])
        edit = dict(mode='edit',extra=False)
        for raw in (info['raw'],'{}','{"card":0}','{"card":"Mint", "card":"X"}'):
            with self.assertRaises(ValueError):self.apply(payload(info,raw=raw,**edit))
        self.assertEqual(original,self.runtime.peek(self.key))
        self.apply(payload(info,raw='{"card":"Mint with a source"}',**edit))
        self.fail_review = False
        final = self.runtime.advance(self.key)
        self.verify(final)
        self.assertTrue(self.calls[-1]['sources']['operatorEdited'])
        self.assertEqual(final['callBudget']['used'],5)
        self.assertEqual(final['states']['independent'],original['states']['independent'])
        self.assertEqual(final['states']['result']['output'],'Mint with a source')
        for field in ('stage/draft','stage/judge'):
            self.assertEqual(next(e['previous'] for e in final['events']
                                  if e['event']=='invalidated' and e['node']==field),original['states'][field])
        self.assertEqual(final['events'][:len(original['events'])],original['events'])
        broken = deepcopy(final)
        next(e for e in broken['events'] if e['event']=='amend')['version']='fake'
        with self.assertRaises(ValueError):audit.trace(broken,engine._Plan(broken['graph']))

    def test_stale_window_active_worker_and_privilege(self):
        initial = self.setup_run()
        info = self.preview()
        for op in ('repair-apply','repair-sources','repair-preview'):
            with self.assertRaisesRegex(ValueError,'in Studio'):
                self.host.request(op,payload(info))
        for key in ('inbox', 'other'):
            with self.assertRaises(ValueError):self.preview(initial,key)
        with engine._lock(self.runtime._path(self.key).with_suffix('.worker')):
            with self.assertRaisesRegex(ValueError,'active'):self.apply(payload(info))
        with patch('provider_review.reason',return_value='prior_attempt'):
            with self.assertRaisesRegex(ValueError,'hold'):self.apply(payload(info))
        with patch('engine.replay_locks',return_value={'draft'}):
            with self.assertRaisesRegex(ValueError,'unconfirmed'):self.apply(payload(info))
        self.assertEqual(self.runtime.peek(self.key), initial)
        def apply(_):
            try:self.apply(payload(info));return True
            except ValueError:return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(apply,range(2))),1)
        self.assertEqual(self.schedule.call_count,1)

    def test_oversize_prompt_rejected_before_invalidating_or_spending(self):
        initial = self.setup_run()
        info = self.preview()
        with self.assertRaisesRegex(ValueError,'64 KiB'):
            self.apply(payload(info,mode='edit',raw=graph.encode({'card':'Mint'*20000}).decode()))
        self.assertEqual(self.runtime.peek(self.key),initial)
        self.assertEqual(len(self.calls),3)

    def test_unedited_feedback_and_instruction_use_the_same_final_bytes(self):
        record = self.host.request('agent-add', dict(name='custom', text='é' * 32768), local_log=True)
        pin = dict(id=record['id'], digest=record['digest'])
        initial = self.setup_run(access=dict(instructions=[pin], tools=[]))
        data = payload(self.preview())
        quote = self.host.request('repair-measure', data, local_log=True)
        self.assertEqual(quote['count'], 1)
        self.assertGreater(quote['bytes'], 65536)
        with self.assertRaisesRegex(ValueError, '64 KiB'):
            self.apply(data)
        self.assertEqual(self.runtime.peek(self.key), initial)
        self.assertEqual(len(self.calls), 3)
        self.apply(dict(data, largeRequest=quote['ticket']))
        self.fail_review = False
        with patch.object(self.runtime, 'invoke', wraps=self.invoke) as provider:
            result = self.runtime.advance(self.key)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['states']['inbox'], initial['states']['inbox'])
        prompt = provider.call_args_list[0][0][0]
        self.assertEqual(len(prompt.encode()), quote['bytes'])
        self.assertIn('é' * 32768, prompt)
        self.assertIn('Show a source.', prompt)
        self.assertIn('Mint 1', prompt)
        self.assertEqual(provider.call_count, 3)

    def test_legacy_unedited_revision_can_resume_after_local_refusals(self):
        previous = 'Mint ' + 'leaf ' * 14000
        def large(prompt, schema, cancel, **kw):
            out, metadata = self.invoke(prompt, schema, cancel, **kw)
            if 'card' in out:
                out['card'] = previous
            return out, metadata
        with patch.object(self.runtime, 'invoke', large):
            initial = self.setup_run(access=dict(instructions=[], tools=[]))
        data = payload(self.preview())
        quote = self.host.request('repair-measure', data, local_log=True)
        self.assertFalse(data['note'] or data['raw'] or data['proof'])
        self.assertEqual(self.preview()['defaultRevisionBytes'], quote['bytes'])
        self.assertEqual(self.runtime.peek(self.key), initial)
        self.assertGreater(quote['bytes'], 65536)
        self.apply(dict(data, largeRequest=quote['ticket']))
        legacy = engine.AgentRequestTooLarge(quote['bytes'])
        legacy.args = (inspection._OLD_INSTRUCTION_ERROR,)
        with patch.object(self.runtime.agent_grant, 'prepare', side_effect=legacy):
            first = self.runtime.advance(self.key)
            self.runtime.action(self.key, 'retry', 'draft', expected=len(first['events']))
            stopped = self.runtime.advance(self.key)
        self.assertEqual(len(self.calls), 3)
        plan = engine._Plan.for_run(stopped)
        self.assertEqual(inspection.trace(stopped, plan)['draft']['revisionBytes'], quote['bytes'])
        view = self.host.request('read', dict(id=self.key, display=True), local_log=True)
        self.assertNotIn('feedback', view['states']['draft'])
        self.assertEqual(view['trace']['draft']['revisionPreview']['previous']['card'], previous)
        self.assertIn('Show a source.', str(view['trace']['draft']['revisionPreview']['findings']))
        other = self.host.request('read', dict(id=self.key, display=True))
        self.assertNotIn('revisionPreview', other['trace']['draft'])
        for field, value in [('error', 'account'), ('feedback', []), ('versions', {})]:
            altered = deepcopy(stopped)
            altered['states']['draft'][field] = value
            self.assertNotIn('revisionBytes', inspection.trace(altered, plan)['draft'])
        seq = stopped['events'][-1]['seq']
        self.runtime.action(self.key, 'retry', 'draft', expected=seq)
        with self.assertRaises(ValueError):
            self.runtime.action(self.key, 'retry', 'draft', expected=seq)
        self.fail_review = False
        final = self.runtime.advance(self.key)
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['events'][:seq], stopped['events'])
        self.assertEqual(final['states']['inbox'], initial['states']['inbox'])
        self.assertEqual(len(self.calls), 6)
        self.assertEqual(self.calls[3]['feedback'][0]['previous']['card'], previous)
        self.assertIn('Show a source.', str(self.calls[3]['feedback']))
        packet.evidence(final)

    def test_larger_request_bound_to_exact_confirmed_text(self):
        initial = self.setup_run()
        info = self.preview()
        data = payload(info, mode='edit', raw=graph.encode({'card':'Mint'*20000}).decode())
        quote = self.host.request('repair-measure', data, local_log=True)
        self.assertEqual(quote['count'], 2)
        self.assertGreater(quote['bytes'], 65536)
        self.assertEqual(self.runtime.peek(self.key), initial)
        self.schedule.assert_not_called()
        with self.assertRaises(ValueError):
            self.host.request('repair-measure', data)
        with self.assertRaises(ValueError):
            self.apply(dict(data, raw=data['raw'].replace('Mint', 'Minted'),
                            largeRequest=quote['ticket']))
        self.assertEqual(self.runtime.peek(self.key), initial)
        self.apply(dict(data,largeRequest=quote['ticket']))
        self.schedule.assert_called_once()
        with self.assertRaises(ValueError):
            self.apply(dict(data,largeRequest=quote['ticket']))

    def test_large_manual_edit_can_pause_without_pre_authorizing_a_send(self):
        self.setup_run()
        info = self.preview()
        self.apply(payload(info,mode='edit',raw=graph.encode({'card':'Mint'*20000}).decode(),
                           pauseBeforeReview=True))
        self.schedule.assert_not_called()
        self.assertEqual(self.runtime.peek(self.key)['status'],'paused')

    def test_model_budget_stops_as_usual(self):
        self.setup_run(budget=3)
        info = self.preview()
        self.apply(payload(info))
        held = self.runtime.advance(self.key)
        self.assertEqual(held['status'],'limited')
        self.assertEqual(len(self.calls),3)
        self.assertEqual(held['callBudget']['maximum'],3)

    def test_edit_paused_text_action_preserves_pause_and_check(self):
        n = examples.node
        g = examples.cycle('Local', [n('a','Plant','input',0),
            n('b','Trim','script',1,op='trim',arg=''), n('c','Check','check',2,op='equals',arg='Mint')],
            [('a','b'),('b','c')])
        self.key = self.runtime.create(g, {'a':'Thyme'}, [])
        failed = self.runtime.advance(self.key)
        self.assertEqual(failed['status'],'failed')
        self.runtime.action(self.key,'pause')
        info = self.preview(key='b')
        self.assertFalse(info['denied'])
        self.apply(payload(info,mode='edit',raw='"Mint"'))
        self.schedule.assert_not_called()
        saved = self.runtime.peek(self.key)
        self.assertEqual(saved['status'],'paused')
        self.assertEqual(saved['states']['c']['status'],'ready')
        self.runtime.action(self.key,'resume',expected=saved['events'][-1]['seq'])
        final = self.runtime.advance(self.key)
        self.assertEqual(final['states']['c']['attempts'],2)
        self.verify(final)

class Streaks(unittest.TestCase):
    def test_neighboring_checks_change_without_resetting_recurring_issue(self):
        def result(*names):
            return dict(status='failed', denied=True, reviews=[
                dict(criterion=name, **{'pass': name not in names}) for name in ('A','B','C')])
        def old(state):
            return dict(node='judge', event='invalidated', previous=state)
        data = dict(states={'judge': result('B','C')}, events=[
            old(result('A','C')), old(result('A','B')), old(dict(status='ready')), old(result('B'))])
        self.assertEqual(run_repair._streaks(data, 'judge'), {'B':3,'C':1})
        self.assertEqual(run_repair._previous_failed(data, 'judge'), 3)
        data['events'].append(old(dict(status='completed')))
        self.assertEqual(run_repair._previous_failed(data, 'judge'), 1)
