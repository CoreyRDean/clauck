"""Check decision windows without sleeping or calling a provider."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import engine
import graph
import packet
from examples import cycle, node


class DecisionWindow(unittest.TestCase):
    @patch('engine.time.time', return_value=100)
    def test_blank_window_has_no_deadline(self, clock):
        with tempfile.TemporaryDirectory() as home:
            service = engine.Engine(home, self.fail)
            plan = cycle('No deadline', [
                node('note', 'Note', 'input', 0),
                node('gate', 'Review', 'human', 1, prompt='Approve?')
            ], [('note', 'gate')])
            rid = service.create(plan, {'note': 'Draft'}, [])
            pending = service.advance(rid)['states']['gate']
            self.assertNotIn('expiresAt', pending)
            clock.return_value += 604801
            done = service.action(rid, 'approve', 'gate', pending['token'])
            self.assertEqual(done['status'], 'completed')

    def test_deadline_closes_both_kinds_of_decision(self):
        form = dict(version=1, mode='manual', instructions='', fields=[
            dict(id='ready', label='Ready?', kind='toggle', required=True, help='', source='', options=[])
        ])
        for command in ('approve', 'respond'):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as root:
                service = engine.Engine(Path(root), self.fail)
                config = dict(out='object', form=form) if command == 'respond' else {}
                definition = cycle('Decision', [
                    node('source', 'Text', 'input', 0),
                    node('gate', 'Decision', 'human', 1, prompt='Check this text.', expiresAfter=1, **config)
                ], [('source', 'gate')])
                key = service.create(definition, {'source': 'Amber'}, [])
                before = service.advance(key)
                gate = before['states']['gate']
                deadline, old = gate['expiresAt'], gate['token']
                answers = {'ready': False}
                payload = dict(candidate=graph.digest(gate['candidate']), answers=answers) if config else {}
                with patch('engine.time.time', return_value=deadline - 0.001):
                    with self.assertRaisesRegex(ValueError, 'still current'):
                        service.action(key, 'refresh', 'gate', old)
                with patch('engine.time.time', return_value=deadline):
                    for action in (command, 'reject'):
                        with self.assertRaisesRegex(ValueError, 'expired'):
                            service.action(key, action, 'gate', old, **(payload if action == command else {}))
                    self.assertEqual(service.peek(key), before)
                    renewed = service.action(key, 'refresh', 'gate', old)['states']['gate']
                    self.assertEqual(renewed['expiresAt'], deadline + 1)
                    self.assertEqual(renewed['candidate'], gate['candidate'])
                    with self.assertRaisesRegex(ValueError, 'stale gate token'):
                        service.action(key, command, 'gate', old, **payload)
                    service.action(key, command, 'gate', renewed['token'], **payload)
                    done = service.advance(key)
                    self.assertEqual(done['status'], 'completed')
                    self.assertEqual(done['states']['gate']['output'], answers if config else 'Amber')
                    self.assertEqual(service.read(key), done)

    @patch('engine.time.time', return_value=100)
    def test_resume_at_expiry_requires_new_review(self, clock):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runner = engine.Engine(Path(folder.name), self.fail)
        graph = cycle('Check title', [
            node('title', 'Title', 'input', 0),
            node('check', 'Review', 'human', 1, prompt='Use this title?', expiresAfter=10),
        ], [('title', 'check')])
        rid = runner.create(graph, {'title': 'Draft'}, [])
        initial = runner.advance(rid)['states']['check']
        old = initial['token']
        clock.return_value = 109
        runner.action(rid, 'pause')
        with self.assertRaisesRegex(ValueError, 'still current'):
            runner.action(rid, 'refresh', 'check', old)
        clock.return_value = 110
        runner.action(rid, 'resume')
        before = runner.peek(rid)
        self.assertEqual(before['states']['check'], initial)
        with self.assertRaisesRegex(ValueError, 'gate expired'):
            runner.action(rid, 'approve', 'check', old)
        self.assertEqual(runner.peek(rid), before)
        runner.action(rid, 'refresh', 'check', old)
        current = runner.peek(rid)['states']['check']
        self.assertEqual(current['candidate'], initial['candidate'])
        self.assertEqual(current['expiresAt'], 120)
        with self.assertRaisesRegex(ValueError, 'stale gate token'):
            runner.action(rid, 'approve', 'check', old)
        clock.return_value = 119
        runner.action(rid, 'approve', 'check', current['token'])
        final = runner.peek(rid)
        self.assertEqual(final['status'], 'completed')
        packet.evidence(final)

    @patch('engine.time.time', return_value=100)
    def test_delayed_return_and_renewal(self, clock):
        drafts = iter(('First', 'Second'))

        def infer(prompt, schema, cancel=None):
            return {'text': next(drafts)}, {'synthetic': True}

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runner = engine.Engine(folder.name, infer)
        workflow = cycle('Manual review', [
            node('source', 'Subject', 'input', 0),
            node('draft', 'Draft', 'agent', 1, out='object', prompt='Write', fields=['text']),
            node('check', 'Check', 'human', 2, out='object', prompt='Accept?', target='draft', expiresAfter=10)
        ], [('source', 'draft'), ('draft', 'check')])
        rid = runner.create(workflow, {'source': 'Note'}, ['inference'])
        first = runner.advance(rid)['states']['check']
        self.assertEqual(first['expiresAt'], 110)
        clock.return_value = 109
        runner.action(rid, 'revise', 'check', first['token'], 'Shorten it')
        clock.return_value = 150
        runner = engine.Engine(folder.name, infer)
        pending = runner.advance(rid)
        second = pending['states']['check']
        self.assertEqual(second['candidate'], {'text': 'Second'})
        self.assertEqual(second['expiresAt'], 160)
        with self.assertRaisesRegex(ValueError, 'stale gate token'):
            runner.action(rid, 'approve', 'check', first['token'])
        clock.return_value = 160
        for command in ('approve', 'reject', 'revise'):
            with self.subTest(command=command), self.assertRaisesRegex(ValueError, 'gate expired'):
                runner.action(rid, command, 'check', second['token'], 'Review again')
        self.assertEqual(runner.read(rid), pending)
        runner.action(rid, 'refresh', 'check', second['token'])
        renewed = runner.read(rid)['states']['check']
        self.assertEqual(renewed['expiresAt'], 170)
        self.assertNotEqual(renewed['token'], second['token'])
        clock.return_value = 169
        runner.action(rid, 'approve', 'check', renewed['token'])
        done = runner.advance(rid)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['states']['check']['output'], second['candidate'])
        packet.evidence(done)
