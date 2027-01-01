"""Check the first proposal with a real Studio service and a simulated adapter."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import builder
import examples
import graph
import packet


class FirstSend(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = examples.library()[0]
        self.source.update(name='Title workspace copy', version='2.0.0')
        self.before = deepcopy(self.source)
        self.calls = []
        self.studio = app.Studio(Path(folder.name), self.model)
        self.addCleanup(self.studio.stop)
        self.intro = 'Upgrade the open project into “Press kit” version 2.0.0. Keep the original.\n'
        self.prefix = ('New script pack receives card as caption, headline as title, length as size. '
                       'Use op documents, out object. Set arg to the exact compact JSON string below.\n')
        self.files = {'00-START.md': '/caption', '01-Title.txt': '/title', '02-length.json': '/size'}
        self.files.update({f'{i:02d}-cut.md': '/caption' for i in range(3, 23)})
        self.raw = graph.encode(dict(version=1, documents=self.files)).decode()
        self.intent = self.intro + self.prefix + self.raw
        self.request = dict(graph=self.source, intent=self.intent, mode='codex')

    def model(self, prompt, schema, cancel):
        self.assertEqual(schema, builder.SCHEMA)
        self.calls.append(prompt)
        body = graph.loads(prompt[len(builder.RULES):])
        plan = body['current']
        plan['nodes'].append(examples.node('pack', 'Collect', 'script', 5, out='object',
                                           op='documents', arg=''))
        for key, port in [('card', 'caption'), ('headline', 'title'), ('length', 'size')]:
            plan['edges'].append({'from':key, 'to':'pack', 'type':'number' if key=='length' else 'text',
                                  'when':'always', 'port':port})
        plan.update(name='Press kit')
        return dict(graph=graph.encode(plan).decode(), summary='Added a ZIP', question=''), dict(simulated=True)

    def test_first_send_check_submit_reopen_and_read_numbered_archive(self):
        rules = self.studio.bootstrap()['documentNames']
        self.assertEqual(rules, packet.DOCUMENT_NAMES)
        self.assertIn(rules['hint'], builder.RULES)
        with patch.object(app.codex_adapter, 'status', side_effect=AssertionError):
            check = self.studio.request('build-check', self.request)
            self.assertEqual(check['files'], 23)
            self.assertFalse(self.studio.previews)
            request = dict(self.request, keep=True)
            view = self.studio.request('build-preview', request)
            self.assertEqual(check['bytes'], view['bytes'])
            self.assertEqual(len(self.studio.previews), 1)
            self.assertFalse(self.calls)
            proposed = self.studio.request('build', dict(request, confirmed=True,
                material=view['material'], ticket=view['ticket']))
        self.assertEqual(self.calls, [view['prompt']])
        self.assertNotIn('02-length.json', view['prompt'])
        self.assertNotIn('/caption', view['prompt'])
        self.assertEqual(self.source, self.before)
        result = proposed['graph']
        self.assertEqual(result['packages'], self.source['packages'])
        self.assertEqual(result['version'], '2.0.0')
        self.assertEqual(result['nodes'][-1]['config']['arg'], self.raw)
        self.assertEqual(self.studio.request('proposal', {'receipt':proposed['receipt']})['graph'], result)
        receipt, raw = packet.documents(dict(caption='Sunset', title='WINTER', size=6), self.raw)
        reopened = packet.verify(raw, receipt['sha256'])
        self.assertEqual(set(reopened), set(self.files) | {'START-HERE.md'})
        self.assertEqual(reopened['00-START.md'], b'Sunset')
        self.assertEqual(reopened['02-length.json'], b'6')
        self.assertFalse(list(self.studio.runs.iterdir()))
        self.assertFalse(list(self.studio.library.iterdir()))

    def test_typing_does_not_issue_or_evict_a_ticket(self):
        ticket = self.studio.request('build-preview', self.request)['ticket']
        for _ in range(35):
            result = self.studio.request('build-check', self.request)
            self.assertEqual(set(result), {'bytes', 'files'})
        self.assertEqual(list(self.studio.previews), [ticket])
        self.assertFalse(self.calls)
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_reject_bad_drafts_before_binding_an_account_or_creating_a_ticket(self):
        for name in ['../path.md', 'MANIFEST.json', 'Sheet.pdf', 'a b.txt', '01-title.txt']:
            data = dict(self.request, intent=self.intent.replace('00-START.md', name))
            check = self.studio.request('build-check', data)
            self.assertIn('problem', check)
            self.assertIn(name.casefold(), check['problem'].casefold())
            with self.assertRaises(ValueError):
                self.studio.request('build-preview', data)
        for text in [self.intent[:-2], self.intent.replace('/caption', '/caption/unknown'),
                     self.intent.replace('/caption', '/size'), self.intent.replace('/title', '/other'),
                     self.intent.replace('01-Title.txt', '00-START.md'),
                     self.intro+self.prefix+self.prefix.replace('pack ', 'again ')+self.raw]:
            with self.subTest(end=text[-15:]):
                with self.assertRaises(ValueError):
                    self.studio.request('build-preview', dict(self.request, intent=text))
                with self.assertRaises(ValueError):
                    builder.propose(self.source, text, self.model)
        self.assertFalse(self.studio.previews)
        self.assertFalse(self.calls)
        self.assertFalse(list(self.studio.proposals.iterdir()))
        self.assertEqual(self.source, self.before)

    def test_explicit_lists_preserve_exact_data_across_common_punctuation(self):
        for intro in [self.prefix, self.prefix.replace('New script pack', 'Add a new script pack that'),
                      self.prefix.replace('title, length', 'title, and length'),
                      self.prefix.replace('title, length', 'title AND length'),
                      self.prefix.replace('title, length', 'title,\nlength'),
                      self.prefix.replace('below.\n', 'below: '),
                      self.prefix.replace('object.', 'object:'),
                      self.prefix.replace('documents, out', 'documents,\nout'),
                      self.prefix.replace('exact compact', 'exact\ncompact'),
                      self.prefix + 'Keep the {title} placeholder.\n',
                      'Keep the example node unchanged. ' + self.prefix,
                      'Keep the example.\n' + self.prefix,
                      'This is not an example. ' + self.prefix]:
            with self.subTest(prefix=intro):
                fixed = builder._literals(self.intro+intro+self.raw)
                self.assertEqual(fixed.get('raw'), self.raw)
                self.assertEqual(fixed['wires'], dict(caption='card', title='headline', size='length'))
        for vague in ['This is an example. ', 'Example. ', 'Do not add a ']:
            self.assertNotIn('raw', builder._literals(vague + self.prefix + self.raw))
        for suffix in ['+build.1', '-rc.1', '.4', 'abc']:
            self.assertNotIn('version', builder._literals(self.intro.replace('2.0.0', '2.0.0'+suffix)))

    def test_wrapped_unsafe_list_and_unclear_target_never_reach_provider(self):
        unsafe = self.intent.replace('00-START.md', '../path.md')
        for prompt in ['Keep the example.\n'+unsafe, self.intro+'Keep the example.\n'+unsafe,
                       'This is not an example.\n'+unsafe, unsafe.replace('documents, out', 'documents,\nout'),
                       unsafe.replace('receives', 'uses'),
                       unsafe.replace('Set arg to', 'Please attach'),
                       unsafe.replace('below.', 'below. Keep the {title} placeholder.')]:
            with self.subTest(intro=prompt[:180]):
                with self.assertRaises(ValueError):
                    self.studio.request('build-preview', dict(self.request, intent=prompt))
                with self.assertRaises(ValueError):
                    builder.propose(self.source, prompt, self.model)
        self.assertFalse(self.calls)
        self.assertFalse(self.studio.previews)
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_clarification_retains_the_exact_list_as_data(self):
        def question(prompt,schema):
            body = graph.loads(prompt[len(builder.RULES):])
            return dict(graph=graph.encode(body['current']).decode(),
                        question='Which style?', summary=''), dict(simulated=True)
        records = []
        reply = builder.propose(self.source, self.intent, question, records.append)
        attached = reply['attachment']
        self.assertEqual(attached, builder.reopen(records[0])['attachment'])
        self.assertEqual(attached['raw'], self.raw)
        text = '\n'.join([attached['instructions'],reply['question'],'Modern',attached['raw']])
        result = self.studio.request('build-preview', dict(self.request,intent=text))
        self.assertIn('Modern',result['prompt'])
        self.assertNotIn('/caption',result['prompt'])
        self.assertEqual(result['files'],23)
        self.assertEqual(self.source,self.before)

    def test_numbered_archive_does_not_widen_node_id_rules(self):
        self.assertFalse(graph.slug('00-pack'))
        with self.assertRaises(ValueError):
            builder.preview(self.source, self.intent.replace('script pack', 'script 00-pack'), False, False)
