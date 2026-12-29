"""Exercise the portable JSON files directly in the local Studio engine."""
import tempfile
import unittest
from pathlib import Path

import engine
import examples
import graph


SAMPLES = Path(__file__).resolve().parents[1] / 'examples' / 'studio'


def load(name):
    return graph.loads((SAMPLES / (name + '.json')).read_text(encoding='utf-8'))


class PortableSamples(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.engine = engine.Engine(self.root, self.fail)

    def start(self, name, inputs):
        cycle = load(name)
        self.assertFalse(graph.effects(cycle))
        self.rid = self.engine.create(cycle, inputs, [])
        return self.engine.advance(self.rid)

    def test_library_welcome_requires_current_approval(self):
        example, = [(g, sample) for g, sample in examples.entries() if g['name'] == 'Library welcome']
        self.assertEqual(load('library-welcome'), example[0])
        self.assertEqual(load('inputs/library-welcome'), example[1]['inputs'])
        run = self.start('library-welcome', {'name': '  River Library  '})
        self.assertEqual('waiting', run['status'])
        self.assertNotIn('output', run['states']['final'])
        gate = run['states']['review']
        self.assertEqual('Welcome to River Library!', gate['candidate'])
        token = gate['token']
        wrong = ('1' if token[0] == '0' else '0') + token[1:]
        with self.assertRaisesRegex(ValueError, 'stale gate token'):
            self.engine.action(self.rid, 'approve', 'review', wrong)
        self.assertEqual(run, self.engine.peek(self.rid))
        reopened = engine.Engine(self.root, self.fail)
        reopened.action(self.rid, 'approve', 'review', token)
        result = reopened.advance(self.rid)
        self.assertEqual('completed', result['status'])
        self.assertEqual('✓ Welcome to River Library!', result['states']['final']['output'])

    def test_library_welcome_stops_before_or_at_review(self):
        failed = self.start('library-welcome', {'name': 'River library'})
        self.assertEqual('failed', failed['states']['check']['status'])
        self.assertNotIn('candidate', failed['states']['review'])
        run = self.start('library-welcome', load('inputs/library-welcome'))
        self.engine.action(self.rid, 'reject', 'review', run['states']['review']['token'])
        rejected = self.engine.advance(self.rid)
        self.assertEqual('rejected', rejected['status'])
        self.assertNotIn('output', rejected['states']['final'])

    def test_library_welcome_requires_a_name_before_start(self):
        source = load('library-welcome')
        before = set(self.root.iterdir())
        for name in ('', '  ', '\t\n'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.engine.create(source, dict(name=name), [])
        self.assertEqual(before, set(self.root.iterdir()))
        self.assertEqual('waiting', self.start('library-welcome', dict(name='River Library'))['status'])

    def test_stamped_greeting(self):
        source = load('stamped-greeting')
        self.assertEqual([], graph.input_aliases(graph.validate(source)))
        run = self.start('stamped-greeting', load('inputs/stamped-greeting'))
        self.assertEqual('completed', run['status'])
        self.assertEqual('RIVER LIBRARY', run['states']['tidy']['output'])
        self.assertEqual('RIVER LIBRARY ★', run['states']['stamps:1/star']['output'])
        self.assertEqual('RIVER LIBRARY ★ ★', run['states']['stamps']['output'])
        self.assertEqual('Greetings from RIVER LIBRARY ★ ★', run['states']['greeting']['output'])

    def test_stamped_greeting_rejects_changed_child(self):
        source = load('stamped-greeting')
        stamp = next(n for n in source['nodes'] if n['id'] == 'stamps')
        child = source['packages'][stamp['config']['pin']]
        child['nodes'][-1]['config']['arg'] = '{text} !'
        graph.validate(child)
        before = set(self.root.iterdir())
        with self.assertRaisesRegex(ValueError, 'missing or changed package'):
            self.engine.create(source, load('inputs/stamped-greeting'), [])
        self.assertEqual(before, set(self.root.iterdir()))

    def test_resume_between_stamps(self):
        rid = self.engine.create(load('stamped-greeting'), {'place': '  River  '}, [])
        first, second = 'stamps:1/star', 'stamps:2/star'
        run = self.engine.advance(rid, step=True)
        for _ in range(len(run['states'])):
            if run['states'][first]['status'] == 'completed':
                break
            self.engine.action(rid, 'resume')
            run = self.engine.advance(rid, step=True)
        self.assertEqual('paused', run['status'])
        self.assertEqual('RIVER ★', run['states'][first]['output'])
        self.assertEqual('ready', run['states'][second]['status'])
        reopened = engine.Engine(self.root, self.fail)
        seq = run['events'][-1]['seq']
        with self.assertRaisesRegex(ValueError, 'checkpoint changed'):
            reopened.action(rid, 'resume', expected=seq - 1)
        self.assertEqual(run, reopened.advance(rid))
        reopened.action(rid, 'resume', expected=seq)
        done = reopened.advance(rid)
        self.assertEqual('completed', done['status'])
        self.assertEqual(run['states'][first], done['states'][first])
        self.assertEqual('RIVER ★', done['states']['stamps:2/text']['output'])
        self.assertEqual('Greetings from RIVER ★ ★', done['states']['greeting']['output'])
        self.assertEqual([1, 1], [done['states'][k]['attempts'] for k in (first, second)])

    def test_order_matters_even_with_matching_counts(self):
        for fixture, skip, report in [
            ('rehearsal', 'aligned', 'Check the cue IDs and order. Planned 5, rehearsed 5.'),
            ('match', 'different', 'All 5 cues match in order.'),
        ]:
            with self.subTest(fixture=fixture):
                run = self.start('cue-order', load('inputs/' + fixture))
                self.assertEqual('completed', run['status'])
                self.assertEqual('skipped', run['states'][skip]['status'])
                self.assertEqual(report, run['states']['report']['output'])

    def test_missing_cues_and_empty_plan(self):
        inputs = load('inputs/rehearsal')
        run = self.start('cue-order', dict(inputs, actual=[]))
        self.assertEqual('Check the cue IDs and order. Planned 5, rehearsed 0.',
                         run['states']['report']['output'])
        run = self.start('cue-order', dict(inputs, planned=[]))
        self.assertEqual('failed', run['states']['plan']['status'])
        self.assertNotIn('output', run['states']['report'])

    def test_resume_pending_checklist_and_approve(self):
        run = self.start('kit-return', load('inputs/return'))
        self.assertEqual('waiting', run['status'])
        self.assertNotIn('output', run['states']['slip'])
        gate = run['states']['verify']
        card = 'Print kit · Green 4\n1 roller, 2 stamps, 1 ink pad'
        self.assertEqual(card, gate['candidate'])
        resumed = engine.Engine(self.root, self.fail)
        resumed.action(self.rid, 'approve', 'verify', gate['token'])
        result = resumed.advance(self.rid)
        self.assertEqual('completed', result['status'])
        self.assertEqual('Contents checked\n' + card, result['states']['slip']['output'])

    def test_rejected_kit_has_no_slip(self):
        run = self.start('kit-return', {'code': 'A1'})
        gate = run['states']['verify']
        self.assertEqual('Sketch kit · Blue 2\n1 pencil roll, 1 eraser, 1 sketchbook', gate['candidate'])
        self.engine.action(self.rid, 'reject', 'verify', gate['token'])
        result = self.engine.advance(self.rid)
        self.assertEqual('rejected', result['status'])
        self.assertNotIn('output', result['states']['slip'])

    def test_unknown_kit_never_reaches_review(self):
        run = self.start('kit-return', {'code': 'C3'})
        self.assertEqual('failed', run['states']['lookup']['status'])
        self.assertNotIn('candidate', run['states']['verify'])
        self.assertNotIn('output', run['states']['slip'])


if __name__ == '__main__':
    unittest.main()
