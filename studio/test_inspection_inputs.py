"""The raw form boundary must keep submitted text intact and reject invalid input."""
import unittest

import cli_human
import examples
import inspection


class RawInputTests(unittest.TestCase):
    def test_required_text_rejects_blank_and_keeps_original_whitespace(self):
        source = examples.node('topic', 'Topic', 'input', 0, required=True)
        g = {'nodes': [source, examples.node('notes', 'Notes', 'input', 1)]}
        raw = {'topic': '', 'notes': ''}
        for blank in ('', ' ', '\r\n\t', '\u2003\u00a0'):
            raw['topic'] = blank
            with self.subTest(blank=blank), self.assertRaises(ValueError):
                inspection.parse_inputs(g, raw)
        raw['topic'] = '  first\r\nsecond  '
        self.assertEqual(inspection.parse_inputs(g, raw), raw)

    def test_legacy_text_names_and_type_errors(self):
        g = {'nodes': [examples.node('value', 'Input', 'input', 0)]}
        for value in ('', '\t', 'null', ' 42 '):
            self.assertEqual(inspection.parse_inputs(g, {'value': value}), {'value': value})
        for raw in ({}, {'extra': 'foo', 'value': ''}, {'other': 'foo'}):
            with self.assertRaisesRegex(ValueError, '^Check the input names$'):
                inspection.parse_inputs(g, raw)
        with self.assertRaisesRegex(ValueError, '^Expected input text$'):
            inspection.parse_inputs(g, {'value': False})
        for kind, wrong in [('boolean', '1'), ('number', 'true'), ('array', '{}'), ('object', '[]')]:
            g['nodes'][0]['out'] = kind
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, '^value requires ' + kind + '$'):
                inspection.parse_inputs(g, {'value': wrong})

    def test_json_checks_still_run_before_input_constraints(self):
        g = {'nodes': [examples.node('rows', 'Rows', 'input', 0, out='object')]}
        for text in ('{"a":1,"a":2}', '{"count":9007199254740992}', '{"count":NaN}', '{'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, '^Invalid JSON in rows'):
                inspection.parse_inputs(g, {'rows': text})
        self.assertEqual(inspection.parse_inputs(g, {'rows': '{"count":0}'}), {'rows': {'count': 0}})

    def test_summary_names_only_the_inputs_that_require_nonblank_text(self):
        g = examples.cycle('Topics', [examples.node('topic', 'Topic', 'input', 0, required=True),
                                      examples.node('notes', 'Notes', 'input', 1)],
                           [])
        report = dict(plan=inspection.summary(g), effects=[], digest='example')
        summary = cli_human.render('validate', report, cycle=g)
        self.assertIn('Enter nonblank text for topic.', summary.splitlines())
        g['nodes'][0]['config'] = {}
        self.assertNotIn('nonblank', cli_human.render('validate', report, cycle=g))

    def test_constraint_does_not_change_plan_shape(self):
        def plan(**config):
            g = examples.cycle('Simple', [examples.node('topic', 'Topic', 'input', 0, **config),
                                          examples.node('copy', 'Copy', 'script', 1, op='identity', arg='')],
                               [('topic', 'copy')])
            return inspection.summary(g)

        self.assertEqual(plan(required=True), plan())
