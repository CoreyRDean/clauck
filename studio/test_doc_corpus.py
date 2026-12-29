"""Use synthetic replies to verify exact document maps and receipt boundaries."""
import unittest

import builder
import graph
import packet
from examples import cycle, node


class DocumentCases(unittest.TestCase):
    def setUp(self):
        self.source = cycle('Notes', [node('note', 'Note', 'input', 0),
                                      node('detail', 'Detail', 'input', 0, 380)], [])
        self.prefix = ('New script pack receives note as intro and detail on port body. '
                       'Use op documents. Set the exact JSON below.\n')
        self.raw = ('{"version":1,"documents":{"00-START.md":"/intro",'
                    '"01-Body.txt":"/body","02-Data.json":"/body"}}')
        self.calls, self.receipts = [], []

    def propose(self, text, outputs=('pack',)):
        def invoke(prompt, schema):
            self.assertEqual(schema, builder.SCHEMA)
            request = graph.loads(prompt[len(builder.RULES):])
            self.calls.append(request)
            draft = request['current']
            for key in outputs:
                draft['nodes'].append(node(key, 'Pack', 'script', 1, out='object', op='documents', arg=''))
                for port, source in [('intro', 'note'), ('body', 'detail')]:
                    draft['edges'].append({'from':source, 'to':key, 'port':port, 'type':'text', 'when':'always'})
            return dict(graph=graph.encode(draft).decode(), question='', summary=''), dict(simulated=True)
        return builder.propose(self.source, text, invoke, self.receipts.append)

    def test_aliases_and_multiple_files_survive_reopen(self):
        result = self.propose(self.prefix + self.raw)
        self.assertEqual((len(self.calls), len(self.receipts)), (1, 1))
        self.assertNotIn('00-START.md', str(self.calls[0]))
        self.assertEqual(self.calls[0]['attachedFiles']['sources'], dict(intro='note', body='detail'))
        saved = builder.reopen(self.receipts[0])['graph']
        self.assertEqual(saved, result['graph'])
        raw = saved['nodes'][-1]['config']['arg']
        self.assertEqual(raw, self.raw)
        receipt, archive = packet.documents(dict(intro='Hello', body='Leaf'), raw)
        files = packet.verify(archive, receipt['sha256'])
        self.assertEqual(files['00-START.md'], b'Hello')
        self.assertEqual(files['01-Body.txt'], b'Leaf')
        self.assertEqual(files['02-Data.json'], b'"Leaf"')

    def test_two_new_document_steps_need_a_corrected_proposal(self):
        with self.assertRaises(builder.InvalidProposal):
            self.propose(self.prefix + self.raw, ('pack', 'extra'))
        self.assertEqual((len(self.calls), len(self.receipts)), (1, 0))
        self.propose(self.prefix + self.raw)
        self.assertEqual((len(self.calls), len(self.receipts)), (2, 1))

    def test_malformed_keys_and_unsafe_names_stop_before_inference(self):
        for raw in [self.raw[:-1], self.raw.replace('"version":1', '"version":1,"version":2'),
                    self.raw.replace('"documents"', '"files"'), self.raw.replace('/intro', '/note'),
                    self.raw.replace('1,', '1,"destination":"out",'),
                    *(self.raw.replace('01-Body.txt', name) for name in
                      ('00-start.md', 'START-HERE.md', 'Manifest.json', '../page.md', 'a/b.md', 'page.html'))]:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    self.propose(self.prefix + raw)
                self.assertEqual((self.calls, self.receipts), ([], []))

    def test_ambiguous_instructions_and_unclosed_fence_stop_before_inference(self):
        for prefix in [self.prefix * 2, self.prefix + '```json\n',
                       self.prefix.replace('on port body', 'as intro'),
                       self.prefix.replace('as intro', 'as ../intro')]:
            with self.subTest(prefix=prefix):
                with self.assertRaises(ValueError):
                    self.propose(prefix + self.raw)
                self.assertEqual((self.calls, self.receipts), ([], []))

    def test_explicit_add_script_keeps_files_local(self):
        prefix = self.prefix.replace('New script pack', 'Add a script pack that')
        result = self.propose(prefix + self.raw)
        self.assertEqual(result['graph']['nodes'][-1]['config']['arg'], self.raw)
        self.assertNotIn('/intro', self.calls[0]['request'])
        self.assertEqual(len(self.receipts), 1)

    def test_unsafe_near_misses_cannot_be_sent_as_prose(self):
        bad = self.raw.replace('00-START.md', '../bad.md')
        for request in [
            self.prefix.replace('New script', 'Add a script') + bad,
            self.prefix + bad.replace('"version"', '"unknown"') + '\n' + self.raw,
            self.prefix.replace('receives', 'uses') + bad.replace('"documents"', r'"docum\u0065nts"')
        ]:
            with self.subTest(request=request):
                self.calls.clear()
                self.receipts.clear()
                with self.assertRaises(ValueError):
                    builder.preview(self.source, request, False, True)
                with self.assertRaises(ValueError):
                    self.propose(request)
                self.assertEqual((self.calls, self.receipts), ([], []))

    def test_long_request_keeps_original_exact_fields_at_limit(self):
        text = self.prefix + self.raw
        checklist = '\n'.join(f'{i}. Keep label {i} and its original spelling.' for i in range(120))
        intent = checklist + '\n' + text
        intent = ' ' * (6000 - len(intent)) + intent
        with self.assertRaisesRegex(ValueError, '6000'):
            self.propose(intent + ' ')
        self.assertEqual((self.calls, self.receipts), ([], []))
        self.assertEqual(self.propose(intent)['graph']['nodes'][-1]['config']['arg'], self.raw)
        self.assertEqual((len(self.calls), len(self.receipts)), (1, 1))

    def test_competing_quoted_targets_stop_before_attaching_a_list(self):
        for alternative in ('or as "Other" version 1.0.1', 'or version 2.0.1'):
            intent = 'Copy as “Brief” version 2.0.0 ' + alternative + '.\n' + self.prefix + self.raw
            with self.subTest(alternative=alternative):
                with self.assertRaisesRegex(ValueError, 'one.*version'):
                    self.propose(intent)
                self.assertEqual((self.calls, self.receipts), ([], []))
