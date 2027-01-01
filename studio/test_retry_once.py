"""A fresh local decision per extra attempt. All adapters and inputs are synthetic."""
import tempfile
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import Mock

import engine
import graph
import packet
from examples import cycle, node


def refusal(code='busy', attempted=False):
    error = ValueError('Synthetic refusal')
    error.code, error.attempted = code, attempted
    error.proof = dict(phase='preflight', audit='not_run', retry='wait')
    return error


def approval(run, key='write'):
    seq = run['events'][-1]['seq']
    return dict(node=key, expected=seq, confirmation=dict(run=run['id'], node=key, seq=seq))


class RetryOnce(TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.invoke = Mock(side_effect=refusal())
        self.service = engine.Engine(home.name, self.invoke)
        self.graph = cycle('Note', [
            node('source','Request','input',0),
            node('write','Write','agent',1,out='object',fields=['text'],prompt='Write')
        ], [('source','write')])

    def run_to_limit(self, cap=6):
        self.rid = self.service.create(self.graph, {'source':'Synthetic'}, ['inference'], call_limit=cap)
        run = self.service.advance(self.rid)
        for _ in range(engine.MAX_RETRIES):
            self.assertFalse(engine.retry_once_available(run, 'write'))
            with self.assertRaises(ValueError):
                self.once(approval(run))
            self.service.action(self.rid, 'retry', 'write', expected=run['events'][-1]['seq'])
            run = self.service.advance(self.rid)
        return run

    def once(self, options):
        return self.service.action(self.rid, 'retry-once', **options)

    def test_window_requires_current_confirmation_before_scheduling_once(self):
        import app
        from unittest.mock import patch
        run = self.run_to_limit()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        host = app.Studio(folder.name, self.invoke)
        self.addCleanup(host.stop)
        host.engine = self.service
        host.schedule = Mock()
        args = dict(id=self.rid, node='write', expected=run['events'][-1]['seq'], command='retry-once')
        read = dict(id=self.rid, display=True)
        self.assertNotIn('extraRetries', host.request('read', read))
        self.assertEqual(host.request('read', read, local_log=True)['extraRetries'], ['write'])
        for window, confirmed in ((False, True), (True, False), (True, 1)):
            with self.assertRaisesRegex(ValueError, 'Studio window'):
                host.request('action', dict(args, confirmed=confirmed), local_log=window)
        with patch('app.provider_review.reason',return_value='busy'):
            with self.assertRaises(app.codex_adapter.AdapterError):
                host.request('action', dict(args, confirmed=True), local_log=True)
        self.assertEqual(run, self.service.peek(self.rid))
        host.schedule.assert_not_called()
        host.request('action', dict(args, confirmed=True, note='Reviewed'), local_log=True)
        self.assertEqual(host.schedule.call_count, 1)
        with self.assertRaises(ValueError):
            host.request('action', dict(args, confirmed=True), local_log=True)
        self.assertEqual(host.schedule.call_count, 1)
        self.assertEqual(self.service.peek(self.rid)['events'][-1]['note'], 'Reviewed')

    def test_each_extra_retry_needs_new_confirmation_and_replays(self):
        run = self.run_to_limit()
        for _ in range(2):
            self.assertTrue(engine.retry_once_available(run, 'write'))
            with self.assertRaisesRegex(ValueError, 'retry limit'):
                self.service.action(self.rid, 'retry', 'write', expected=run['events'][-1]['seq'])
            before = self.invoke.call_count
            options = approval(run)
            ready = self.once(options)
            self.assertEqual(ready['callBudget'], run['callBudget'])
            self.assertEqual(ready['events'][:-1], run['events'])
            self.assertEqual(self.invoke.call_count, before)
            self.assertFalse(engine.retry_once_available(ready, 'write'))
            with self.assertRaises(ValueError):
                self.once(options)
            if before == 4:
                self.invoke.side_effect = None
                self.invoke.return_value = ({'text':'Done'}, {'synthetic':True})
            run = self.service.advance(self.rid)
            with self.assertRaises(ValueError):
                self.once(options)
            self.assertEqual(self.invoke.call_count, before + 1)
        self.assertEqual(run['status'], 'completed')
        self.assertEqual(run['states']['write']['retries'], engine.MAX_RETRIES + 2)
        self.assertEqual(run['callBudget']['used'], 5)
        raw = packet.evidence(run)
        reopened = graph.loads(packet.verify(raw, packet.sha(raw))['journal.json'])
        self.assertEqual(packet.evidence(reopened), raw)
        for change in [dict(event='retry'), dict(confirmation=None), dict(attempt=1),
                       dict(actor='other'), dict(graph='other'), dict(confirmation=options['confirmation'])]:
            with self.subTest(change=change):
                mutated = deepcopy(run)
                next(e for e in mutated['events'] if e['event']=='retry-once').update(change)
                with self.assertRaises(ValueError):
                    packet.evidence(mutated)

    def test_wrong_run_step_seq_token_or_missing_confirmation_never_mutates(self):
        run = self.run_to_limit()
        options = approval(run)
        for changed in [dict(expected=None), dict(expected=True), dict(token='token'),
                        dict(confirmation=None), dict(confirmation=True), dict(node='source')] + [
            dict(confirmation=dict(options['confirmation'], **change))
            for change in [dict(run='0'*32), dict(node='part/write'), dict(seq=1), dict(seq=True)]
        ]:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.once(dict(options, **changed))
        self.assertEqual(self.service.peek(self.rid), run)
        paused = self.service.action(self.rid, 'pause')
        with self.assertRaises(ValueError):
            self.once(options)
        self.assertEqual(self.once(approval(paused))['status'], 'paused')

    def test_concurrent_replay_has_one_winner(self):
        options = approval(self.run_to_limit())
        def attempt(_):
            try:
                self.once(options)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(attempt, range(2))), 1)
        self.assertEqual(self.invoke.call_count, 3)

    def test_cap_holds_until_separate_extension(self):
        run = self.run_to_limit(cap=3)
        self.once(approval(run))
        limited = self.service.advance(self.rid)
        self.assertEqual(limited['status'], 'limited')
        self.assertEqual(self.invoke.call_count, 3)
        with self.assertRaises(ValueError):
            self.once(approval(limited))
        self.assertEqual(self.service.peek(self.rid), limited)
        self.service.action(self.rid, 'extend', token=limited['callHold']['token'], add=1)
        self.invoke.side_effect = None
        self.invoke.return_value = ({'text':'Done'}, {'synthetic':True})
        final = self.service.advance(self.rid)
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['callBudget'], dict(initial=3, maximum=4, used=4))
        packet.evidence(final)

    def test_uncertain_never_qualifies(self):
        self.invoke.side_effect = [refusal(), refusal(), refusal('timeout', True)]
        run = self.run_to_limit()
        self.assertEqual(run['status'], 'uncertain')
        self.assertFalse(engine.retry_once_available(run, 'write'))
        with self.assertRaises(ValueError):
            self.once(approval(run))
        self.assertEqual(self.service.peek(self.rid), run)

    def test_replay_lock_survives_a_later_refusal(self):
        self.invoke.side_effect = [refusal(), refusal('timeout', True), refusal('prior_attempt')]
        self.rid = self.service.create(self.graph, {'source':'Synthetic'}, ['inference'])
        run = self.service.advance(self.rid)
        self.service.action(self.rid, 'retry', 'write', expected=run['events'][-1]['seq'])
        unknown = self.service.advance(self.rid)
        self.service.action(self.rid, 'retry', 'write', unknown['states']['write']['token'], 'Synthetic')
        locked = self.service.advance(self.rid)
        self.assertEqual(engine.replay_locks(locked), {'write'})
        self.assertFalse(engine.retry_once_available(locked, 'write'))
        with self.assertRaisesRegex(ValueError, 'unknown outcome'):
            self.once(approval(locked))
        self.assertEqual(self.service.peek(self.rid), locked)

    def test_identical_local_ids_in_separate_occurrences_do_not_share_confirmation(self):
        child = cycle('Guard', [
            node('start','Start','input',0),
            node('check','Check','check',1,op='equals',arg='expected')
        ], [('start','check')])
        parent = cycle('Branches', [
            node('source','Request','input',0),
            node('first','First','cycle',1,pin=graph.digest(child)),
            node('second','Second','cycle',1,pin=graph.digest(child))
        ], [('source','first'),('source','second')], [child])
        self.rid = self.service.create(parent, {'source':'Other'}, [])
        run = self.service.advance(self.rid)
        for key in ('first/check', 'second/check'):
            for _ in range(engine.MAX_RETRIES):
                self.service.action(self.rid, 'retry', key, expected=run['events'][-1]['seq'])
                run = self.service.advance(self.rid)
            self.assertTrue(engine.retry_once_available(run, key))
        options = approval(run, 'first/check')
        with self.assertRaisesRegex(ValueError, 'Confirm this'):
            self.once(dict(options, node='second/check'))
        ready = self.once(options)
        self.assertEqual(ready['states']['second/check'], run['states']['second/check'])
        self.assertEqual(ready['states']['first/check']['status'], 'ready')
        self.invoke.assert_not_called()

    def test_review_denial_at_limit_still_requires_revision(self):
        draft = cycle('Review', self.graph['nodes'] + [
            node('review','Review','review',2,out='object',target='write',criteria=['Check'])
        ], [('source','write'), ('write','review')])
        self.invoke.side_effect = [
            ({'text':'Done'}, {'synthetic':True}), refusal(), refusal(),
            ({'pass':False,'evidence':'Done','feedback':'Revise'}, {'synthetic':True})]
        self.rid = self.service.create(draft, {'source':'Synthetic'}, ['inference'])
        run = self.service.advance(self.rid)
        for _ in range(engine.MAX_RETRIES):
            self.service.action(self.rid, 'retry', 'review', expected=run['events'][-1]['seq'])
            run = self.service.advance(self.rid)
        self.assertTrue(run['states']['review']['denied'])
        self.assertFalse(engine.retry_once_available(run, 'review'))
        with self.assertRaises(ValueError):
            self.once(approval(run, 'review'))
        self.assertEqual(self.service.peek(self.rid), run)
