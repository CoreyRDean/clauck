"""Installed-window retry tests. Isolated home, fake Codex child and synthetic journals only."""
import unittest
from unittest.mock import patch

import audit
import engine
import foreground_access as access
import foreground_store as store
import one_use
import test_interrupted_manual as fixture


class ReviewedCall(unittest.TestCase):
    def setUp(self):
        self.case = fixture.InterruptedManual()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.studio = self.case.studio
        self.fake = self.case.fixture
        original_command = self.fake.command
        def unique_turns():
            command = original_command()
            command[-1] = command[-1].replace('"u"', '"attempt-%s"' % self.fake.count())
            return command
        import codex_adapter
        stack = patch.object(codex_adapter, '_command', unique_turns)
        stack.start()
        self.addCleanup(stack.stop)
        self.key = 'a' * 32

    def read(self):
        return self.studio.request('read', dict(id=self.key, display=True), local_log=True)

    def raw(self):
        return self.studio.engine.peek(self.key)

    def failed_call(self, *, count=2, extra=False, step=False):
        definition = one_use._definition()
        definition['name'] = 'Checkpoint exercise'
        if extra:
            definition['nodes'].append(dict(definition['nodes'][1], id='checkAgain', label='Check again', x=600))
            definition['edges'].append(dict(definition['edges'][0], **{'from':'draft','to':'checkAgain','type':'object'}))
        self.fake.mode = 'disconnect'
        self.studio.request('start', dict(graph=definition, inputs=dict(note='Synthetic example only'),
                            grants=['inference'], step=step, occurrence=self.key, callLimit=count), local_log=True)
        self.studio.wait_for_work()
        if step:
            self.studio.request('action', dict(id=self.key, command='step'), local_log=True)
            self.studio.wait_for_work()
        r = self.raw()
        self.assertEqual(r['states']['draft']['status'], 'uncertain', (r['status'], self.studio.errors))
        self.assertEqual(self.fake.count(), 2)
        self.assertEqual(self.read()['retryReview'], dict(node='draft', held=True))
        self.data = dict(id=self.key, node='draft', expected=len(r['events']), token=r['states']['draft']['token'])
        return r

    def release(self):
        self.case.record(self.case.preview())
        self.assertIsNone(access.token(self.studio, self.key))
        self.fake.mode = 'zero_event'
        self.assertEqual(self.read()['retryReview'], dict(node='draft', held=False))

    def review(self):
        preview = self.studio.request('retry-review', dict(self.data, phase='preview'), local_log=True)
        self.assertEqual(preview['node'], self.data['node'])
        return dict(self.data, ticket=preview['ticket'], phase='confirm', add=preview['add'],
                    duplicateUsage=True, onlyThisStep=True)

    def send(self, confirmation):
        reply = self.studio.request('retry-review', confirmation, local_log=True)
        self.assertEqual(reply['id'], self.key)
        self.studio.wait_for_work()
        return self.raw()

    def test_one_fresh_request_and_then_resume(self):
        original = self.failed_call(count=2, extra=True)
        with self.assertRaises(ValueError):
            self.review()
        self.release()
        confirmation = self.review()
        r = self.send(confirmation)
        self.assertEqual(r['states']['draft']['status'], 'completed', (r['states']['draft'], self.studio.errors))
        self.assertEqual(r['status'], 'limited')
        self.assertEqual(r['events'][:len(original['events'])], original['events'])
        self.assertEqual(r['states']['checkAgain']['attempts'], 0)
        self.assertEqual(r['callBudget'], dict(initial=2, maximum=2, used=2))
        self.assertEqual(self.fake.count(), 3)
        with self.assertRaises(ValueError):
            self.send(confirmation)
        again = self.fake.studio()
        again.foreground = True
        self.assertTrue(access.token(again, self.key))
        again.request('action', dict(id=self.key, command='extend', add=1, expected=len(r['events']),
                      token=r['callHold']['token']), local_log=True)
        again.wait_for_work()
        r = self.raw()
        self.assertEqual(r['status'], 'completed', (r['states'],again.errors))
        self.assertEqual(self.fake.count(), 4)
        audit.trace(r, engine._Plan.for_run(r))
        event = next(e for e in r['events'] if 'reviewedAttempt' in e)
        event['reviewedAttemptScope']['unknown'] += 1
        with self.assertRaisesRegex(ValueError, 'replacement'):
            audit.trace(r, engine._Plan.for_run(r))
        self.fake.check_closed()

    def test_used_last_attempt_requires_explicit_one_more(self):
        self.failed_call(count=1, step=True)
        self.release()
        decision = self.review()
        self.assertEqual(decision['add'], 1)
        with self.assertRaises(ValueError):
            self.send(dict(decision, add=0))
        r = self.send(self.review())
        self.assertEqual(r['status'], 'completed', self.studio.errors)
        self.assertEqual(r['callBudget'], dict(initial=1, maximum=2, used=2))
        audit.trace(r, engine._Plan.for_run(r))

    def test_strict_one_use_scope_and_rejection(self):
        original = self.failed_call()
        self.release()
        with self.assertRaises(ValueError):
            self.studio.request('retry-review', dict(self.data, phase='preview'))
        for edit in (dict(node='note'), dict(expected=True), dict(token='other'), dict(onlyThisStep=False),
                     dict(add=True), dict(duplicateUsage=1), dict(id=self.fake.key), dict(ticket='old')):
            decision = self.review()
            with self.assertRaises(ValueError):
                self.send(dict(decision, **edit))
            with self.assertRaises(ValueError):
                self.send(decision)
        decision = self.review()
        self.studio.retry_review['deadline'] = 0
        with self.assertRaises(ValueError):
            self.send(decision)
        self.assertEqual(original, self.raw())
        self.assertEqual(self.fake.count(), 2)
        self.fake.check_closed()

    def test_missing_review_receipt_never_restores_run_permission(self):
        self.failed_call(count=3, extra=True)
        self.release()
        self.send(self.review())
        self.assertTrue(access.token(self.studio, self.key))
        receipt, = store.folder().glob('replacement-*')
        receipt.rename(receipt.with_suffix('.saved'))
        self.assertIsNone(access.token(self.studio, self.key))
        self.fake.check_closed()

    def test_late_timeout_with_29_of_30_spent_and_four_skips(self):
        """Synthetic scale and shape only. No real workflow or journal."""
        import codex_adapter
        from examples import cycle, node
        nodes = [node('note','Brief','input',0),node('flag','Optional','input',0,400,out='boolean')]
        edges = []
        for i in range(4):
            key = 'optional%d' % i
            nodes.append(node(key, 'Optional', 'script', i+1, 400, out='boolean', op='identity', arg=''))
            edges.append(('flag',key,'flag','only-true'))
        for i in range(16):
            key = 'copy%d' % i
            nodes.append(node(key, 'Preserve text', 'script', i+1, op='identity', arg=''))
            edges.append(('copy%d' % (i-1) if i else 'note',key))
        prior = 'copy15'
        for i in range(36):
            key = 'freeze' if i == 28 else 'step%d' % i
            nodes.append(node(key, 'Synthetic step', 'agent', (i+1)%12, 700+i//12*160, out='object',
                              prompt='Keep the three words in order.', fields=['bullet1','bullet2','bullet3'],
                              access=dict(instructions=[], tools=[])))
            edges.append((prior,key))
            prior = key
        definition = cycle('Long synthetic run', nodes, edges)
        cmd = codex_adapter._command
        def last_call_hangs():
            result = cmd()
            if self.fake.count() == 29:
                result[-1] = result[-1].replace('if mode == "hang": time.sleep(10)', 'time.sleep(20)')
            return result
        consent = self.studio.request('agent-review',dict(graph=definition),local_log=True)
        # Only the deliberately stalled turn simulates the legacy reply deadline.
        # Ordinary replies and setup must not race a two-second wall clock.
        rpc = codex_adapter._Server.rpc
        armed = []
        def legacy_timeout(server, method, params):
            # The fake logs turn/start before returning its acknowledgement.
            before = self.fake.count() if method == 'turn/start' else None
            result = rpc(server, method, params)
            if before == 29:
                armed.append(before)
                server.deadline = codex_adapter.time.monotonic() + 2
            return result
        with patch.object(codex_adapter,'_command',last_call_hangs),patch.object(codex_adapter._Server,'rpc',legacy_timeout), \
             patch.object(self.studio,'long_calls',None):
            self.studio.request('start',dict(graph=definition,inputs=dict(note='Alpha beta gamma',flag=False),
                                grants=['inference'],step=False,occurrence=self.key,callLimit=30,
                                accessConsent=dict(ticket=consent['ticket'],confirmed=True)),local_log=True)
            self.studio.wait_for_work()
        original = self.raw()
        saved = {k:s for k,s in original['states'].items() if s['status'] in engine.DONE}
        self.assertEqual(armed,[29])
        self.assertEqual(len(original['states']),58)
        self.assertEqual((len(saved),sum(s['status']=='skipped' for s in saved.values())),(50,4))
        self.assertEqual(original['states']['freeze']['error'], 'timeout')
        self.assertEqual(original['callBudget']['used'],29)
        self.data = dict(id=self.key, node='freeze', expected=len(original['events']),
                         token=original['states']['freeze']['token'])
        self.case.record(self.case.preview())
        # Reopen the exact journal in a fresh installation session, without old tool authority.
        self.studio = self.fake.studio()
        self.studio.foreground = True
        with self.assertRaisesRegex(ValueError,'reconnect'):
            self.review()
        review = self.studio.request('agent-review',dict(id=self.key),local_log=True)
        self.studio.request('agent-reconnect',dict(id=self.key,
                            accessConsent=dict(ticket=review['ticket'],confirmed=True)),local_log=True)
        recovered = self.send(self.review())
        self.assertEqual(recovered['callHold']['node'], 'step29')
        self.assertEqual(recovered['callBudget'],dict(initial=30,maximum=30,used=30))
        self.assertEqual(recovered['events'][:len(original['events'])],original['events'])
        self.studio.request('action',dict(id=self.key,command='extend',add=7,expected=len(recovered['events']),
                            token=recovered['callHold']['token']),local_log=True)
        self.studio.wait_for_work()
        finished = self.raw()
        self.assertEqual((finished['status'],finished['callBudget']['used']),('completed',37))
        self.assertEqual({k:finished['states'][k] for k in saved},saved)
        audit.trace(finished,engine._Plan.for_run(finished))
        self.fake.check_closed()
