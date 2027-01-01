"""Long Builder requests stay editable. All turns use an injected offline response."""
from pathlib import Path
import tempfile
import unittest

import app
import builder
import drafts
import graph
import privacy
from examples import cycle, node


class LongRequest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.calls = []
        studio = app.Studio(self.home, self.reply)
        self.addCleanup(studio.stop)
        self.api = studio.request
        self.g = cycle('Draft', [node('start', 'Start', 'input', 0)], [])
        self.long = '🦊' * 6000 + '\n Preserve exact spacing.  '

    def reply(self, prompt, schema, cancel=None):
        self.calls.append(prompt)
        raw = graph.encode(self.g).decode()
        return dict(graph=raw, summary='No changes', question=''), dict(simulated=True)

    def test_long_repair_exact_preview_consent_and_receipt(self):
        data = dict(graph=self.g, intent=self.long, mode='codex', repair='definition', keep=True)
        checked = self.api('build-check', data)
        view = self.api('build-preview', data)
        self.assertEqual(checked['bytes'], len(view['prompt'].encode()))
        body = graph.loads(view['prompt'][len(builder.RULES):])
        self.assertEqual(body['request'], self.long)
        self.assertEqual(body['correction'], builder.REPAIR['definition'])
        approved = dict(data, ticket=view['ticket'], material=view['material'], confirmed=True)
        for invalid in (False, 1, 'true', None):
            with self.assertRaisesRegex(ValueError, 'longer request'):
                self.api('build', dict(approved, longRequest=invalid))
        self.assertEqual(self.calls, [])
        result = self.api('build', dict(approved, longRequest=True))
        restored = self.api('proposal', dict(receipt=result['receipt']))
        self.assertEqual(restored['intent'], self.long)
        self.assertTrue(restored['sameInstructions'])
        with self.assertRaises(ValueError):
            self.api('build', dict(approved, longRequest=True))
        self.assertEqual(self.calls, [view['prompt']])

    def test_real_byte_boundary_counts_graph_context_and_escapes(self):
        prefix = '🦊\n"'
        base = builder.preview(self.g, prefix, False, False)['bytes']
        fits = prefix + 'x' * (65536 - base)
        self.assertEqual(builder.preview(self.g, fits, False, False)['bytes'], 65536)
        for check in (lambda:builder.preview(self.g, fits+'🦊', False, False),
                      lambda:builder.propose(self.g, fits+'🦊', self.reply, long_request=True)):
            with self.assertRaisesRegex(ValueError, '65,540.*65,536.*4 bytes.*Nothing was sent'):
                check()
        self.assertFalse(self.calls)

    def test_full_prompt_must_be_confirmed_in_the_same_window_and_replays(self):
        data = dict(graph=self.g, intent='🌳'*17000, mode='codex', fullPrompt=True,
                    repair='wiring', longRequest=True, keep=True)
        with self.assertRaisesRegex(ValueError, 'in Studio'):
            self.api('build-preview', data)
        view = self.api('build-preview', data, local_log=True)
        self.assertGreater(view['bytes'], 65536)
        self.assertEqual(self.api('build-check', data, local_log=True)['bytes'], view['bytes'])
        packet = dict(data, material=view['material'], ticket=view['ticket'], confirmed=True)
        with self.assertRaisesRegex(ValueError, '65,536'):
            self.api('build', dict(packet, fullPrompt=False), local_log=True)
        with self.assertRaisesRegex(ValueError, 'in Studio'):
            self.api('build', packet)
        self.assertFalse(self.calls)
        result = self.api('build', packet, local_log=True)
        self.assertEqual(self.calls, [view['prompt']])
        self.assertTrue(self.api('proposal',dict(receipt=result['receipt']))['sameInstructions'])
        with self.assertRaisesRegex(ValueError, 'connection accepts'):
            builder._prompt_size('x'*(graph.LIMIT+1), True)

    def test_save_and_recover_even_when_too_large_for_provider(self):
        store = drafts.Drafts(self.home)
        text = self.long + 'sample\n' * 20000
        saved = store.save('', '', self.g, text)
        self.assertEqual(drafts.Drafts(self.home).load('')['intent'], text)
        with self.assertRaisesRegex(ValueError, '65,536'):
            self.api('build-check', dict(graph=self.g, mode='codex', intent=text))
        with self.assertRaises(privacy.Sensitive):
            store.save('', saved['version'], self.g, text+'password=example')
        self.assertEqual(store.load(''), saved)
        self.assertFalse(self.calls)

    def test_local_and_unicode_boundary(self):
        builder.propose(self.g, '🦊'*6000, self.reply)
        self.assertEqual(len(self.calls), 1)
        request = dict(graph=self.g, mode='local', intent=' '*6000 + 'Rename graph to Done')
        with self.assertRaisesRegex(ValueError, 'longer request'):
            self.api('build', request)
        result = self.api('build', dict(request, longRequest=True))
        self.assertEqual(result['graph']['name'], 'Done')
        self.assertEqual(len(self.calls), 1)

    def test_exact_file_list_stays_local_after_warning(self):
        text = ('New script pack receives start. Use op documents. Set the exact JSON below.\n'
                + ' '*7000 + '{"version":1,"documents":{"Private.md":"/start"}}')
        view = builder.preview(self.g, text, False, False)
        self.assertNotIn('Private.md', view['prompt'])
        self.assertEqual(view['files'], 1)
        self.assertFalse(self.calls)
