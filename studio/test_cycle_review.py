"""Exercise the conversation handoff without selecting a live provider or workspace."""
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import cycle_review
from examples import cycle, node
import graph
import privacy


TITLE = Path(__file__).resolve().parent.parent / 'examples/portable/title.json'


def corrected():
    # Keep the latest decision. A withdrawn request must never reach delivery.
    return cycle('Notice approval', [
        node('notice', 'Public notice', 'input', 0),
        node('ready', 'Cleared for review', 'input', 0, 340, 'boolean'),
        node('trim', 'Clean notice', 'script', 1, op='trim', arg=''),
        node('check', 'Require content', 'check', 2, op='nonempty', arg=''),
        node('eligible', 'Cleared notice', 'script', 3, out='object', op='collect', arg=''),
        node('gate', 'Editor decision', 'human', 4, out='object', prompt='Review the exact notice.'),
        node('return', 'Return to author', 'script', 2, 340, 'boolean', op='identity', arg=''),
    ], [('notice', 'trim'), ('trim', 'check'), ('check', 'eligible', 'notice'),
        ('ready', 'eligible', 'cleared', 'only-true'), ('eligible', 'gate'),
        ('ready', 'return', 'withdrawn', 'only-false')])


class Review(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.home = Path(private.name).resolve()
        self.provider = Mock(side_effect=AssertionError('No model invocation'))
        self.draft = graph.loads(TITLE.read_bytes())
        self.pin = graph.digest(self.draft)

    def test_exact_candidate_in_window_with_pins_and_no_admission(self):
        studio = app.Studio(self.home, self.provider)
        self.addCleanup(studio.stop)
        for current in (self.draft, corrected()):
            raw = json.dumps(current, ensure_ascii=True, indent=4)
            fields = dict(raw=raw, expected=graph.digest(current))
            with self.assertRaises(ValueError):
                studio.request('review-cycle', fields)
            response = studio.request('review-cycle', fields, local_log=True)
            self.assertEqual(current, response['graph'])
            report = response['report']
            self.assertEqual(graph.digest(current), report['digest'])
            self.assertEqual(graph.effects(current), report['effects'])
            self.assertNotIn('blocker', report)
            self.assertEqual([], report['resources'])
            for extra in [dict(expected=None), dict(raw=current), dict(local=True)]:
                with self.assertRaises(ValueError):
                    studio.request('review-cycle', dict(fields, **extra), local_log=True)
        self.assertEqual(['gate'], [row['node'] for row in report['plan']['gates']])
        self.assertFalse(list(studio.library.iterdir()))
        self.assertFalse(list(studio.runs.iterdir()))
        self.provider.assert_not_called()

    def test_same_name_version_changed_child_repin_and_position(self):
        amended = copy.deepcopy(self.draft)
        old, child = amended['packages'].popitem()
        child['nodes'][0]['label'] = 'A different source'
        amended['packages'][old] = child
        with self.assertRaises(ValueError):
            cycle_review.review(graph.encode(amended))
        amended['packages'] = {graph.digest(child): child}
        amended['nodes'][1]['config']['pin'] = graph.digest(child)
        cycle_review.review(graph.encode(amended))
        with self.assertRaisesRegex(ValueError, 'differs'):
            cycle_review.review(graph.encode(amended), self.pin)
        self.draft['nodes'][0]['x'] += 1
        with self.assertRaisesRegex(ValueError, 'differs'):
            cycle_review.review(graph.encode(self.draft), self.pin)

    def test_nested_sensitive_material_rejected_before_other_diagnostics(self):
        inside = next(iter(self.draft['packages'].values()))
        inside['name'] = 'gh' + 'p_' + 'fixtureOnly' * 3
        with self.assertRaises(privacy.Sensitive) as raised:
            cycle_review.review(graph.encode(self.draft))
        self.assertNotIn('fixture', str(raised.exception))

    def test_invalid_graph_numbers_size_encoding_and_digest(self):
        raw = TITLE.read_bytes()
        for v in ['x', '', self.pin[:12], self.pin.upper(), ' ' + self.pin, 0, True]:
            with self.assertRaises(ValueError):
                cycle_review.review(raw, v)
        for bad in (b'{"format":1,' + raw[1:], b'\xff', b' ' * graph.LIMIT + raw,
                    b'{"format":2}', b'{"format":NaN}'):
            with self.assertRaises(ValueError):
                cycle_review.review(bad)
        for number in [9007199254740992, 1.0, -0.0]:
            self.draft['nodes'][0]['x'] = number
            with self.assertRaises(ValueError):
                cycle_review.review(graph.encode(self.draft))

    def test_legacy_field_problem_cannot_enter_as_a_reviewed_draft(self):
        draft = cycle('Former field', [
            node('input', 'Input', 'input', 0),
            node('collect', 'Envelope', 'script', 1, out='object', op='collect', arg=''),
            node('field', 'Earlier field', 'script', 2, op='field', arg='old')],
            [('input', 'collect', 'current'), ('collect', 'field')])
        with self.assertRaises(graph.FieldProblem):
            cycle_review.review(graph.encode(draft), graph.digest(draft))

    def test_missing_tools_are_visible_and_no_setup_requested(self):
        draft = cycle('Public sources', [
            node('topic', 'Topic', 'input', 0),
            node('scout', 'Research', 'agent', 1, out='object', fields=['report'],
                 prompt='Collect evidence.', needs={'browser': 'required'})],
            [('topic', 'scout')])
        _, report = cycle_review.review(graph.encode(draft))
        self.assertEqual(report['resources'][0]['missing'], 'browser')
        self.assertIn('scout', report['blocker'])
        self.assertIn('inference', report['effects'])
        self.assertEqual(list(self.home.iterdir()), [])

    def test_effects_and_access_separate_from_declared_needs(self):
        dynamic = graph.loads((TITLE.parent / 'folders' / 'cycle.json').read_bytes())
        step = next(n for n in dynamic['nodes'] if n['kind'] == 'dynamic')
        step['config']['allowInference'] = True
        _, report = cycle_review.review(graph.encode(dynamic))
        self.assertEqual(report['plan']['calls'], [])
        self.assertIn('inference', report['effects'])
        explicit = dict(tools=['read_source'], instructions=[dict(id='studio/style', digest='e'*64)],
                        mcp=[dict(server='Books', registration='a'*64,
                                  tools=[dict(name='lookup', digest='d'*64)])])
        reader = cycle('Archive', [
            node('topic', 'Topic', 'input', 0),
            node('read', 'Read', 'agent', 1, out='object', fields=['facts'],
                 prompt='Read the selected source.', access=explicit)], [('topic', 'read')])
        _, report = cycle_review.review(graph.encode(reader))
        self.assertEqual([], report['resources'])
        self.assertTrue(report['needsOriginals'])
        self.assertEqual(report['access'], [dict(node='read', route='active', originals=['read_source'],
                                                instructions=['studio/style'], servers=['Books'], runTools=False)])
        self.assertFalse(any(self.home.iterdir()))

    def test_startup_does_not_open_an_existing_workspace_or_change_mismatched_file(self):
        before = self.home / 'existing'
        before.mkdir()
        (before / 'draft').write_text('keep')
        expected = self.home / 'new'
        path = self.home / 'candidate.json'
        path.write_bytes(graph.encode(self.draft))
        link = self.home / 'alias'
        link.symlink_to(path)
        args = ['app.py', '--no-open', '--review-digest']
        for tail in ([self.pin, '--home', str(expected)], [self.pin, '--open', str(path)],
                     [self.pin, '--open', str(path), '--home', str(before)],
                     [self.pin, '--open', str(link), '--home', str(expected)],
                     ['f' * 64, '--open', str(path), '--home', str(expected)],
                     [self.pin, '--open', str(path), '--home', str(expected), '--guarded-trial']):
            with patch.object(sys, 'argv', args + tail), patch.object(app, 'Studio') as studio, \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as failure:
                app.main()
            self.assertEqual(failure.exception.code, 2)
            studio.assert_not_called()
        self.assertFalse(expected.exists())
        self.assertEqual((before / 'draft').read_text(), 'keep')
        self.assertEqual(path.read_bytes(), graph.encode(self.draft))

    def test_successful_launch_binds_review_to_memory_not_later_file_changes(self):
        path = self.home / 'candidate.json'
        path.write_bytes(graph.encode(self.draft))
        base = self.home / 'new'
        args = ['app.py', '--no-open', '--review-digest', self.pin, '--open', str(path), '--home', str(base)]
        with patch.object(sys, 'argv', args), patch.object(app, 'Server') as server, \
                contextlib.redirect_stdout(io.StringIO()), patch.object(app.Studio, 'provider_info',
                return_value={'label':'Test'}):
            server.return_value.__enter__.return_value.server_port = 1234
            app.main()
            instance = server.return_value.__enter__.return_value.studio
            path.write_text('{}')
            state = instance.bootstrap()
        self.assertEqual(self.pin, state['reviewDigest'])
        self.assertEqual(self.draft, state['graphs'][0])
        self.assertEqual(0o700, base.stat().st_mode & 0o777)
        self.assertEqual([], list((base / 'cycles').iterdir()))
        self.assertEqual([], list((base / 'runs').iterdir()))


if __name__ == '__main__':
    unittest.main()
