"""Private, operator-selected Builder conversations on a temporary Studio home."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import app
import drafts
import examples
import graph
import privacy
import retention


class ConversationCopies(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        base = examples.cycle('Garden', [examples.node('idea', 'Brief', 'input', 0)], [])
        self.store = drafts.Drafts(self.home)
        self.body = dict(graph=base, intent='A 🍏 edit  ', selected='idea', range=[2, 4, 'backward'],
                         lines=[['You', 'Earlier private words'], ['Studio', 'Proposed Orchard']],
                         compare=dict(base=None, reply=dict(base, name='Orchard'), request='Rename it'))

    def use(self, op, **kw):
        return drafts.conversation(self.home, 'conversation-' + op, kw)

    def test_copy_is_separate_and_recovers_in_a_new_process(self):
        original = self.store.save('', '', self.body['graph'], 'Keep the slot')
        item = self.use('keep', copy=self.body)
        key = item['key']
        self.assertEqual(self.store.load(''), original)
        self.assertEqual(len(self.store.list()['items']), 1)
        self.assertEqual(self.use('list')['items'][0]['key'], key)
        self.assertNotIn('private words', str(self.use('list')))
        self.assertNotIn('Orchard', str(self.use('list')))
        self.assertNotIn('🍏', str(self.use('list')))
        path = self.store.folder/(key + '.conversation')
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        code = ('import drafts,graph,sys; '
                'r=drafts.conversation(sys.argv[1],"conversation-open",dict(key=sys.argv[2])); '
                'sys.stdout.buffer.write(graph.encode(r))')
        got = subprocess.check_output([sys.executable, '-B', '-c', code, str(self.home), key],
                                     cwd=Path(__file__).parent)
        self.assertEqual(graph.loads(got), dict(key=key, copy=self.body))
        self.use('delete', key=key)
        self.assertFalse(path.exists())
        self.assertEqual(self.store.load(''), original)
        with self.assertRaises(drafts.Conflict):
            self.use('open', key=key)

    def test_window_only(self):
        class Local:
            home = self.home
        for op in ('conversation-open', 'conversation-list', 'conversation-delete', 'conversation-keep'):
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, 'Studio'):
                app.Studio.request(Local(), op, {'local_log': True})
        self.assertEqual(app.Studio.request(Local(), 'conversation-list', {}, local_log=True)['items'], [])

    def test_rejects_hidden_state_unknown_keys_and_secrets(self):
        for fields in [dict(retry=True), dict(grants=['read']), dict(range=[0, 12, 'forward']),
                       dict(range=[False, 1, 'forward']), dict(selected='unknown'),
                       dict(selected=True), dict(lines=[['You', 'text', dict(token='x')]]),
                       dict(compare=dict(self.body['compare'], approval=True)),
                       dict(compare=dict(self.body['compare'], reply=dict(self.body['graph'], nodes=[])))]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.use('keep', copy=dict(self.body, **fields))
        with self.assertRaises(privacy.Sensitive):
            self.use('keep', copy=dict(self.body, lines=[['You', 'password' + '=example']]))
        self.assertEqual(self.use('list')['items'], [])
        for key in ('../cycles', '', None, 'x' * 64):
            with self.assertRaises(ValueError):
                self.use('open', key=key)

    def test_parallel_saves_never_replace_a_copy_or_revive_a_deleted_key(self):
        with ThreadPoolExecutor(2) as pool:
            a, b = list(pool.map(lambda _: self.use('keep', copy=self.body)['key'], range(2)))
        self.assertNotEqual(a, b)
        self.use('delete', key=a)
        with patch.object(retention.os, 'replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.use('keep', copy=self.body)
        self.assertEqual([item['key'] for item in self.use('list')['items']], [b])
        self.assertEqual(self.use('open', key=b)['copy'], self.body)

    def test_changed_private_record_is_neither_opened_nor_deleted(self):
        key = self.use('keep', copy=self.body)['key']
        path = self.store.folder / (key + '.conversation')
        raw = path.read_bytes()
        path.write_bytes(raw.replace(b'Orchard', b'Changed'))
        for op in ('open', 'delete'):
            with self.assertRaises(ValueError):
                self.use(op, key=key)
        self.assertTrue(path.exists())
        self.assertTrue(self.use('list')['warnings'])
        path.unlink()
        original = self.home/'untouched'
        original.write_bytes(raw)
        os.symlink(original, path)
        for op in ('open', 'delete'):
            with self.assertRaises((OSError, ValueError)):
                self.use(op, key=key)
        self.assertEqual(original.read_bytes(), raw)

    def test_empty_start_and_independent_comparison(self):
        blank = dict(self.body['graph'], nodes=[])
        pair = dict(self.body['compare'], base=blank)
        for item in [dict(self.body, graph=blank, selected=None, compare=None),
                     dict(self.body, compare=pair)]:
            key = self.use('keep', copy=item)['key']
            self.assertEqual(self.use('open', key=key)['copy'], item)
