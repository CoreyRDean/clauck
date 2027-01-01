"""Exercise the local history against synthetic checkpoints, never a live workspace."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import agent_catalog
import attempt_history
import engine
import test_agent_access as resources
import test_retry_once as retries
import test_run_repair as repair


class AttemptHistory(TestCase):
    def fixture(self, kind):
        case = kind()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def args(self, saved):
        return dict(id=saved['id'], digest=saved['digest'], seq=saved['events'][-1]['seq'])

    def test_named_skill_then_missing_file_is_not_current_access(self):
        c = self.fixture(resources.AgentAccess)
        saved = c.start()
        args = self.args(saved)
        with patch.object(agent_catalog, 'preview', side_effect=AssertionError('implicit read')):
            report = c.local('attempt-history', **args)
        self.assertTrue(report['checked'])
        self.assertTrue(report['attempts'][0]['selectionRecorded'])
        self.assertEqual((report['received'], report['simulated']), (1, 1))
        self.assertEqual(report['roles'], {'agent': 1})
        params = dict(args, node='agent')
        match = c.local('attempt-guidance', **params)
        self.assertEqual(match, dict(node='agent', seq=args['seq'], matches=[True]))
        (c.studio.home / 'agent-skills/draft.md').unlink()
        self.assertEqual(c.local('attempt-guidance', **params)['matches'], [False])
        self.assertEqual(c.local('attempt-history', **args), report)
        for text in ('Mint', 'Synthetic private', 'Label', 'studio/draft', c.pin['digest']):
            self.assertNotIn(text, str([match, report]))
        self.assertEqual(c.studio.engine.peek(saved['id']), saved)
        self.assertFalse(c.studio.agent_reviews)
        self.assertEqual(len(c.calls), 1)
        for field in ('accessBinding', 'request', 'configuration'):
            other = deepcopy(saved)
            next(e for e in other['events'] if e['event'] == 'inference')[field] = 'a' * 64
            with self.assertRaises(ValueError):
                attempt_history.describe(other)

    def test_only_the_local_window_can_check_exact_pins_at_a_current_start(self):
        c = self.fixture(resources.AgentAccess)
        paused = c.start(step=True)
        args = self.args(paused)
        self.assertEqual(c.local('attempt-history', **args)['attempts'], [])
        with patch.object(agent_catalog, 'preview', side_effect=AssertionError('unexpected file')):
            for op in ('attempt-history', 'attempt-guidance'):
                payload = dict(args, node='agent') if op == 'attempt-guidance' else args
                with self.assertRaises(ValueError):
                    c.studio.request(op, payload)
                for extra in [dict(seq=True), dict(seq=0), dict(digest='a'*64), dict(path='other')]:
                    with self.assertRaises(ValueError):
                        c.local(op, **dict(payload, **extra))
            for node in ['agent', 'note', 'agent/other', ['agent']]:
                with self.assertRaises(ValueError):
                    c.local('attempt-guidance', **args, node=node)
        (c.studio.home / 'agent-skills/draft.md').write_text('Modified')
        c.local('action', id=paused['id'], command='resume')
        c.studio.wait_for_work()
        with self.assertRaises(ValueError):
            c.local('attempt-history', **args)
        stopped = c.studio.engine.peek(paused['id'])
        report = c.local('attempt-history', **self.args(stopped))
        self.assertEqual((report['used'], report['received']), (1, 0))
        self.assertEqual(report['attempts'][0]['outcome'], 'resources')
        self.assertNotIn('selectionRecorded', report['attempts'][0])
        self.assertEqual(c.local('attempt-guidance', **self.args(stopped), node='agent')['matches'], [False])
        self.assertFalse(c.calls)

    def test_revisions_keep_original_attempts_and_review_checks(self):
        c = self.fixture(repair.Repair)
        saved = c.run_until_limit()
        report = c.host.request('attempt-history', self.args(saved), local_log=True)
        self.assertEqual(report['used'], saved['callBudget']['used'])
        self.assertEqual(report['roles'], dict(agent=3, review=6))
        self.assertEqual(report['kinds'], dict(first=1, revision=2, check=6))
        self.assertEqual([a['outcome'] for a in report['attempts']], ['reply', 'passed', 'failed']*3)
        self.assertNotIn('Work on it', str(report))
        for field in ['used', 'attempts']:
            broken = deepcopy(saved)
            (broken['callBudget'] if field == 'used' else broken['states']['draft'])[field] -= 1
            with self.assertRaises(ValueError):
                attempt_history.describe(broken)

    def test_a_recheck_only_counts_the_new_criterion(self):
        c = self.fixture(repair.Repair)
        c.setup_run(nested=True)
        c.apply(repair.payload(c.preview(key='stage/judge'), mode='recheck'))
        c.fail_review = False
        done = c.runtime.advance(c.key)
        report = attempt_history.describe(done)
        self.assertEqual(report['kinds'], dict(first=1, check=2, recheck=1))
        self.assertEqual([a.get('check') for a in report['attempts']], [None, 1, 2, 2])
        self.assertEqual(report['attempts'][-1]['node'], 'stage/judge')
        self.assertEqual(report['attempts'][-1]['outcome'], 'passed')

    def test_unknown_call_stays_uncertain_and_is_not_a_confirmed_reply(self):
        c = self.fixture(retries.RetryOnce)
        c.invoke.side_effect = [retries.refusal(), retries.refusal(), retries.refusal('timeout', True)]
        saved = c.run_to_limit()
        report = attempt_history.describe(saved)
        self.assertEqual(report['kinds'], dict(first=1, retry=2))
        self.assertEqual(report['attempts'][-1]['outcome'], 'uncertain')
        self.assertEqual(report['received'], 0)
        self.assertFalse(engine.retry_once_available(saved, 'write'))
        self.assertEqual(c.service.peek(c.rid), saved)
