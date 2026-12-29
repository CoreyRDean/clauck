"""Exercise the offline outing planner with an engine process restart."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import engine
import graph
import inspection


SAMPLES = Path(__file__).resolve().parents[1] / 'examples' / 'studio'
FIRST = 'Canal sketch walk · 70 min including travel both ways\nBring a pencil and sketchbook'
SECOND = 'Printmaking workshop · 140 min including travel both ways\nBring an apron'


def load(name):
    return graph.loads((SAMPLES / (name + '.json')).read_text(encoding='utf-8'))


def start(root):
    service = engine.Engine(root, None)
    rid = service.create(load('decision-desk'), load('inputs/decision-desk'), [])
    service.advance(rid)
    return rid


class DecisionDesk(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.service = engine.Engine(self.root, None)
        self.cycle = load('decision-desk')
        self.assertFalse(graph.effects(self.cycle))
        self.assertEqual(0, inspection.summary(self.cycle)['turns'])

    def test_choose_after_restart(self):
        for pick, expected in [('first', FIRST), ('second', SECOND)]:
            with self.subTest(pick=pick):
                # The process that calculated the two estimates exits at the form.
                rid = subprocess.check_output(
                    [sys.executable, '-B', '-c',
                     'from pathlib import Path\nfrom test_decision_desk import start\n'
                     'print(start(Path.home()))'], cwd=Path(__file__).resolve().parent,
                    env=dict(os.environ, HOME=str(self.root)), text=True).strip()
                run = self.service.read(rid)
                self.assertEqual('waiting', run['status'])
                self.assertNotIn('output', run['states']['plan'])
                gate = run['states']['choose']
                self.assertEqual({'first': FIRST, 'second': SECOND}, gate['candidate']['inputs'])
                answer = dict(pick=pick, departure='Saturday at 10 am')
                self.service.action(rid, 'respond', 'choose', gate['token'],
                                    candidate=graph.digest(gate['candidate']), answers=answer)
                done = engine.Engine(self.root, None).advance(rid)
                self.assertEqual('completed', done['status'])
                self.assertEqual('Leave Saturday at 10 am\n' + expected, done['states']['plan']['output'])

    def test_invalid_answers_leave_form_open(self):
        rid = start(self.root)
        gate = self.service.read(rid)['states']['choose']
        for pick, departure in [('third', 'Sunday'), ('first', '  ')]:
            with self.assertRaises(ValueError):
                self.service.action(rid, 'respond', 'choose', gate['token'],
                                    candidate=graph.digest(gate['candidate']),
                                    answers=dict(pick=pick, departure=departure))
        run = self.service.advance(rid)
        self.assertEqual('waiting', run['status'])
        self.assertEqual(gate, run['states']['choose'])
        self.assertNotIn('output', run['states']['plan'])

    def test_invalid_time_blocks_the_choice(self):
        for option, field, value, branch in [('optionA', 'eachWay', -1, 'first'),
                                             ('optionB', 'visit', 0, 'second')]:
            with self.subTest(option=option):
                inputs = load('inputs/decision-desk')
                inputs[option][field] = value
                rid = self.service.create(self.cycle, inputs, [])
                run = self.service.advance(rid)
                self.assertEqual('failed', run['states'][branch + '/checked']['status'])
                self.assertNotIn('candidate', run['states']['choose'])
                self.assertNotIn('output', run['states']['plan'])


if __name__ == '__main__':
    unittest.main()
