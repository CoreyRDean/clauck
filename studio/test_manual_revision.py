"""A manual choice returns its configured value even after a revision."""
from pathlib import Path
import tempfile
import unittest

import engine
import examples
import gates
import inspection


class ManualRevision(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []

        def draft(prompt, schema, cancel):
            self.calls.append(prompt)
            return dict(text='Version ' + str(len(self.calls))), {}

        self.runtime = engine.Engine(Path(folder.name), draft)
        self.cycle = examples.compare()
        nodes = {node['id']: node for node in self.cycle['nodes']}
        self.config = nodes['choose']['config']
        options = self.config['form']['fields'][0]['options']
        options[0]['value'] = '007'
        self.inputs = dict(left='Original', right='Alternative')

        self.cycle['nodes'].append(examples.node(
            'author', 'Write draft', 'agent', 1, out='object', prompt='Rewrite.', fields=['text']))
        for edge in self.cycle['edges']:
            if edge['from'] == 'left':
                edge.update(to='author')
        self.cycle['edges'].append({'from': 'author', 'to': 'choose', 'port': 'left',
                                    'type': 'object', 'when': 'always'})

    def waiting(self):
        run = self.runtime.advance(self.rid)
        self.assertEqual(run['status'], 'waiting')
        token = run['states']['choose']['token']
        return token, inspection.decision(run, 'choose', token)

    def test_choice_without_target_cannot_revise_or_approve(self):
        self.rid = self.runtime.create(self.cycle, self.inputs, ['inference'])
        token, view = self.waiting()
        self.assertFalse(view['canRevise'])
        self.assertIsNone(view['target'])
        before = self.runtime.read(self.rid)
        for command in ('revise', 'approve'):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.runtime.action(self.rid, command, 'choose', token, 'Change it')
        self.assertEqual(self.runtime.read(self.rid), before)
        self.assertEqual(len(self.calls), 1)

    def test_revise_author_then_return_choice_to_collector(self):
        self.config['target'] = 'author'
        self.rid = self.runtime.create(self.cycle, self.inputs, ['inference'])
        token, view = self.waiting()
        self.assertTrue(view['canRevise'])
        self.assertEqual(view['target'], 'author')
        self.assertEqual(view['candidate']['inputs']['left'], dict(text='Version 1'))
        run = self.runtime.read(self.rid)
        style = run['states']['settings']
        settings = inspection.decision(run, 'settings', style['token'])
        self.runtime.action(self.rid, 'respond', 'settings', style['token'],
                            candidate=settings['digest'],
                            answers=dict(includeTitle=False, width=0))
        self.runtime.action(self.rid, 'revise', 'choose', token, 'Shorten the opening.')
        new_token, revised = self.waiting()
        self.assertEqual(len(self.calls), 2)
        self.assertIn('Shorten the opening.', self.calls[-1])
        self.assertEqual(revised['candidate']['inputs']['left'], dict(text='Version 2'))
        self.assertNotEqual(new_token, token)
        self.assertNotEqual(revised['digest'], view['digest'])
        before = self.runtime.read(self.rid)
        for ticket, digest, pick in [(token, revised['digest'], '007'),
                                     (new_token, view['digest'], '007'),
                                     (new_token, revised['digest'], 'First draft')]:
            with self.subTest(ticket=ticket, digest=digest, pick=pick), self.assertRaises(ValueError):
                self.runtime.action(self.rid, 'respond', 'choose', ticket, candidate=digest,
                                    answers=dict(pick=pick, feedback=None))
        self.assertEqual(self.runtime.read(self.rid), before)
        values = gates.parse(revised['candidate'], dict(pick='007', feedback=''))
        self.runtime.action(self.rid, 'respond', 'choose', new_token,
                            candidate=revised['digest'], answers=values)
        done = self.runtime.advance(self.rid)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['states']['record']['output'],
                         dict(choose=dict(pick='007', feedback=None),
                              settings=dict(includeTitle=False, width=0)))
        self.assertEqual(len(self.calls), 2)


if __name__ == '__main__':
    unittest.main()
