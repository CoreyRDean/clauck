"""A missing search term cannot authorize a branch or pass a check."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import app
import builder
import graph
from examples import cycle, node


def sample(kind, arg, op='contains'):
    step = node('find', 'Find', kind, 1, out='text' if kind == 'check' else 'boolean',
                op=op, arg='placeholder')
    g = cycle('Search', [node('text', 'Text', 'input', 0), step], [('text', 'find')])
    step['config']['arg'] = arg
    return g


class ContainsTests(unittest.TestCase):
    def test_blank_search_terms_never_pass(self):
        for kind in ('check', 'script'):
            for arg in ('', ' ', '\t\n', '\u00a0'):
                with self.subTest(kind=kind, arg=arg):
                    g = sample(kind, arg)
                    with self.assertRaisesRegex(ValueError, 'find.*Text to find'):
                        graph.compute(g['nodes'][1], {'text': 'green' + arg + 'apple'})
                    with self.assertRaisesRegex(ValueError, 'find.*Text to find'):
                        graph.validate(g)

    def test_literal_search_and_empty_equality(self):
        for kind in ('check', 'script'):
            for op, arg, yes, no in [('contains', ' green ', 'a green apple', 'green apple'),
                                     ('contains', 'Green', 'Green apple', 'green apple'),
                                     ('equals', '', '', ' ')]:
                with self.subTest(kind=kind, op=op, arg=arg):
                    step = graph.validate(sample(kind, arg, op))['nodes'][1]
                    result = graph.compute(step, {'text': yes})
                    if kind == 'check':
                        self.assertEqual(result, yes)
                        with self.assertRaisesRegex(ValueError, 'Find failed'):
                            graph.compute(step, {'text': no})
                    else:
                        self.assertIs(result, True)
                        self.assertIs(graph.compute(step, {'text': no}), False)

    def test_no_snapshot_run_or_model_attempt_until_corrected(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        invoke = Mock(side_effect=AssertionError('Unexpected model request'))
        studio = app.Studio(Path(home.name), invoke)
        self.addCleanup(studio.stop)
        g = sample('check', '')
        for action in ('validate', 'save', 'build-preview', 'start'):
            data = dict(graph=g)
            if action == 'build-preview':
                data.update(mode='codex', intent='Add approval')
            if action == 'start':
                data.update(inputs={'text': 'green apple'}, grants=[])
            with self.assertRaisesRegex(ValueError, 'find.*Text to find'):
                studio.request(action, data)
        invoke.assert_not_called()
        self.assertFalse(studio.previews)
        self.assertEqual([], list(studio.runs.iterdir()))
        self.assertEqual([], list(studio.library.iterdir()))
        g['nodes'][1]['config']['arg'] = 'green'
        self.assertEqual(studio.request('save', dict(graph=g))['digest'], graph.digest(g))

    def test_invalid_builder_result_cannot_be_retained(self):
        source = cycle('Draft', [node('text', 'Text', 'input', 0)], [])
        keep = Mock()
        for kind in ('check', 'script'):
            reply = dict(graph=graph.encode(sample(kind, ' ')).decode(), question='', summary='Added search')
            with self.assertRaisesRegex(builder.InvalidProposal, 'find.*Text to find'):
                builder.propose(source, 'Find green', lambda *_: (reply, {'simulated': True}), keep)
        keep.assert_not_called()
