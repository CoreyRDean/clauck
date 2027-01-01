"""A pin repair must fit all required packages before Studio sends the request."""
import tempfile
import unittest
from pathlib import Path

import app
import builder
import graph
from examples import cycle, node


class PinSize(unittest.TestCase):
    def test_shared_pin_requires_both_versions_but_single_use_can_replace(self):
        calls = []

        def reply(prompt, schema, cancel):
            calls.append(prompt)
            body = graph.loads(prompt[len(builder.RULES):])
            draft = body['current']
            draft['nodes'][1]['config']['pin'] = body['requiredUpdate']['pin']
            return dict(graph=graph.encode(draft).decode(), summary='Updated', question=''), dict(simulated=True)

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        studio = app.Studio(Path(temp.name), reply)
        self.addCleanup(studio.stop)
        request = studio.request
        child = cycle('Check text', [
            node('text', 'Text', 'input', 0),
            node('ask', 'Confirm', 'human', 1, prompt='界' * 340000)
        ], [('text', 'ask')])
        new = dict(child, version='2.0.0')
        old_pin = request('save', dict(graph=child))['digest']
        new_pin = request('version-save', dict(previous=child, graph=new))['digest']
        parent = cycle('Review', [
            node('text', 'Text', 'input', 0),
            node('first', 'First', 'cycle', 1, pin=old_pin),
            node('second', 'Second', 'cycle', 2, pin=old_pin)
        ], [('text', 'first'), ('first', 'second')], [child])
        update = dict(id='first', pin=new_pin)
        data = dict(graph=parent, intent='Update the first step.', mode='codex', keep=True, update=update)
        info = request('update-preview', dict(graph=parent, **update))
        self.assertGreater(len(graph.encode(info['graph']['packages'])), graph.LIMIT)
        for op in ('build-check', 'build-preview', 'build'):
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, 'pinned.*2 MB'):
                request(op, data)
        self.assertFalse(studio.previews)
        self.assertFalse(calls)
        self.assertFalse(list(studio.proposals.iterdir()))

        data['graph'] = dict(parent, nodes=parent['nodes'][:2], edges=parent['edges'][:1])
        view = request('build-preview', data)
        result = request('build', dict(data, confirmed=True, ticket=view['ticket'], material=view['material']))
        self.assertEqual(calls, [view['prompt']])
        self.assertNotIn('界', view['prompt'])
        self.assertEqual(result['graph']['packages'], {new_pin: new})
        self.assertEqual(request('proposal', dict(receipt=result['receipt']))['graph'], result['graph'])
        self.assertFalse(list(studio.runs.iterdir()))
