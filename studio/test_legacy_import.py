"""Synthetic, in-memory Markdown import checks."""
import hashlib
import json
import unittest
from unittest.mock import patch

import graph
import legacy
import legacy_import
import privacy


def decide(data, **edits):
    plan = legacy_import.preview(data)
    result = dict(sha256=plan['sha256'], name=plan['name'] or 'Worksheet',
                  prompt=plan['body'], fields=['summary', 'evidence'],
                  inputs=[item['name'] for item in plan['inputs']] or ['Observation'],
                  accepted=[row['id'] for row in plan['review']])
    return dict(result, **edits)


class LegacyImportTests(unittest.TestCase):
    def test_exact_prompt_and_typed_mapping(self):
        prompt = '\r\nRésumer les notes.  \r\n---\r\n雪\r\n'
        data = ('---\r\n# comment\r\nname: "Draft #1" # note\r\n'
                'description: "A description"\r\ninputs:\r\n'
                ' - {name: ONE, default: "$HOME"}\r\n - {name: TWO, default: ""}\r\n'
                ' - {name: THREE}\r\n---\r\n' + prompt).encode('utf-8-sig')
        plan = legacy_import.preview(data)
        self.assertEqual(plan['description'], 'A description')
        self.assertEqual([i['default'] for i in plan['inputs']], ['$HOME', '', None])
        result = legacy_import.convert(data, decide(data))
        self.assertEqual(result['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(legacy.restore(result['original']), data)
        draft = graph.validate(result['graph'])
        self.assertEqual(draft['name'], 'Draft #1')
        self.assertEqual(draft['packages'], {})
        self.assertEqual(draft['nodes'][-1]['config'], dict(prompt=prompt, fields=['summary', 'evidence']))
        for i, label in enumerate(('ONE', 'TWO', 'THREE')):
            node = draft['nodes'][i]
            port = 'Input' + str(i+1)
            self.assertEqual((node['id'], node['label'], node['kind'], node['config']),
                             (port, label, 'input', {}))
            self.assertEqual(draft['edges'][i], {'from':port, 'to':'Draft', 'port':port,
                                                 'type':'text', 'when':'always'})
        self.assertNotIn('$HOME', json.dumps(draft))
        self.assertNotIn('A description', json.dumps(draft))

    def test_no_automation_or_authority(self):
        data = (b'---\ncron: "0 9 * * *"\nexternal_triggers:\n'
                b' - {type: command_succeeds, run: synthetic_trigger}\n'
                b'semantic_hooks:\n - synthetic_hook\nproducers:\n - synthetic_producer\n'
                b'consumers:\n - synthetic_sink\nsetting_sources: ""\nstrict_mcp_config: true\n'
                b'max_budget_usd: 1\nsession_persist: true\ndisabled: false\n---\n'
                b'Write a note. {{cmd: synthetic_command}}')
        with patch('subprocess.run', side_effect=AssertionError), patch('os.path.expandvars', side_effect=AssertionError):
            result = legacy_import.convert(data, decide(data))
        self.assertIs(result['enabled'], False)
        self.assertIsNone(result['schedule'])
        self.assertIn('Command markers', str(result['review']))
        self.assertEqual(result['graph']['nodes'][-1]['config']['prompt'],
                         'Write a note. {{cmd: synthetic_command}}')
        for key in ('cron', 'external_triggers', 'semantic_hooks', 'producers', 'consumers',
                    'setting_sources', 'strict_mcp_config', 'session_persist', 'disabled', 'max_budget_usd'):
            self.assertIn(key, str(result['review']))
            self.assertNotIn(key, str(result['graph']))
        self.assertEqual([n['kind'] for n in result['graph']['nodes']], ['input', 'agent'])

    def test_ambiguity_and_explicit_edits(self):
        data = (b'---\nname: A\nname: B\ninputs:\n - {name: X}\n - {name: X}\n'
                b' - {name: BAD, default: "two, parts"}\n'
                b' - {name: ONE, name: TWO}\n - {name: KEEP}\nother: test\nbroken\n---\nOld')
        plan = legacy_import.preview(data)
        self.assertEqual(plan['name'], '')
        self.assertEqual(plan['inputs'], [dict(name='KEEP', id='Input1', default=None)])
        self.assertEqual(sum(row['status']=='unresolved' for row in plan['review']), 8)
        result = legacy_import.convert(data, decide(data, prompt='Use Input1.', name='New'))
        self.assertEqual(result['graph']['nodes'][-1]['config']['prompt'], 'Use Input1.')
        self.assertEqual(legacy.restore(result['original']), data)
        with self.assertRaises(ValueError):
            legacy_import.convert(data, decide(data, inputs=['X']))

    def test_review_is_bound_to_file_and_required_choices(self):
        data = b'---\nname: Draft\n---\nRead the note.'
        choices = decide(data)
        for change in [dict(accepted=[]), dict(accepted=choices['accepted'][:-1]),
                       dict(inputs=[]), dict(inputs=['']), dict(fields=['bad id']), dict(fields=[]),
                       dict(fields=['summary','summary']), dict(name=' '), dict(prompt='  '),
                       dict(enabled=True), dict(schedule={}), dict(grants=['agent'])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                legacy_import.convert(data, dict(choices, **change))
        with self.assertRaises(ValueError):
            legacy_import.convert(data+b' Changed.', choices)

    def test_reject_malformed_or_sensitive_material(self):
        for data in (b'', b'plain', b'---\nname: A\n', b'---\n--- \n---\nA', b'---\n---\n\xff',
                     b'---\n---\nA\0', b'---\n---\n'+b'x'*legacy_import.MAX_BYTES):
            with self.assertRaises(ValueError):
                legacy_import.preview(data)
        for data in (b'---\npassword: synthetic_value\n---\nA', b'---\n---\npassword: synthetic_value',
                     b'---\ninputs:\n - {name: PASSWORD, default: sample}\ninputs:\n - {name: B}\n---\nA',
                     b'---\ninputs:\n - {name: PASSWORD, default: synthetic_value}\n---\nA'):
            with self.assertRaises(privacy.Sensitive):
                legacy_import.preview(data)
        data = b'---\n---\nRead the note.'
        with self.assertRaises(privacy.Sensitive):
            legacy_import.convert(data, decide(data, fields=['password']))
        with self.assertRaises(privacy.Sensitive):
            legacy_import.convert(data, decide(data, prompt='password: synthetic_value'))


if __name__ == '__main__':
    unittest.main()
