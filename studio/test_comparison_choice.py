"""An explicit comparison choice and an unanswered question have distinct results."""
import tempfile
import unittest

from engine import Engine
import examples
import gates
import graph


class ComparisonChoice(unittest.TestCase):
    def compare(self, *, configured, required, selection):
        cycle = examples.compare()
        form = next(n for n in cycle['nodes'] if n['id'] == 'choose')['config']['form']
        pick = next(f for f in form['fields'] if f['id'] == 'pick')
        pick['required'] = required
        if configured:
            # The form author sets the label and the exact returned value.
            pick['options'].append(dict(label='Neither', value='NoMatch', detail='', source=''))
        expected = ['left', 'right'] + (['NoMatch'] if configured else [])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        engine = Engine(folder.name, self.fail)
        run_id = engine.create(cycle, dict(left='First', right='Second'), [])
        waiting = engine.advance(run_id)
        states = waiting['states']
        candidate = states['choose']['candidate']
        choices = next(f for f in gates.fields(candidate) if f['id'] == 'pick')
        self.assertEqual([o['value'] for o in choices['options']], expected)

        def submit(node, answers):
            item = states[node]
            engine.action(run_id, 'respond', node, item['token'],
                          candidate=graph.digest(item['candidate']), answers=answers)

        missing = dict(feedback=None)
        blank = dict(missing, pick=None)
        for draft in (missing, blank):
            gates.validate_draft(candidate, draft)
        rejected = [missing, dict(missing, pick='Neither'), dict(missing, pick='nomatch')]
        if required:
            rejected.append(blank)
        if not configured:
            rejected.append(dict(missing, pick='NoMatch'))
        for answer in rejected:
            with self.subTest(answer=answer):
                with self.assertRaises(ValueError):
                    gates.parse(candidate, answer)
                with self.assertRaises(ValueError):
                    submit('choose', answer)
                self.assertEqual(engine.read(run_id)['states']['choose'], states['choose'])

        response = dict(missing, pick=selection)
        self.assertEqual(gates.parse(candidate, response), response)
        submit('choose', response)
        submit('settings', dict(includeTitle=False, width=None))
        engine.advance(run_id)
        result = Engine(folder.name, self.fail).read(run_id)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['states']['record']['output']['choose'], response)

    def test_required_neither_is_an_explicit_answer(self):
        self.compare(configured=True, required=True, selection='NoMatch')

    def test_optional_null_remains_null(self):
        self.compare(configured=True, required=False, selection=None)

    def test_optional_neither_retains_the_configured_value(self):
        self.compare(configured=True, required=False, selection='NoMatch')

    def test_two_choices_do_not_imply_neither(self):
        self.compare(configured=False, required=True, selection='right')


if __name__ == '__main__':
    unittest.main()
