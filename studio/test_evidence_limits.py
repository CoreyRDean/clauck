"""Budget holds describe the current saved branch. Synthetic invocation only."""
import copy
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest

import engine
import evidence_session
import packet
from examples import cycle, node


class EvidenceLimits(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []
        self.runtime = engine.Engine(Path(folder.name), self.answer)
        self.host = SimpleNamespace(engine=self.runtime, active=set(), stopping=False, selecting=False,
            turns=SimpleNamespace(for_run=lambda _: None), inbox=SimpleNamespace(cache={}),
            errors={}, mutex=threading.Lock())
        self.desk = evidence_session.Desk()
        graph = cycle('Review', [
            node('brief', 'Note', 'input', 0),
            node('other', 'Independent', 'script', 1, 440, op='trim', arg=''),
            node('draft', 'Draft', 'agent', 1, out='object', prompt='Draft', fields=['label']),
            node('review', 'Check', 'review', 2, out='object', target='draft', criteria=['Month', 'Spelling'])
        ], [('brief', 'draft'), ('draft', 'review'), ('brief', 'other')])
        self.key = self.runtime.create(graph, dict(brief=' July '), ['inference'], call_limit=2)
        self.first = self.runtime.advance(self.key)
        self.assertEqual(self.first['callHold']['node'], 'review')
        self.assertEqual(len(self.first['states']['review']['reviews']), 1)

    def answer(self, prompt, schema, cancel):
        self.calls.append(prompt)
        if 'pass' in schema['properties']:
            return {'pass': True, 'feedback': 'Simulated', 'evidence': 'July'}, dict(simulated=True)
        sources = json.loads(prompt.splitlines()[-1]).get('evidencePacket', [])
        return dict(label='July ' + ' '.join(s['citation'] for s in sources)), dict(simulated=True)

    def request(self, verb, **data):
        return self.desk.handle(self.host, dict(id=self.key, verb=verb, **data))

    def correct(self, stage='checked', source=''):
        selection = None if source else dict(kind='text' if stage == 'checked' else 'file',
            locator='July' if stage == 'checked' else '/mock/month.txt',
            ref='', excluded=[], depth='light', required=True)
        preview = self.request('propose', target='draft', source=source,
            seq=len(self.runtime.peek(self.key)['events']), spec=selection,
            purpose='inspect' if stage == 'checked' else stage)
        if stage == 'checked':
            opened = self.request('open', ticket=preview['ticket'], confirmed=True)
            preview = self.request('locate', ticket=opened['ticket'], name='Pasted text',
                                   offset=0, term='', size=64)
        self.request('apply', ticket=preview['ticket'], stage=stage, confirmed=True,
                     claim='', reason='July confirmed elsewhere')
        return self.runtime.peek(self.key)

    def test_old_review_token_cannot_extend_replaced_draft(self):
        before = self.first
        after = self.correct()
        self.assertEqual(after['callHold']['node'], 'draft')
        self.assertNotEqual(before['callHold']['token'], after['callHold']['token'])
        self.assertEqual(after['callBudget'], before['callBudget'])
        self.assertEqual(after['states']['other'], before['states']['other'])
        self.assertEqual(len(self.calls), 2)
        for fields in [dict(token=before['callHold']['token']),
                       dict(token=after['callHold']['token'], expected=before['events'][-1]['seq'])]:
            with self.assertRaises(ValueError):
                self.runtime.action(self.key, 'extend', add=1, **fields)
        self.assertEqual(self.runtime.peek(self.key), after)
        self.runtime.action(self.key, 'extend', add=1, token=after['callHold']['token'],
                            expected=after['events'][-1]['seq'])
        review = self.runtime.advance(self.key)
        self.assertEqual(review['callHold']['node'], 'review')
        self.assertFalse(review['states']['review'].get('reviews'))
        self.assertEqual(review['callBudget']['used'], 3)
        self.runtime.action(self.key, 'extend', add=2, token=review['callHold']['token'])
        done = self.runtime.advance(self.key)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['callBudget'], dict(initial=2, maximum=5, used=5))
        self.assertEqual(len(self.calls), 5)
        self.assertEqual(done['states']['other'], before['states']['other'])
        packet.evidence(done)
        bad = copy.deepcopy(done)
        next(e for e in bad['events'] if 'retiredHold' in e)['retiredHold'] = ''
        with self.assertRaisesRegex(ValueError, 'hold'):
            packet.evidence(bad)

    def test_evidence_wait_is_not_a_budget_request(self):
        waiting = self.correct('requested')
        self.assertEqual(waiting['status'], 'waiting')
        self.assertNotIn('callHold', waiting)
        source = next(e['source'] for e in waiting['events'] if e['event'] == 'evidence-scope')
        limited = self.correct('exception', source)
        self.assertEqual(limited['status'], 'limited')
        self.assertEqual(limited['callHold']['node'], 'draft')
        self.assertEqual(len(self.calls), 2)

    def test_pause_survives_and_only_resume_discovers_new_limit(self):
        self.runtime.action(self.key, 'pause')
        paused = self.correct()
        self.assertEqual(paused['status'], 'paused')
        self.assertNotIn('callHold', paused)
        self.runtime.action(self.key, 'resume')
        limited = self.runtime.advance(self.key)
        self.assertEqual(limited['callHold']['node'], 'draft')
        self.assertEqual(len(self.calls), 2)
