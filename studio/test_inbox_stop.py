"""Inbox Stop uses synthetic temporary journals only. No providers or installed data."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import graph
import decisions
import window_routes
from examples import cycle, node


def sample(host, count=1, decision=False, passing=False):
    steps = [node('raw', 'Text', 'input', 0)]
    for i in range(count):
        steps.append(node('check'+str(i), 'Review '+str(i+1), 'check', 1, 100+150*i,
                          op='equals', arg='pass'))
    if decision:
        steps.append(node('wait', 'Question', 'human', 1, 650, prompt='Approve?'))
    graph = cycle('Identical name', steps, [('raw', n['id']) for n in steps[1:]])
    rid = host.engine.create(graph, {'raw': 'pass' if passing else 'unevaluated input'}, [])
    host.engine.advance(rid)
    return rid


def reviews(host):
    steps = [node('raw', 'Research topic', 'input', 0)]
    wires = []
    for i, label in enumerate(['academic', 'primary', 'counterevidence']):
        author, review = 'a'+str(i), 'r'+str(i)
        steps.extend([node(author, label.capitalize()+' sources', 'agent', 1, 100+150*i, out='object',
                           fields=['title'], prompt='Write a sample.'),
                      node(review, 'Review '+label+' leads', 'review', 2, 100+150*i, out='object',
                           target=author, criteria=['Citations', 'Relevance'])])
        wires.extend([('raw', author), (author, review)])
    definition = cycle('Research team', steps, wires)
    rid = host.engine.create(definition, {'raw': 'temporary'}, ['inference'], call_limit=10)

    def evaluate(prompt, schema, cancel):
        data = graph.loads(prompt.splitlines()[-1])
        result = {'pass': False, 'evidence': 'Synthetic', 'feedback': 'Verify sources.'} if (
            'criterion' in data) else {'title': 'Synthetic'}
        return result, {'synthetic': True, 'callDigest': graph.digest(prompt)}

    with patch.object(host.engine, 'invoke', side_effect=evaluate) as route:
        result = host.engine.advance(rid)
        assert result['status'] == 'failed' and route.call_count == 9
    return rid


class InboxStop(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.route = Mock(side_effect=AssertionError('unexpected dispatch'))
        self.host = app.Studio(Path(tmp.name), self.route)
        self.addCleanup(self.host.stop)
        self.service = self.host.engine

    def request(self, op='inbox', **data):
        return self.host.request(op, data, local_log=True)

    def target(self, rid):
        result = self.request()
        row = next(f for f in result['failures'] if f['id'] == rid)
        digest = next(r['digest'] for r in result['runs'] if r['id'] == rid)
        return dict(id=rid, expected=row['seq'],
                    inboxStop=dict(node=row['node'], reason=row['reason'], digest=digest))

    def stop(self, target):
        return self.request('action', command='cancel', note='Save this note', **target)

    def test_single_confirmed_run_in_six_removes_only_its_three_investigations(self):
        rid = sample(self.host, 3, True)
        others = [sample(self.host, 1, i == 0) for i in range(5)]
        done = sample(self.host, passing=True)
        before = self.request()
        self.assertEqual(len(before['failures']), 8)
        self.assertEqual(set(before['stoppable']), {rid, *others})
        self.assertNotIn('stoppable', self.host.request('inbox', {}))
        self.assertNotIn(done, before['stoppable'])
        saved = {r:self.service._path(r).read_bytes() for r in [*others, done]}
        original = self.service.peek(rid)
        target = self.target(rid)
        preview = self.request('inbox-stop-preview', **target)
        self.assertEqual(self.service.peek(rid), original)
        self.assertEqual(preview['started'], original['events'][0]['time'])
        self.assertEqual(preview['total'], 5)
        self.assertEqual(len(preview['steps']), 4)
        self.assertNotIn('unevaluated input', str(preview))
        self.assertNotIn('token', str(preview))
        self.assertEqual(self.stop(target), dict(id=rid))
        self.assertRaises(ValueError, self.stop, target)
        after = self.request()
        self.assertEqual(set(after['stoppable']), set(others))
        self.assertEqual(len(after['failures']), 5)
        self.assertEqual([i['id'] for i in after['items']], [others[0]])
        self.assertEqual({r:self.service._path(r).read_bytes() for r in saved}, saved)
        final = self.service.peek(rid)
        self.assertEqual(final['status'], 'cancelled')
        self.assertEqual(final['events'][:-1], original['events'])
        self.assertEqual(final['events'][-1]['note'], 'Save this note')
        self.assertEqual(final['states']['wait']['status'], 'cancelled')
        self.assertNotIn('token', final['states']['wait'])
        self.assertEqual(final['states']['check0'], original['states']['check0'])
        self.route.assert_not_called()

    def test_reviews_with_revision_tokens_keep_their_journal_after_stop(self):
        rid = reviews(self.host)
        target = self.target(rid)
        self.assertEqual(target['inboxStop']['reason'], 'revision')
        self.assertEqual(len(self.request()['failures']), 3)
        original = self.service.peek(rid)
        self.stop(target)
        self.assertEqual(self.request()['failures'], [])
        latest = self.service.peek(rid)
        for i in range(3):
            self.assertEqual(original['states']['r'+str(i)]['reviews'], latest['states']['r'+str(i)]['reviews'])
        self.route.assert_not_called()

    def test_wrong_row_wrong_occurrence_or_partial_identity_has_no_effect(self):
        rid = sample(self.host)
        target = self.target(rid)
        original = self.service._path(rid).read_bytes()
        self.assertRaises(ValueError, self.host.request, 'inbox-stop-preview', target)
        self.assertRaises(ValueError, self.host.request, 'action', dict(target, command='cancel', note=''))
        for bad in [dict(node='other'), dict(reason='blocked'), dict(digest='0'*64), dict(extra=True)]:
            altered = dict(target, inboxStop=dict(target['inboxStop'], **bad))
            self.assertRaises(ValueError, self.stop, altered)
        for expected in (None, True, -1, target['expected']+1):
            self.assertRaises(ValueError, self.stop, dict(target, expected=expected))
        self.assertRaises(ValueError, self.stop, dict(target, token='decision'))
        self.assertRaises(ValueError, self.request, 'action', command='halt-hard', note='', **target)
        self.assertEqual(original, self.service._path(rid).read_bytes())

    def test_queue_or_new_event_prevents_stop(self):
        rid = sample(self.host)
        target = self.target(rid)
        for state in ('attention', 'queued', 'waiting'):
            row = dict(id=rid, state=state)
            with patch.object(self.host.turns, 'for_run', return_value=row), \
                    patch.object(self.host.turns, 'rows', return_value=[row]):
                self.assertFalse(self.request()['stoppable'])
                self.assertRaises(ValueError, self.stop, target)
        self.service.action(rid, 'pause')
        self.assertRaises(ValueError, self.stop, target)
        self.assertEqual(self.service.peek(rid)['status'], 'paused')

    def test_event_just_after_review_is_checked_under_lock(self):
        rid = sample(self.host)
        target = self.target(rid)
        original = window_routes.stop_preview

        def intervening_edit(service, data):
            preview = original(service, data)
            self.service.action(rid, 'pause')
            return preview

        with patch.object(window_routes, 'stop_preview', side_effect=intervening_edit):
            with self.assertRaisesRegex(ValueError, 'Run changed'):
                self.stop(target)
        self.assertEqual(self.service.peek(rid)['status'], 'paused')
        self.assertRaises(ValueError, self.service.action, rid, 'cancel', expected=True)
        self.service.action(rid, 'cancel')  # legacy callers remain compatible

    def test_ineligible_results_and_unknown_effects(self):
        rid = sample(self.host)
        target = self.target(rid)
        run = self.service.peek(rid)
        for flag in ('needsRecovery', 'needsBaseline'):
            with patch.object(self.service, 'peek', return_value=dict(run, **{flag: True})):
                self.assertRaises(ValueError, self.stop, target)
        run['events'][1]['status'] = 'uncertain'
        with patch.object(self.service, 'peek', return_value=run):
            self.assertTrue(self.request('inbox-stop-preview', **target)['uncertain'])
        rows = decisions.failures(run)
        with patch('foreground_store.frozen', return_value=True):
            self.assertFalse(window_routes.stoppable(self.service, self.request()['runs'], rows+[dict(id=rid, reason='blocked')]))
