"""Failure navigation uses private, read-only projections of temporary journals."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import decisions
import engine
import graph
from examples import cycle, node


class FailureInbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.service = engine.Engine(home / 'runs', Mock(side_effect=AssertionError('Unexpected dispatch')))
        self.inbox = decisions.Inbox(home, self.service)

    def read(self):
        paths = list(self.service.root.glob('*.json'))
        before = [p.read_bytes() for p in paths]
        data = self.inbox.list(paths, [])
        self.assertEqual([p.read_bytes() for p in paths], before)
        self.assertEqual(data['warnings'], [])
        return data

    def test_parallel_nested_checks_are_distinct_and_closed_runs_disappear(self):
        child = cycle('Check', [
            node('raw', 'Text', 'input', 0),
            node('verify', 'Match', 'check', 1, op='equals', arg='expected')
        ], [('raw', 'verify')])
        parent = cycle('Repeat', [
            node('raw', 'Text', 'input', 0),
            node('round', 'Round', 'repeat', 1, pin=graph.digest(child), limit=2)
        ], [('raw', 'round')], [child])
        g = cycle('Two branches', [
            node('source', 'Source', 'input', 0),
            node('left', 'First', 'cycle', 1, pin=graph.digest(parent)),
            node('right', 'Second', 'cycle', 1, pin=graph.digest(parent)),
        ], [('source', 'left'), ('source', 'right')], [parent])
        rid = self.service.create(g, {'source': 'private text'}, [])
        run = self.service.advance(rid)
        data = self.read()
        self.assertEqual(data['items'], [])
        self.assertEqual(run['status'], 'failed')
        rows = data.get('failures', [])
        self.assertEqual(sorted(f['node'] for f in rows), ['left/round:1/verify', 'right/round:1/verify'])
        self.assertEqual(self.read(), data)
        for f in rows:
            self.assertEqual((f['id'], f['seq'], f['reason']), (rid, run['events'][-1]['seq'], 'failed'))
        self.assertNotIn('private text', str(data))
        self.service.action(rid, 'retry', rows[0]['node'], expected=rows[0]['seq'])
        remaining, = self.read()['failures']
        self.assertEqual(remaining['node'], rows[1]['node'])
        self.assertGreater(remaining['seq'], rows[1]['seq'])
        self.service.action(rid, 'cancel')
        self.assertEqual(self.read()['failures'], [])
        self.service.invoke.assert_not_called()

    def test_denied_step_survives_revisions_without_leaking_tokens_or_results(self):
        g = cycle('Review', [
            node('text', 'Text', 'input', 0),
            node('author', 'Draft', 'agent', 1, out='object', prompt='Write', fields=['name']),
            node('title', 'Title', 'script', 2, op='field', arg='name'),
            node('check', 'Check title', 'check', 3, op='equals', arg='required', target='author')
        ], [('text', 'author'), ('author', 'title'), ('title', 'check')])
        self.service.invoke = Mock(return_value=({'name': 'private value'}, {'synthetic': True}))
        rid = self.service.create(g, {'text': 'private input'}, ['inference'], call_limit=3)
        for i in range(3):
            run = self.service.advance(rid)
            row, = self.read()['failures']
            self.assertEqual((row['reason'], row['node'], row['label']), ('revision', 'check', 'Check title'))
            token = run['states']['check']['token']
            self.assertNotIn(token, str(row))
            self.assertNotIn('private', str(row))
            if i < 2:
                self.service.action(rid, 'revise', 'check', token, 'Try again')
                self.assertEqual(self.read()['failures'], [])
        self.assertEqual(self.service.invoke.call_count, 3)

    def test_a_refused_retry_preserves_the_uncertain_result_for_inspection_only(self):
        g = cycle('Label', [
            node('raw', 'Input', 'input', 0),
            node('name', 'Name', 'agent', 1, out='object', prompt='Name', fields=['name'])
        ], [('raw', 'name')])
        timeout = Exception('timeout')
        timeout.code, timeout.attempted = 'timeout', True
        refusal = Exception('prior_attempt')
        refusal.code, refusal.attempted = 'prior_attempt', False
        self.service.invoke = Mock(side_effect=[timeout, refusal])
        rid = self.service.create(g, {'raw': 'private input'}, ['inference'], call_limit=2)
        first = self.service.advance(rid)
        token = first['states']['name']['token']
        row, = self.read()['failures']
        self.assertEqual(row['reason'], 'uncertain')
        self.assertNotIn(token, str(row))
        self.service.action(rid, 'retry', 'name', token, 'Synthetic acknowledgement')
        self.service.advance(rid)
        blocked, = self.read()['failures']
        self.assertEqual(blocked['reason'], 'blocked')
        self.assertEqual(self.service.invoke.call_count, 2)

    def test_retry_limit_and_rejected_run(self):
        g = cycle('Branches', [
            node('raw', 'Input', 'input', 0),
            node('approval', 'Approve', 'human', 1, prompt='Approve?'),
            node('verify', 'Check', 'check', 1, op='equals', arg='expected'),
        ], [('raw', 'approval'), ('raw', 'verify')])
        rid = self.service.create(g, {'raw': 'private input'}, [])
        for i in range(engine.MAX_RETRIES + 1):
            run = self.service.advance(rid)
            data = self.read()
            ticket, = data['items']
            failed, = data['failures']
            self.assertEqual((ticket['node'], failed['node']), ('approval', 'verify'))
            if i < engine.MAX_RETRIES:
                self.assertEqual(failed['reason'], 'failed')
                self.service.action(rid, 'retry', 'verify', expected=failed['seq'])
        self.assertEqual(failed['reason'], 'exhausted')
        self.service.action(rid, 'reject', 'approval', run['states']['approval']['token'])
        self.assertEqual(self.read()['failures'], [])
        self.assertEqual(self.read()['items'], [])
