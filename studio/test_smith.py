"""Disposable, offline window requests. No provider, account, files or actual run data."""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import graph
import structured
from examples import node, cycle


class Questions(unittest.TestCase):
    def setUp(self):
        for target in ('socket.socket', 'socket.getaddrinfo', 'codex_adapter._process'):
            guard = patch(target, side_effect=AssertionError('Offline only'))
            guard.start()
            self.addCleanup(guard.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.host = app.Studio(Path(tmp.name), self.fake)
        self.addCleanup(self.host.stop)
        self.engine = self.host.engine
        self.calls = []
        self.hook = None
        self.reply = dict(explanation='This Agent has no inputs.', uncertainty='No prompt supplied.',
                          nextStep='Inspect the instructions.')
        self.facts = dict(kind='agent', inputs=[], out='object', access='empty', startOnRun=True,
                          required=0, optional=1)
        self.cog = dict(kind='cog', base='a'*64, facts=self.facts)

    def fake(self, prompt, schema, cancel):
        if 'pass' in schema['properties']:
            return {'pass':False, 'evidence':'SecretTestResult', 'feedback':'SecretTestFeedback'}, {}
        if 'card' in schema['properties']:
            return dict(card='SecretTestResult'), {}
        self.calls.append((prompt, schema))
        self.assertTrue(hasattr(cancel, 'studio_wait'))
        if self.hook:
            self.hook(cancel)
        return deepcopy(self.reply), dict(simulated=True, unrequested='Hidden')

    def ask(self, op, data):
        return self.host.request(op, data, local_log=True)

    def payload(self, target=None, **changes):
        body = dict(mode='codex', intent='Why did this happen?', smith=target or self.cog, fullPrompt=False)
        return dict(body, **changes)

    def review(self, target=None, **changes):
        data = self.payload(target, **changes)
        view = self.ask('build-preview', data)
        return view, dict(data, confirmed=True, material=view['material'], ticket=view['ticket'], longRequest=False)

    def failure(self, review=False):
        seed = node('seed','SecretTestSeed','input',0)
        if review:
            child = cycle('SecretTestChild', [seed,
                node('source','Writer','agent',1,out='object',fields=['card'],prompt='SecretTestInstructions'),
                node('judge','Review','review',2,out='object',target='source',criteria=['SecretTestCriterion'])],
                [('seed','source'),('source','judge')])
            g = cycle('SecretTestTitle',[seed,node('inner','Stage','cycle',1,out='object',pin=graph.digest(child))],
                      [('seed','inner')], [child])
            key = 'inner/judge'
        else:
            g = cycle('SecretTestTitle', [seed,
                node('judge','SecretTestCheck','check',1,op='equals',arg='SecretTestExpected')],
                [('seed','judge')])
            key = 'judge'
        rid = self.engine.create(g, {'seed':'SecretTestValue'}, ['inference'] if review else [], call_limit=2)
        run = self.engine.advance(rid)
        self.assertEqual(run['status'], 'failed')
        return dict(kind='check', run=rid, node=key, attempt=run['states'][key]['attempts'],
                    expected=run['events'][-1]['seq'])

    def test_preview_exact_one_turn_no_actions(self):
        for target in (self.cog, dict(self.cog, facts=dict(self.facts, kind='script', inputs=[
                dict(type='text', when='always', required=True)], out='text', access='none',
                startOnRun=False, optional=0))):
            before = len(self.calls)
            view, data = self.review(target)
            self.assertEqual(len(self.calls), before)
            self.assertEqual(view['files'], 0)
            self.assertEqual(view['bytes'], len(view['prompt'].encode()))
            self.assertNotIn(target['base'], view['prompt'])
            self.assertEqual(graph.loads(view['prompt'].splitlines()[-1]),
                             dict(question=data['intent'], facts=target['facts']))
            structured.validate(view['schema'])
            self.assertTrue(structured.matches(self.reply, view['schema']))
            result = self.ask('build', data)
            self.assertEqual(result, dict(answer=self.reply, base=view['base'], material=view['material'],
                                          provenance=dict(simulated=True)))
            self.assertEqual(self.calls[-1], (view['prompt'], view['schema']))
            with self.assertRaises(ValueError):
                self.ask('build', data)
            self.assertEqual(len(self.calls), before+1)
        self.assertFalse(list(self.host.proposals.iterdir()))

    def test_read_only_nested_review_and_check(self):
        for review in (True, False):
            target = self.failure(review)
            path = self.engine._path(target['run'])
            original = path.read_bytes()
            view, data = self.review(target)
            self.ask('build', data)
            self.assertEqual(path.read_bytes(), original)
            self.assertNotIn('SecretTest', view['prompt'])
            self.assertNotIn(target['node'], view['prompt'])
            self.assertNotIn(target['run'], view['prompt'])
            facts = graph.loads(view['prompt'].splitlines()[-1])['facts']
            self.assertEqual(facts, dict(kind='review', status='failed', attempts=1, criteria=1, failedCriteria=1)
                             if review else dict(kind='check', status='failed', attempts=1, rule='equals',
                                                 hasRevisionTarget=False))

    def test_only_exact_local_approval(self):
        data = self.payload()
        for bad in ('build-check', 'build'):
            with self.assertRaises(ValueError):
                self.ask(bad, data)
        for extra in ('graph','cogDraft','keep','repair','taskOnly','path','reuse','share','update','wireEditor'):
            with self.assertRaises(ValueError):
                self.review(**{extra: {}})
        with self.assertRaises(ValueError):
            self.host.request('build-preview', data)
        with self.assertRaises(ValueError):
            self.host.request('build', self.review()[1])
        for changes in (dict(mode='local'), dict(intent='Read /Users/test/private'), dict(fullPrompt=1)):
            with self.assertRaises(ValueError):
                self.review(**changes)
        for changes in (dict(access='private'), dict(required=True), dict(tool='read'), dict(startOnRun=1),
                        dict(inputs=[dict(type='text', when='always', required=False, value='private')])):
            with self.assertRaises(ValueError):
                self.review(dict(self.cog, facts=dict(self.facts, **changes)))
        with self.assertRaises(ValueError):
            self.review(dict(self.cog, prompt='private'))
        self.assertFalse(self.calls)

    def test_held_run_and_mismatched_review_evidence_never_send(self):
        target = self.failure(True)
        actual = self.engine.peek(target['run'])
        for issue in ('hold', 'uncertain', 'stale', 'event', 'baseline'):
            snapshot = deepcopy(actual)
            if issue == 'hold':
                snapshot['callHold'] = {}
            elif issue == 'uncertain':
                snapshot['states']['seed']['status'] = 'uncertain'
            elif issue == 'stale':
                snapshot['states'][target['node']]['reviews'][0]['version'] = 'a'*64
            elif issue == 'event':
                next(e for e in snapshot['events'] if e['event'] == 'denied')['version'] = 'a'*64
            else:
                snapshot['needsBaseline'] = 'a'*64
            with self.subTest(issue=issue), patch.object(self.engine, 'peek', return_value=snapshot):
                with self.assertRaises(ValueError):
                    self.review(target)
        self.assertFalse(self.calls)

    def test_drift_cross_operation_and_expiry(self):
        for changes in (dict(smith=dict(self.cog, base='b'*64)), dict(intent='Another question'),
                        dict(confirmed=1), dict(fullPrompt=True), dict(smith=dict(self.cog,
                        facts=dict(self.facts, access='inherited')))):
            with self.assertRaises(ValueError):
                self.ask('build', dict(self.review()[1], **changes))
        data = self.review()[1]
        with patch.object(self.host, 'provider_info', return_value=dict(self.host.provider_info(), credits=True)):
            with self.assertRaises(ValueError):
                self.ask('build', data)
        data = self.review()[1]
        _, material, auth = self.host.previews[data['ticket']]
        self.host.previews[data['ticket']] = (0, material, auth)
        with self.assertRaises(ValueError):
            self.ask('build', data)
        root = cycle('Plain', [node('seed','Seed','input',0)], [])
        plain = dict(mode='codex', intent='Add a step', graph=root)
        proposal = self.ask('build-preview', plain)
        with self.assertRaises(ValueError):
            self.ask('build', dict(self.review()[1], ticket=proposal['ticket'], material=proposal['material']))
        data = self.review()[1]
        with self.assertRaises(ValueError):
            self.ask('build', dict(plain, ticket=data['ticket'], material=data['material'], confirmed=True))
        self.assertFalse(self.calls)

    def test_changed_checkpoint_or_attempt_never_sends(self):
        target = self.failure()
        for changes in (dict(expected=True), dict(expected=0), dict(attempt=True), dict(attempt=0),
                        dict(node='seed'), dict(node='unknown'), dict(error='private')):
            with self.assertRaises(ValueError):
                self.review(dict(target, **changes))
        data = self.review(target)[1]
        self.engine.action(target['run'], 'cancel')
        with self.assertRaises(ValueError):
            self.ask('build', data)
        self.assertFalse(self.calls)

    def test_recheck_after_wait_and_after_reply(self):
        target = self.failure()
        data = self.review(target)[1]
        @contextmanager
        def delayed(**kwargs):
            self.engine.action(target['run'], 'cancel')
            yield True
        with patch.object(self.host.turns, 'guarded', return_value=True), patch.object(self.host.turns, 'turn', delayed):
            with self.assertRaisesRegex(ValueError, 'changed'):
                self.ask('build', data)
        self.assertFalse(self.calls)
        target = self.failure(True)
        self.hook = lambda cancel:self.engine.action(target['run'], 'cancel')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.ask('build', self.review(target)[1])
        self.assertEqual(len(self.calls), 1)

    def test_reject_unsafe_or_unstructured_answers(self):
        for reply in (dict(self.reply, action='retry'),dict(self.reply, nextStep='/Users/test/private'),
                      dict(self.reply, uncertainty=False), dict(self.reply, explanation='x'*8193)):
            self.reply = reply
            with self.assertRaises(ValueError):
                self.ask('build', self.review()[1])
        self.assertEqual(len(self.calls), 4)

    def test_long_question_uses_full_review(self):
        text = 'É'*34000
        with self.assertRaisesRegex(ValueError, 'UTF-8'):
            self.review(intent=text)
        with self.assertRaisesRegex(ValueError, 'longer'):
            self.ask('build', self.review(intent=text, fullPrompt=True)[1])
        view, data = self.review(intent=text, fullPrompt=True)
        self.assertIn(text, view['prompt'])
        self.ask('build', dict(data, longRequest=True))
        self.assertEqual(len(self.calls), 1)

    def test_wait_controls_abort_without_a_retry(self):
        now = [10]
        self.host.long_calls._clock = lambda:now[0]
        data = self.review()[1]
        def stop(cancel):
            cancel.studio_wait('sent')
            now[0] += 121
            row, = self.host.long_calls.list()
            self.assertEqual((row['kind'], row['label'], row['node']), ('builder','Ask Smith','question'))
            self.assertEqual(row['id'], data['ticket'].split('.')[0])
            key = {k:row[k] for k in ('id','node','attempt','nonce')}
            self.ask('long-call', dict(key,choice='abort'))
            self.assertTrue(cancel())
            raise ValueError('Stopped')
        self.hook = stop
        with self.assertRaisesRegex(ValueError, 'Stopped'):
            self.ask('build', data)
        with self.assertRaises(ValueError):
            self.ask('build', data)
        self.assertFalse(self.host.long_calls.list())
        self.assertEqual(len(self.calls), 1)

    def test_instructions_exact_selection_or_insertion(self):
        import smith
        self.reply = dict(replacement='  Keep the outline.\n🌱  ')
        for text in ('', '  🪴 e\u0301 \n"Keep this"\t '):
            target = dict(kind='instructions', base='b'*64, text=text)
            intent = '  Tighten this passage.\n'
            before = len(self.calls)
            view, data = self.review(target, intent=intent)
            self.assertEqual(len(self.calls), before)
            self.assertEqual((view['base'], view['files']), (graph.digest(target), 0))
            self.assertEqual(view['prompt'], smith._WRITING_RULES +
                             graph.encode(dict(intent=intent, text=text)).decode())
            self.assertEqual(view['bytes'], len(view['prompt'].encode()))
            self.assertNotIn(target['base'], view['prompt'])
            structured.validate(view['schema'])
            self.assertTrue(structured.matches(self.reply, view['schema']))
            self.assertFalse(structured.matches(dict(self.reply, approve=True), view['schema']))
            self.assertEqual(self.ask('build', data), dict(answer=self.reply, base=view['base'],
                             material=view['material'], provenance=dict(simulated=True)))
            self.assertEqual(self.calls[-1], (view['prompt'], view['schema']))
            with self.assertRaises(ValueError):
                self.ask('build', data)
            self.assertEqual(len(self.calls), before+1)
        self.assertFalse(list(self.host.proposals.iterdir()))
        self.assertFalse(list(self.host.runs.glob('*.json')))

    def test_instructions_refuse_wrong_or_sensitive_inputs(self):
        target = dict(kind='instructions', base='b'*64, text='Keep these steps.')
        bad = ('/Users/test/private', 'password=synthetic', '\ud800', '\x00bad', False, [], None)
        for value in bad:
            with self.assertRaises(ValueError):
                self.review(dict(target, text=value))
            with self.assertRaises(ValueError):
                self.review(target, intent=value)
        for changes in (dict(kind='password'), dict(kind='cog'), dict(field='cgLabel'),
                        dict(facts=self.facts), dict(base='A'*64), dict(base='0'*63), dict(base=1)):
            with self.assertRaises(ValueError):
                self.review(dict(target, **changes))
        with self.assertRaises(ValueError):
            self.review(dict(kind='instructions', base=target['base']))
        with self.assertRaises(ValueError):
            self.review(target, intent='  ')
        with self.assertRaises(ValueError):
            self.host.request('build-preview', self.payload(target))
        with self.assertRaises(ValueError):
            self.review(target, graph={})
        self.assertFalse(self.calls)

    def test_instructions_bind_selection_intent_route_and_purpose(self):
        target = dict(kind='instructions', base='b'*64, text='Keep this.')
        for changes in (dict(smith=dict(target, base='c'*64)), dict(smith=dict(target, text='Keep this. ')),
                        dict(intent='Changed'), dict(fullPrompt=True), dict(confirmed=False),
                        dict(smith=self.cog)):
            with self.assertRaises(ValueError):
                self.ask('build', dict(self.review(target)[1], **changes))
        with self.assertRaises(ValueError):
            self.ask('build', dict(self.review()[1], smith=target))
        _, data = self.review(target)
        with patch.object(self.host, 'provider_info', return_value=dict(self.host.provider_info(), credits=True)):
            with self.assertRaises(ValueError):
                self.ask('build', data)
        self.assertFalse(self.calls)
        self.reply = dict(replacement='Change only this.')
        _, data = self.review(target)
        self.hook = lambda cancel: data['smith'].update(base='d'*64)
        with self.assertRaisesRegex(ValueError, 'discarded'):
            self.ask('build', data)
        self.assertEqual(len(self.calls), 1)

    def test_instructions_unusable_replies_do_not_trigger_retry(self):
        target = dict(kind='instructions', base='b'*64, text='Keep this.')
        invalid = [self.reply, {}, dict(replacement='Do it', approve=True), 'text']
        invalid.extend(dict(replacement=text) for text in (
            None, False, '  \n', 'Keep this.', 'password=synthetic', '/Users/test/private',
            '\udfff', 'bad\x00', 'é'*(graph.LIMIT//2)))
        for reply in invalid:
            self.reply = reply
            with self.assertRaisesRegex(ValueError, 'unusable'):
                self.ask('build', self.review(target)[1])
        self.assertEqual(len(self.calls), len(invalid))
        self.assertFalse(list(self.host.proposals.iterdir()))

    def test_instructions_use_existing_size_reviews(self):
        text = 'É'*34000
        target = dict(kind='instructions', base='b'*64, text=text)
        self.reply = dict(replacement='é'*5000)
        with self.assertRaisesRegex(ValueError, 'UTF-8'):
            self.review(target)
        with self.assertRaises(ValueError):
            self.review(dict(target, text='a'*graph.LIMIT), fullPrompt=True)
        with self.assertRaisesRegex(ValueError, 'longer'):
            self.ask('build', self.review(target, fullPrompt=True, intent=text)[1])
        view, data = self.review(target, fullPrompt=True, intent=text)
        self.assertEqual(view['prompt'].count(text), 2)
        self.assertEqual(self.ask('build', dict(data, longRequest=True))['answer'], self.reply)
        self.assertEqual(len(self.calls), 1)
