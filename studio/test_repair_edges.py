"""Repair edge cases on private temporary journals. No provider or live account."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import audit
import engine
import graph
import inspection
import packet
import run_repair
from examples import cycle, node


class RepairEdges(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.model = Mock(side_effect=AssertionError('Unexpected inference'))
        self.studio = app.Studio(Path(folder.name), self.model)
        self.addCleanup(self.studio.stop)
        self.service = self.studio.engine
        self.enqueue = Mock()
        self.studio.schedule = self.enqueue
        # Only synthetic adapter calls are possible here. No account checks.
        checking = patch.object(run_repair, '_authorization', return_value=None)
        checking.start()
        self.addCleanup(checking.stop)

    def start(self, steps, names, grants=()):
        graph_data = cycle('Repair', [node('source', 'Title', 'input', 0),
                                    node('trim', 'Trim', 'script', 1, op='trim', arg=''), *steps],
                           list(zip(['source', 'trim', *names], ['trim', *names])))
        self.rid = self.service.create(graph_data, dict(source='  Original  '), list(grants), call_limit=12)
        return self.service.advance(self.rid)

    def edit(self, key, value):
        run = self.service.peek(self.rid)
        identity = dict(id=self.rid, node=key, expected=run['events'][-1]['seq'])
        view = run_repair.request(self.studio, 'repair-preview', identity)
        return dict(identity, mode='edit', version=view['version'], snapshot=view['snapshot'],
                    note='Correct the title', raw=graph.encode(value).decode(), confirmed=True,
                    extra=False, query='', proof='')

    def apply(self, data):
        return run_repair.request(self.studio, 'repair-apply', data)

    def failed_review(self):
        def invoke(prompt, schema, cancel):
            data = graph.loads(prompt.splitlines()[-1])
            if 'criterion' in data:
                ok = data['criterion'] == 'First' or data['artifact']['title'] == 'Fixed'
                reply = {'pass': ok, 'evidence': data['artifact']['title'], 'feedback': 'Check text'}
            else:
                reply = {'title': 'Initial'}
            return reply, {'synthetic': True, 'callDigest': graph.digest(self.model.call_count)}
        self.model.side_effect = invoke
        return self.start([node('author', 'Draft', 'agent', 2, out='object', fields=['title'], prompt='Write'),
                           node('judge', 'Assess', 'review', 3, out='object', target='author',
                                criteria=['First', 'Second'])], ['author', 'judge'], ['inference'])

    def test_reject_oversize_direct_agent_input_before_invalidating(self):
        run = self.failed_review()
        self.assertEqual(run['status'], 'failed')
        request = self.edit('trim', 'é' * 33000)
        with self.assertRaisesRegex(ValueError, '64 KiB'):
            self.apply(request)
        self.assertEqual(self.service.peek(self.rid), run)
        self.enqueue.assert_not_called()
        self.assertEqual(self.model.call_count, 3)

    def test_interrupted_rereview_requires_explicit_recovery_then_acknowledgement(self):
        run = self.failed_review()
        self.apply(self.edit('judge', {'title': 'Fixed'}))
        invoke = self.model.side_effect

        def stop(prompt, schema, cancel):
            if graph.loads(prompt.splitlines()[-1]).get('criterion') == 'Second':
                raise SystemExit
            return invoke(prompt, schema, cancel)
        self.model.side_effect = stop
        with self.assertRaises(SystemExit):
            self.service.advance(self.rid)
        lost = self.service.peek(self.rid, activity=True)
        self.assertEqual(lost['callBudget']['used'], 5)
        with self.assertRaises(ValueError):
            self.edit('author', {'title': 'Changed'})
        self.service.recover(self.rid, lost['needsRecovery'])
        recovered = self.service.peek(self.rid)
        self.assertEqual(recovered['states']['judge']['status'], 'uncertain')
        self.assertEqual(len(recovered['states']['judge']['reviews']), 1)
        self.assertEqual(recovered['states']['author']['editedByOperator'], run['states']['author']['version'])
        self.service.action(self.rid, 'pause')
        with self.assertRaises(ValueError):
            self.edit('author', {'title': 'Unsafe'})
        token = recovered['states']['judge']['token']
        with self.assertRaises(ValueError):
            self.service.action(self.rid, 'retry', 'judge', token, '')
        self.service.action(self.rid, 'retry', 'judge', token, 'Acknowledge possible duplicate cost')
        self.service.action(self.rid, 'resume')
        self.model.side_effect = invoke
        final = self.service.advance(self.rid)
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['callBudget']['used'], 6)
        self.assertEqual(self.model.call_count, 6)
        packet.evidence(final)

    def test_second_correction_and_original_checkpoints_are_all_verified(self):
        self.start([node('verify', 'Exact title', 'check', 2, op='equals', arg='Final')], ['verify'])
        self.service.action(self.rid, 'pause')
        first = self.edit('trim', 'Middle')
        self.apply(first)
        second = self.edit('trim', 'Final')
        with self.assertRaises(ValueError):
            self.apply(dict(second, version=first['version']))
        self.apply(second)
        self.enqueue.assert_not_called()
        self.service.action(self.rid, 'resume')
        final = self.service.advance(self.rid)
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['states']['verify']['output'], 'Final')
        plan = engine._Plan(final['graph'])
        audit.trace(final, plan)
        packet.evidence(final)
        self.assertTrue(inspection.trace(final, plan)['trim']['verified'])
        versions = [e['previous']['output'] for e in final['events']
                    if e['event']=='invalidated' and e['node']=='trim']
        self.assertEqual(versions, ['Original', 'Middle'])
        for i in (0,1):
            for field in ('previousVersion', 'correction', 'version'):
                with self.subTest(edit=i, field=field):
                    broken = deepcopy(final)
                    [e for e in broken['events'] if e['event']=='amend'][i][field] = 'changed'
                    with self.assertRaises(ValueError):
                        audit.trace(broken, plan)
            broken = deepcopy(final)
            before = [e['previous'] for e in broken['events'] if e['event']=='invalidated' and e['node']=='trim']
            before[i]['output'] = 'Changed without confirmation'
            with self.assertRaises(ValueError):
                audit.trace(broken, plan)
        self.model.assert_not_called()

    def test_new_candidate_cannot_reuse_the_prior_approval(self):
        waiting = self.start([node('sign', 'Confirm', 'human', 2, prompt='Check title.'),
                              node('check', 'Exact title', 'check', 3, op='equals', arg='Fixed')],
                             ['sign', 'check'])
        self.assertEqual(waiting['status'], 'waiting')
        old = waiting['states']['sign']['token']
        self.service.action(self.rid, 'approve', 'sign', old)
        failed = self.service.advance(self.rid)
        self.assertEqual(failed['status'], 'failed')
        self.apply(self.edit('trim', 'Fixed'))
        pending = self.service.advance(self.rid)
        self.assertEqual(pending['status'], 'waiting')
        current = pending['states']['sign']['token']
        view = inspection.decision(pending, 'sign', current)
        self.assertEqual(view['candidate'], 'Fixed')
        self.assertEqual(view['previous']['value'], 'Original')
        with self.assertRaises(ValueError):
            self.service.action(self.rid, 'approve', 'sign', old)
        self.assertEqual(self.service.peek(self.rid), pending)
        self.service.action(self.rid, 'pause')
        with self.assertRaisesRegex(ValueError, 'reviewing'):
            self.edit('trim', 'Wait for this review')
        self.service.action(self.rid, 'approve', 'sign', current)
        self.service.action(self.rid, 'resume')
        final = self.service.advance(self.rid)
        self.assertEqual(final['status'], 'completed')
        packet.evidence(final)
        self.model.assert_not_called()

    def test_original_model_output_cannot_claim_an_operator_edit_or_source_check(self):
        self.model.side_effect = lambda *a, **kw: (
            {'title': 'Text'}, dict(synthetic=True, callDigest=graph.digest(1)))
        final = self.start([node('author', 'Draft', 'agent', 2, out='object',
                                 fields=['title'], prompt='Write')], ['author'], ['inference'])
        self.assertEqual(final['status'], 'completed')
        packet.evidence(final)
        for field in ('editedByOperator', 'reviewContext'):
            with self.subTest(field=field):
                forged = deepcopy(final)
                forged['states']['author'][field] = 'a'*64
                with self.assertRaises(ValueError):
                    packet.evidence(forged)

    def test_worker_queue_interruption_preserves_one_committed_correction(self):
        self.start([node('check', 'Exact title', 'check', 2, op='equals', arg='Final')], ['check'])
        data = self.edit('trim', 'Final')
        self.enqueue.side_effect = RuntimeError('Synthetic scheduler interruption')
        applied = self.apply(data)
        self.assertTrue(applied['queueFailed'])
        self.assertEqual(applied['id'], self.rid)
        saved = self.service.peek(self.rid)
        self.assertEqual(saved['status'], 'ready')
        self.assertEqual(sum(e['event']=='amend' for e in saved['events']), 1)
        with self.assertRaises(ValueError):
            self.apply(data)
        self.enqueue.assert_called_once()
        self.assertEqual(self.service.peek(self.rid), saved)
        reopened = engine.Engine(self.service.root, self.model)
        final = reopened.advance(self.rid, expected=saved['events'][-1]['seq'])
        self.assertEqual(final['status'], 'completed')
        packet.evidence(final)
        self.model.assert_not_called()
