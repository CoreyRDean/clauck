"""Check reviewed Markdown bytes through a saved, inactive Studio version."""
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import graph
import legacy
import legacy_import
import privacy


def decisions(plan):
    return dict(sha256=plan['sha256'], name=plan['name'] or 'Field notes',
                inputs=[i['name'] for i in plan['inputs']] or ['Observation'],
                prompt=plan['body'], fields=['summary'],
                accepted=[r['id'] for r in plan['review']])


class LegacyFidelity(unittest.TestCase):
    def test_manual_version_round_trip(self):
        body = '\r\nRecord {{cmd: synthetic}} and 雪.  \r\n---\r\n'
        raw = ('''---
name: "Notes #1" # source
description: 'Text: selected'
disabled: true
cron: "0 8 * * *"
external_triggers:
  - {type: command_succeeds, run: synthetic_trigger}
semantic_hooks:
  - collect samples
producers: # upstream
  - {name: upstream, timeout_seconds: 80}
consumers:
  - downstream
inputs:
  - {name: NOTE, default: "text: #1"}
  - {name: DATA, default: "$HOME"}
---
'''.replace('\n', '\r\n') + body).encode()
        invoke = Mock(side_effect=AssertionError)
        with tempfile.TemporaryDirectory() as home, patch('subprocess.Popen', side_effect=AssertionError):
            studio = app.Studio(home, invoke=invoke)
            try:
                plan = legacy_import.preview(raw)
                self.assertEqual([i['default'] for i in plan['inputs']], ['text: #1', '$HOME'])
                rows = {r['source'].split(':')[0]: r for r in plan['review']}
                self.assertIn('manual', rows['disabled']['destination'].lower())
                self.assertIn('timeout_seconds: 80', rows['producers']['source'])
                self.assertIn('downstream', rows['consumers']['source'])
                self.assertIn('command_succeeds', rows['external_triggers']['source'])
                for label in ('cron', 'producers', 'consumers', 'external_triggers', 'Command markers'):
                    self.assertEqual(rows[label]['status'], 'unsupported')
                selected = decisions(plan)
                with self.assertRaises(ValueError):
                    legacy_import.convert(raw + b'changed', selected)
                self.assertEqual(list(studio.library.iterdir()), [])
                result = legacy_import.convert(raw, selected)
                self.assertIs(result['enabled'], False)
                self.assertIsNone(result['schedule'])
                self.assertEqual(legacy.restore(result['original']), raw)
                pin = studio.save_graph(result['graph'])
                saved = studio.versions.read(pin)
                self.assertEqual(saved['version'], '1.0.0')
                self.assertEqual(saved['name'], 'Notes #1')
                self.assertEqual([n['label'] for n in saved['nodes'][:-1]], ['NOTE', 'DATA'])
                self.assertEqual(saved['nodes'][-1]['config']['prompt'], body)
                for value in (b'upstream', b'downstream', b'synthetic_trigger', b'$HOME', b'cron', b'grant'):
                    self.assertNotIn(value, graph.encode(saved))
                self.assertFalse(studio.active)
                self.assertFalse(list(studio.runs.iterdir()))
                invoke.assert_not_called()
            finally:
                studio.stop()

    def test_input_syntax_disagreements_are_held(self):
        raw = b'''---
inputs:
 - {name: CHANGED, default: raw # omitted}
 - {name: TAGGED, default: !custom}
 - {name: MULTI, default: "a,b"}
 - {name: OK, default: raw#literal}
---
Use the text.'''
        plan = legacy_import.preview(raw)
        self.assertEqual(plan['inputs'], [dict(name='OK', id='Input1', default='raw#literal')])
        self.assertEqual(sum(r['status'] == 'unresolved' for r in plan['review']), 3)

    def test_malformed_defaults_cannot_escape_screening(self):
        for spec in ('- name: PASSWORD\n    default: sample',
                     '- {name: "PASSWORD",\n    default: sample}',
                     '- {"name": "PASSWORD", "default": "sample"}'):
            with self.subTest(spec=spec), self.assertRaises(privacy.Sensitive):
                legacy_import.preview(('---\ninputs:\n  ' + spec + '\n---\nBody').encode())

    def test_long_values_and_graph_limits(self):
        label = 'A'*160
        value = 'z'*160000
        raw = ('---\nname: '+ 'x'*121 + '\ninputs:\n - {name: '+label+', default: '+value+
               '}\n - {name: '+label+'B}\n---\nPrompt').encode()
        plan = legacy_import.preview(raw)
        self.assertEqual(plan['name'], '')
        self.assertEqual(plan['inputs'], [dict(name=label, id='Input1', default=value)])
        draft = legacy_import.convert(raw, decisions(plan))['graph']
        self.assertEqual(draft['nodes'][0]['label'], label)
        self.assertNotIn(value.encode(), graph.encode(draft))
        items = ''.join(' - {name: ITEM%d}\n' % i for i in range(255))
        data = ('---\ninputs:\n'+items+'---\nPrompt').encode()
        draft = legacy_import.convert(data, decisions(legacy_import.preview(data)))['graph']
        self.assertEqual(len(draft['nodes']), 256)
        self.assertEqual(draft['edges'][-1]['port'], 'Input255')
        with self.assertRaisesRegex(ValueError, '255 inputs'):
            legacy_import.preview(data.replace(b'---\nPrompt', b' - {name: EXTRA}\n---\nPrompt'))
