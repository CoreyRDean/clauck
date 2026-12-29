"""Check the tour's embedded example against the same gate contract as a run."""

import unittest
from pathlib import Path

import gates
import graph


class LayoutTour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = (Path(__file__).parent / 'web' / 'layout-tour.js').read_text(encoding='utf-8')
        _, rest = source.split('/* fixture:start */')
        fixture, _ = rest.split('/* fixture:end */')
        cls.candidate = gates.prepare(**graph.loads(fixture))

    def test_questions(self):
        fields = {field['id']: field for field in gates.fields(self.candidate)}
        self.assertEqual(set(fields), {'pick', 'feedback'})
        pick, feedback = fields['pick'], fields['feedback']
        self.assertEqual((pick['kind'], pick['required']), ('choice', True))
        self.assertEqual({o['value']: o['source'] for o in pick['options']},
                         {'first': '/first', 'second': '/second', 'neither': ''})
        self.assertEqual((feedback['kind'], feedback['required']), ('paragraph', False))

    def test_answer_values(self):
        for pick in ('first', 'second', 'neither'):
            for feedback in (None, '', 'Keep the opening.\nShorten the ending.'):
                with self.subTest(pick=pick, feedback=feedback):
                    answer = gates.parse(self.candidate, dict(pick=pick, feedback=feedback))
                    self.assertEqual(answer, dict(pick=pick, feedback=feedback or None))

    def test_missing_choice_and_revision(self):
        for raw in (dict(feedback='Try again.'), dict(pick=None, feedback='Try again.'),
                    dict(pick='', feedback=None), dict(pick='revise', feedback=None),
                    dict(pick='revision', feedback=None), dict(pick='first', feedback=None, revise=True)):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                gates.parse(self.candidate, raw)
        corrected = dict(pick='neither', feedback='Try again.')
        self.assertEqual(gates.parse(self.candidate, corrected), corrected)


if __name__ == '__main__':
    unittest.main()
