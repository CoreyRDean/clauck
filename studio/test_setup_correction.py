"""Synthetic source waits and explicit replacement runs. No file reader or provider."""
from copy import deepcopy
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

import app

import engine
import evidence_requests
import evidence_scope
from examples import cycle, node


OLD, NEW = 'a' * 32, 'b' * 32
PATH = '/mock/brief.txt'
ORIGINAL = dict(brief='Inspect ' + PATH)
CORRECTED = dict(brief='Use the supplied summary only.')
REQUEST = dict(origin=evidence_requests.origin(PATH), target='answer', stage='requested')


def workflow(sibling=None):
    nodes = [node('brief', 'Brief', 'input', 0),
             node('answer', 'Answer', 'agent', 1, out='object',
                  prompt='Summarize the brief.', fields=['summary'])]
    wires = [('brief', 'answer')]
    if sibling:
        nodes.append(sibling)
        wires.append(('brief', 'other'))
    return cycle('Source correction', nodes, wires)


class SetupCorrection(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.calls = []
        self.runtime = engine.Engine(self.root, self.answer)

    def answer(self, prompt, schema, cancel):
        self.calls.append(prompt)
        return dict(summary='Synthetic answer'), dict(synthetic=True, tools=False)

    def original(self, limit, key=OLD, sibling=None, stage='requested'):
        return self.runtime.create_once(workflow(sibling), ORIGINAL, ['inference'], key,
                                        call_limit=limit, source_requests=[dict(REQUEST, stage=stage)])

    def wait(self, limit):
        self.assertEqual(self.original(limit), (OLD, True))
        waiting = self.runtime.advance(OLD)
        self.assertEqual(waiting['status'], 'waiting')
        self.assertEqual([e['event'] for e in waiting['events']],
                         ['created', 'evidence-scope', 'started', 'completed', 'settled'])
        self.assertEqual(waiting['events'][2]['node'], 'brief')
        self.assertEqual(waiting['states']['answer']['attempts'], 0)
        self.assertEqual(waiting['callBudget']['used'], 0)
        self.assertEqual(self.calls, [])
        return waiting

    def test_requested_only_at_both_ceilings_and_immediate_cancel(self):
        for limit in (0, 2):
            with self.subTest(limit=limit):
                key = str(limit) * 32
                self.original(limit, key)
                # The reservation alone can already say waiting, before Input ran.
                self.assertFalse(evidence_scope.setup_only(self.runtime.peek(key)))
                waiting = self.runtime.advance(key)
                self.assertTrue(evidence_scope.setup_only(waiting))
                self.runtime.action(key, 'cancel', expected=waiting['events'][-1]['seq'])
                stopped = engine.Engine(self.root, self.answer).peek(key)
                self.assertTrue(evidence_scope.setup_only(stopped))
                self.assertEqual(stopped['events'][:-1], waiting['events'])
        self.assertEqual(self.calls, [])

    def test_correction_fresh_occurrence_late_original_and_duplicate(self):
        waiting = self.wait(1)
        expected = waiting['events'][-1]['seq']
        with self.assertRaisesRegex(ValueError, 'Run changed'):
            self.runtime.action(OLD, 'cancel', expected=expected - 1)
        self.assertEqual(self.runtime.peek(OLD), waiting)
        self.runtime.action(OLD, 'cancel', expected=expected)
        stopped = self.runtime.peek(OLD)
        self.assertEqual(stopped['status'], 'cancelled')
        self.assertEqual(stopped['events'][:-1], waiting['events'])
        self.assertEqual(stopped['events'][-1]['event'], 'cancel')
        saved = (self.root / (OLD + '.json')).read_bytes()
        self.runtime = engine.Engine(self.root, self.answer)
        with self.assertRaisesRegex(ValueError, 'occurrence conflicts'):
            self.runtime.create_once(workflow(), CORRECTED, ['inference'], OLD, call_limit=1)
        with self.assertRaisesRegex(ValueError, 'occurrence conflicts'):
            self.runtime.create_once(workflow(), ORIGINAL, ['inference'], OLD, call_limit=1)
        self.assertEqual(self.original(1), (OLD, False))
        self.assertEqual(self.runtime.advance(OLD, expected=expected), stopped)
        self.assertFalse(self.calls)
        for first in (True, False):
            self.assertEqual(self.runtime.create_once(workflow(), CORRECTED, ['inference'], NEW,
                                                     call_limit=1), (NEW, first))
            result = self.runtime.advance(NEW)
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(result['callBudget']['used'], 1)
            self.assertFalse(evidence_scope.latest(result))
        self.assertEqual(len(self.calls), 1)
        self.assertIn(CORRECTED['brief'], self.calls[0])
        self.assertNotIn(PATH, self.calls[0])
        self.assertEqual((self.root / (OLD + '.json')).read_bytes(), saved)

    def test_zero_ceiling_on_replacement_still_blocks_inference(self):
        waiting = self.wait(0)
        self.runtime.action(OLD, 'cancel', expected=waiting['events'][-1]['seq'])
        self.runtime.create_once(workflow(), CORRECTED, ['inference'], NEW, call_limit=0)
        result = self.runtime.advance(NEW)
        self.assertEqual(result['status'], 'limited')
        self.assertEqual(result['callBudget']['used'], 0)
        self.assertEqual(self.calls, [])
        self.assertFalse(evidence_scope.setup_only(result))

    def test_intervening_actions_invalidate_stale_stop_even_without_calls(self):
        waiting = self.wait(2)
        expected = waiting['events'][-1]['seq']
        self.runtime.action(OLD, 'pause')
        self.runtime.action(OLD, 'resume')
        current = self.runtime.peek(OLD)
        self.assertEqual(current['status'], 'waiting')
        with self.assertRaisesRegex(ValueError, 'Run changed'):
            self.runtime.action(OLD, 'cancel', expected=expected)
        self.assertEqual(self.runtime.peek(OLD), current)
        self.assertFalse(self.calls)
        self.assertFalse(evidence_scope.setup_only(current))
        self.runtime.action(OLD, 'cancel', expected=current['events'][-1]['seq'])
        self.assertFalse(evidence_scope.setup_only(self.runtime.peek(OLD)))

    def test_waiting_does_not_erase_other_work_or_decisions(self):
        siblings = [node('other', 'Local', 'script', 1, 400, op='trim', arg=''),
                    node('other', 'Second', 'agent', 1, 400, 'object', fields=['summary'], prompt='Summarize.'),
                    node('other', 'Approve', 'human', 1, 400, prompt='Keep it?')]
        for index, sibling in enumerate(siblings, 1):
            with self.subTest(kind=sibling['kind']):
                key = str(index) * 32
                self.original(2, key, sibling)
                run = self.runtime.advance(key)
                if sibling['kind'] == 'human':
                    self.runtime.action(key, 'approve', 'other', run['states']['other']['token'])
                    run = self.runtime.advance(key)
                self.assertEqual(run['status'], 'waiting')
                self.assertEqual(run['states']['other']['status'], 'completed')
                self.assertFalse(evidence_scope.setup_only(run))
                self.runtime.action(key, 'cancel', expected=run['events'][-1]['seq'])
                self.assertFalse(evidence_scope.setup_only(self.runtime.peek(key)))
        self.assertEqual(len(self.calls), 1)

    def test_other_dispositions_and_unknown_or_foreign_history(self):
        waiting = self.wait(1)
        for stage, key in [('deferred', 'd' * 32), ('declined', 'e' * 32)]:
            self.original(1, key, stage=stage)
            self.assertFalse(evidence_scope.setup_only(self.runtime.advance(key)))
        for name, change in [
            ('foreign start', lambda r: r['events'][2].update(node='foreign')),
            ('nested input', lambda r: r['events'][2].update(node='child/brief')),
            ('unknown event', lambda r: r['events'][3].update(event='future-event')),
            ('missing settlement', lambda r: r['events'].pop()),
            ('missing source', lambda r: r['events'].pop(1)),
            ('attempted agent', lambda r: r['states']['answer'].update(attempts=1)),
            ('uncertain', lambda r: r.update(status='uncertain')),
            ('not cancelled by operator', lambda r: r.update(status='cancelled')),
        ]:
            with self.subTest(name=name):
                changed = deepcopy(waiting)
                change(changed)
                self.assertFalse(evidence_scope.setup_only(changed))
        self.assertEqual(self.calls, [])


class SetupDisplay(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        env = patch.dict(os.environ, HOME=str(self.home), CODEX_HOME=str(self.home / 'unused'))
        env.start()
        self.addCleanup(env.stop)
        self.provider = Mock(side_effect=AssertionError('Unexpected model dispatch'))
        self.studio = self.window()
        self.tools = dict(confirmed=True, policy=dict(files=True, web=True, calls=8, kib=64),
                          terms=['shade trees'], research=dict(topic='Which trees provide shade?',
                          agents={'answer': 'general'}, limit=2, approved=True))

    def window(self):
        studio = app.Studio(self.home / 'studio', invoke=self.provider)
        self.addCleanup(studio.stop)
        return studio

    def start(self, limit=3):
        payload = dict(graph=workflow(), inputs=ORIGINAL, occurrence=OLD, grants=['inference'],
                       sourceRequests=[REQUEST], callLimit=limit, workTools=deepcopy(self.tools))
        self.assertTrue(self.studio.request('start', payload, local_log=True)['created'])
        self.studio.wait_for_work()
        self.assertFalse(self.studio.errors)
        self.assertNotIn(OLD, self.studio.active)
        self.assertIsNone(self.studio.turns.for_run(OLD))
        self.provider.assert_not_called()

    def display(self, studio=None, *, local=True, display=True):
        return (studio or self.studio).request('read', dict(id=OLD, display=display, replayInputs=True),
                                               local_log=local)

    def test_cancel_keeps_choices_in_this_window_only(self):
        self.start()
        before = self.display()
        self.assertEqual(before['status'], 'waiting')
        self.assertTrue(before['setupCorrection'])
        self.assertEqual(before['workTools'], self.tools['policy'])
        self.assertEqual(before['publicResearch'], self.tools['research'])
        self.assertEqual(before['publicTerms'], self.tools['terms'])
        self.assertEqual(before['callBudget'], dict(initial=3, maximum=3, used=0))
        self.assertEqual(before['replayInputs'], ORIGINAL)
        for private in (self.display(local=False), self.display(display=False)):
            self.assertFalse({'workTools','workRevision','publicTerms','publicResearch','setupCorrection'} & private.keys())
        self.studio.request('action', dict(id=OLD, command='cancel', expected=before['events'][-1]['seq']),
                            local_log=True)
        after = self.display()
        self.assertEqual(after['status'], 'cancelled')
        for field in ('setupCorrection','workTools','workRevision','publicTerms','publicResearch',
                      'callBudget','replayInputs'):
            self.assertEqual(after[field], before[field], field)
        # No window grant should be copied into another Studio instance.
        fresh = self.display(self.window())
        self.assertTrue(fresh['setupCorrection'])
        self.assertEqual(fresh['callBudget'], before['callBudget'])
        self.assertFalse({'workTools','workRevision','publicTerms','publicResearch'} & fresh.keys())
        self.provider.assert_not_called()

    def test_extra_journal_keys_cannot_supply_access_or_eligibility(self):
        self.start(0)
        self.studio.request('action', dict(id=OLD, command='pause'), local_log=True)
        path = self.studio.engine._path(OLD)
        # Store a consistent synthetic checkpoint with untrusted old display keys.
        with engine._lock(path.with_suffix('.lock')):
            run, _ = self.studio.engine._checked(path)
            run.update(workTools=dict(self.tools['policy'], calls=64), workRevision='fake',
                       publicTerms=['other'], publicResearch=dict(self.tools['research'], topic='Other'),
                       setupCorrection=True)
            engine._checkpoint(path, run)
        current = self.display()
        self.assertNotIn('setupCorrection', current)
        self.assertEqual(current['workTools'], self.tools['policy'])
        self.assertEqual(current['publicTerms'], self.tools['terms'])
        self.assertEqual(current['publicResearch'], self.tools['research'])
        self.assertNotEqual(current['workRevision'], 'fake')
        fresh = self.display(self.window())
        self.assertFalse({'setupCorrection','workTools','workRevision','publicTerms','publicResearch'} & fresh.keys())
        self.provider.assert_not_called()

    def test_busy_or_unresolved_checkpoint_never_offers_correction(self):
        self.start(0)
        baseline = self.display()
        self.assertTrue(baseline['setupCorrection'])
        self.assertEqual(baseline['callBudget'], dict(initial=0, maximum=0, used=0))
        with patch.dict(self.studio.active, {OLD: object()}):
            busy = self.display()
            self.assertTrue(busy['workerSettling'])
            self.assertNotIn('setupCorrection', busy)
        with patch.object(self.studio.turns, 'for_run', return_value=dict(state='queued', position=1)):
            queued = self.display()
            self.assertEqual(queued['queuedWork']['state'], 'queued')
            self.assertNotIn('setupCorrection', queued)
        with patch.dict(self.studio.errors, {OLD: 'Worker stopped'}):
            self.assertNotIn('setupCorrection', self.display())
        for marker in (dict(needsRecovery='a'*64), dict(needsBaseline='b'*64), dict(status='uncertain')):
            with self.subTest(marker=marker):
                observed = self.studio.engine.peek(OLD)
                observed.update(marker)
                with patch.object(self.studio.engine, 'peek', return_value=observed):
                    self.assertNotIn('setupCorrection', self.display())
        with patch.object(app.provider_review, 'reason', return_value='prior_attempt'):
            self.assertNotIn('setupCorrection', self.display())
        self.assertEqual(self.display()['frame'], baseline['frame'])
        self.provider.assert_not_called()


if __name__ == '__main__':
    unittest.main()
