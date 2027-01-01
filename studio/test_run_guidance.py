"""Run sheet edits can change one Agent in a private copy without saving it."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import app
from examples import cycle, node
import graph


def fixture():
    child = cycle('Draft', [node('text', 'Brief', 'input', 0),
                            node('author', 'Write', 'agent', 1, out='object',
                                 prompt='No tools.', fields=['text']),
                            node('body', 'Body', 'script', 2, op='field', arg='text'),
                            node('approve', 'Confirm', 'human', 3, prompt='Do you approve?')],
                  [('text', 'author'), ('author', 'body'), ('body', 'approve')])
    return cycle('Two drafts', [node('start', 'Brief', 'input', 0),
                                node('left', 'First', 'cycle', 1, pin=graph.digest(child)),
                                node('right', 'Second', 'cycle', 2, pin=graph.digest(child))],
                 [('start', 'left'), ('left', 'right')], [child])


class RunGuidance(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.studio = app.Studio(self.home, invoke=lambda *args: self.fail('Unexpected model request'))
        self.source = fixture()
        self.data = dict(graph=deepcopy(self.source), base=graph.digest(self.source), path=['left'],
                         node='author', prompt='Use the selected source reader. Cite passages.')

    def files(self):
        return {str(p):p.read_bytes() for p in self.home.rglob('*') if p.is_file()}

    def test_run_copy_keeps_sibling_and_decision_without_writing_or_starting(self):
        before = self.files()
        result = self.studio.request('run-instructions', self.data, local_log=True)
        self.assertEqual(self.files(), before)
        self.assertEqual(self.data['graph'], self.source)
        changed = graph.validate(result['graph'])
        self.assertEqual(graph.digest(changed), result['digest'])
        pin = self.source['nodes'][1]['config']['pin']
        fork = changed['nodes'][1]['config']['pin']
        self.assertNotEqual(pin, fork)
        self.assertEqual(changed['nodes'][2]['config']['pin'], pin)
        self.assertEqual(changed['packages'][pin], self.source['packages'][pin])
        nodes = deepcopy(self.source['packages'][pin]['nodes'])
        nodes[1]['config']['prompt'] = self.data['prompt']
        self.assertEqual(changed['packages'][fork]['nodes'], nodes)
        self.assertEqual(graph.effects(changed), graph.effects(self.source))
        child = self.source['packages'][pin]
        result = self.studio.request('run-instructions', dict(self.data, graph=child,
                                     base=pin, path=[]), local_log=True)
        self.assertEqual(result['graph']['nodes'], nodes)
        self.assertEqual(self.files(), before)

    def test_no_silent_edit_or_extra_permission(self):
        before = self.files()
        for change in [dict(node='approve'), dict(node='missing'), dict(path=['start']),
                       dict(prompt='   '), dict(prompt=True), dict(base='0'*64),
                       dict(access={'tools':['read_source']}), dict(path=None)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.studio.request('run-instructions', dict(self.data, **change), local_log=True)
        for op in ['run-instructions', 'initial-evidence']:
            with self.assertRaisesRegex(ValueError, 'Studio'):
                self.studio.request(op, self.data)
        self.assertEqual(self.files(), before)
