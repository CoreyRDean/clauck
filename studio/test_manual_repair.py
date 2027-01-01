"""One explicit extra revision after a separate interrupted Builder request."""
import unittest
from unittest.mock import Mock, patch

import audit
import codex_adapter
import engine
import examples
import foreground_access
import foreground_store
import test_interrupted_manual as recovery
from test_run_repair import payload


class ManualRepair(unittest.TestCase):
    def test_granted_failed_review_survives_unrelated_interrupted_builder(self):
        case = recovery.InterruptedManual()
        self.addCleanup(case.doCleanups)
        case.setUp()
        host, fake = case.studio, case.fixture
        key = 'c' * 32
        graph = examples.cycle('Correction', [
            examples.node('note', 'Note', 'input', 0),
            examples.node('draft', 'Title', 'agent', 1, out='object', prompt='Write', fields=['title']),
            examples.node('review', 'Read', 'review', 2, out='object', target='draft', criteria=['Clear'])
        ], [('note', 'draft'), ('draft', 'review')])

        def window(op, **data):
            return host.request(op, data, local_log=True)

        def checkpoint():
            host.wait_for_work()
            return host.engine.peek(key)

        replies = iter(reply for i in range(4) for reply in (
            {'title': 'Notes ' + str(i)},
            {'pass': i == 3, 'evidence': 'Notes', 'feedback': 'Good' if i == 3 else 'Be specific.'}))

        def command():
            fake.reply = next(replies)
            args = fake.command()
            # The shared one-turn fixture reuses its turn ID. Give each synthetic
            # turn a distinct receipt so the real audit can check the full run.
            args[-1] = args[-1].replace('"u"', '"u%d"' % fake.count())
            return args

        with patch.object(codex_adapter, '_command', command):
            window('start', graph=graph, inputs={'note':'Notes'}, grants=['inference'],
                   step=False, occurrence=key, callLimit=8)
            run = checkpoint()
            for revision in range(2):
                self.assertTrue(run['states']['review']['denied'])
                self.assertEqual(run['states']['draft']['revisions'], revision)
                window('action', id=key, command='revise', node='review',
                       token=run['states']['review']['token'], note='Use the review.')
                run = checkpoint()
        self.assertEqual(run['status'], 'failed')
        self.assertTrue(run['states']['review']['denied'])
        self.assertEqual(run['states']['draft']['revisions'], 2)
        self.assertEqual(run['callBudget']['used'], 6)
        self.assertEqual(fake.count(), 7)
        grant = foreground_store.folder() / ('run-' + key + '.json')
        old_grant = grant.read_bytes()
        self.assertEqual(foreground_access.token(host, key), case.old)

        fake.mode = 'disconnect'
        request = dict(graph=examples.library()[0], intent='Rename this graph.', mode='codex')
        builder = window('build-preview', **request)
        with self.assertRaises(codex_adapter.AdapterError) as failure:
            window('build', **request, ticket=builder['ticket'], material=builder['material'], confirmed=True)
        self.assertTrue(failure.exception.attempted)
        fake.mode = 'zero_event'
        self.assertEqual(fake.count(), 8)
        self.assertIsNone(foreground_access.token(host, key))

        def review():
            return window('repair-preview', id=key, node='review', expected=run['events'][-1]['seq'])

        with patch.object(codex_adapter, '_process', side_effect=AssertionError('No probes during recovery')):
            with self.assertRaisesRegex(ValueError, 'on hold'):
                window('repair-apply', **payload(review()))
            self.assertEqual(review()['access'], 'interruption')
            self.assertEqual(window('read', id=key, display=True)['providerHold'], 'prior_attempt')
            host.confirm_manual = None
            before = window('manual-preview')
            self.assertEqual(before['phase'], 'sending')
            with self.assertRaisesRegex(ValueError, 'not confirmed'):
                window('manual-record', **recovery.ACK, ticket=before['ticket'])
            self.assertIsNone(foreground_access.token(host, key))
            host.confirm_manual = Mock(return_value=True)
            fresh = window('manual-preview')
            self.assertEqual(fresh['reference'], before['reference'])
            self.assertEqual(fresh['attempts'], 8)
            decision = window('manual-record', **recovery.ACK, ticket=fresh['ticket'])
            self.assertEqual((decision['outcome'], decision['usage']), ('unknown', 'unknown'))
            host.confirm_manual.assert_called_once_with(dict(attempts=8, reference=fresh['reference']))
            self.assertEqual(grant.read_bytes(), old_grant)
            self.assertEqual(checkpoint(), run)
            self.assertTrue(foreground_access.token(host, key))
            info = review()
            self.assertEqual(info['access'], 'ready')
            self.assertFalse(window('read', id=key, display=True)['providerHold'])
            with patch.object(foreground_access, '_permitted', return_value=False):
                self.assertEqual(review()['access'], 'unverified')
                with self.assertRaisesRegex(ValueError, 'on hold'):
                    window('repair-apply', **payload(info, extra=True, note='No dispatch.'))
            self.assertEqual(checkpoint(), run)
            self.assertTrue(info['extra'])
            self.assertEqual(info['revisions'], 2)
            self.assertEqual(info['target'], 'draft')
            with self.assertRaisesRegex(ValueError, 'one more revision'):
                window('repair-apply', **payload(info, extra=False))
            self.assertEqual(checkpoint(), run)

        approved = payload(info, extra=True, note='Revise this title only.')
        with patch.object(codex_adapter, '_command', command):
            result = window('repair-apply', **approved)
            self.assertEqual(result, dict(id=key, target='draft', paused=False))
            final = checkpoint()
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['states']['draft']['revisions'], 3)
        self.assertEqual(final['callBudget'], dict(initial=8, maximum=8, used=8))
        self.assertEqual(final['events'][:len(run['events'])], run['events'])
        self.assertEqual(sum(e.get('extra') is True for e in final['events']), 1)
        self.assertEqual(grant.read_bytes(), old_grant)
        audit.trace(final, engine._Plan(final['graph']))
        with self.assertRaises(ValueError):
            window('repair-apply', **approved)
        self.assertEqual(checkpoint(), final)
        self.assertEqual(fake.count(), 10)
        fake.check_closed()
