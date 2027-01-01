"""One scoped edit. Temporary workspaces and fake replies only."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import tempfile
import unittest

import app
import builder
import bridge
import edits
import graph
from examples import cycle, node


class TaskOnly(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.calls = []
        self.studio = app.Studio(self.root, self.turn)
        self.addCleanup(self.studio.stop)
        self.old = 'Summarize each observation.'
        self.new = 'Summarize each observation and identify unknowns.'
        self.g = cycle('Hidden project', [
            node('brief', 'Private notes', 'input', 0),
            node('scout', 'Research scout', 'agent', 1, out='object', fields=['report'],
                 prompt=self.old, access=dict(instructions=[dict(id='studio/hidden-method', digest='b'*64)],
                                              tools=[], runTools=True)),
            node('editor', 'Local editor', 'agent', 1, 400, 'object', fields=['privateField'],
                 prompt='Check the confidential sources.', access=dict(instructions=[], tools=[])),
            node('review', 'Human judgment', 'review', 2, out='object', target='scout',
                 criteria=['Private review criterion.'])
        ], [('brief', 'scout', 'topic'), ('brief','editor'), ('scout','review')])
        self.request = dict(graph=self.g, mode='codex', taskOnly='scout', keep=True,
                            intent='Keep observations. Acknowledge any unknowns.')
        self.reply = dict(prompt=self.new, question='', summary='Included unknowns.')

    def turn(self, prompt, schema, cancel=None):
        self.calls.append((prompt, schema))
        return deepcopy(self.reply), dict(simulated=True)

    def ticket(self, **options):
        data = dict(self.request, **options)
        p = self.studio.request('build-preview', data, local_log=True)
        return dict(data, ticket=p['ticket'], material=p['material'], confirmed=True)

    def send(self, **options):
        return self.studio.request('build', self.ticket(**options), local_log=True)

    def test_context_and_result_match_one_explicit_local_edit(self):
        original = deepcopy(self.g)
        view = builder.preview(self.g, self.request['intent'], False, True, task_only='scout')
        self.assertEqual(view['bytes'], len(view['prompt'].encode()))
        self.assertEqual(view['taskOnly'],'scout')
        self.assertEqual(set(view['schema']['properties']), {'prompt','summary','question'})
        for shown in ('Research scout',self.old,'topic','report','runTools',self.request['intent']):
            self.assertIn(shown,view['prompt'])
        for hidden in ('Hidden project','Private notes','Local editor','privateField','Private review',
                       'confidential sources','hidden-method','b'*64,'Human judgment','"brief"'):
            self.assertNotIn(hidden,view['prompt'])
        self.assertEqual(self.calls,[])
        p = self.send()
        self.assertEqual(self.calls,[(view['prompt'],view['schema'])])
        self.assertEqual(self.g,original)
        self.assertEqual(p['taskOnly'],'scout')
        self.assertEqual(p['base'],graph.digest(original))
        expected = deepcopy(original)
        expected['nodes'][1]['config']['prompt'] = self.new
        self.assertEqual(p['graph'],expected)
        edit = edits.edit(dict(graph=self.g,expected=p['base'],changes=[
            dict(op='update',id='scout',fields=dict(config=expected['nodes'][1]['config']))]))
        self.assertEqual(p['graph'],edit['graph'])
        self.assertIn('changed_task',str(p))
        again = app.Studio(self.root,self.turn)
        self.addCleanup(again.stop)
        reopened = again.proposal(p['receipt'])
        self.assertEqual(reopened['source'],original)
        self.assertEqual(reopened['graph'],expected)
        self.assertTrue(reopened['sameInstructions'])
        self.assertEqual(reopened['taskOnly'],'scout')
        self.assertEqual(len(self.calls),1)

    def test_question_keeps_scope_and_source(self):
        self.reply.update(prompt='', question='Which unknowns?', summary='')
        p = self.send()
        reopened = self.studio.proposal(p['receipt'])
        self.assertEqual(reopened['question'],self.reply['question'])
        self.assertEqual(reopened['taskOnly'],'scout')
        self.assertEqual(reopened['graph'],self.g)
        self.assertEqual(len(self.calls),1)

    def test_ticket_covers_unshared_work_and_cannot_change_scope(self):
        other = deepcopy(self.g)
        other['nodes'][2]['config']['prompt'] += ' Retain spelling.'
        for delta in (dict(graph=other),dict(intent='Different words'),dict(taskOnly='editor'),
                      dict(taskOnly=None),dict(keep=False),dict(share=True)):
            with self.subTest(fields=list(delta)), self.assertRaises(ValueError):
                self.studio.request('build',dict(self.ticket(),**delta),local_log=True)
        ticket = self.ticket()
        self.assertEqual(self.calls,[])
        self.studio.request('build',ticket,local_log=True)
        with self.assertRaises(ValueError):
            self.studio.request('build',ticket,local_log=True)
        self.assertEqual(len(self.calls),1)

    def test_no_scope_inference_or_mixed_operation(self):
        for extra in (dict(taskOnly=None),dict(taskOnly=''),dict(taskOnly=1),dict(taskOnly=[]),
                      dict(taskOnly='brief'),dict(taskOnly='review'),dict(taskOnly='missing'),
                      dict(share=True),dict(shareLarge=True),dict(repair='definition'),
                      dict(mode='local'),dict(reuse='d'*64),dict(path=['child']),
                      dict(update={'id':'a','pin':'f'*64}),
                      dict(intent='Rename draft as "New" version 2.0.0')):
            with self.subTest(extra=extra),self.assertRaises(ValueError):
                self.ticket(**extra)
        with self.assertRaises(ValueError):
            self.studio.request('build',dict(self.request,mode='local',intent='Rename scout to Other'))
        self.assertFalse(self.calls)

    def test_noop_graph_extra_key_blank_and_combined_question_are_rejected(self):
        for change in (dict(prompt=' \n'),dict(prompt=self.old),dict(prompt=1),dict(graph='{}'),
                       dict(access={}),dict(question='Keep both?'),dict(question=' ')):
            self.reply = dict(prompt=self.new, question='', summary='A revision.')
            self.reply.update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.send()
        self.assertEqual(len(self.calls),7)
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_selected_task_cannot_claim_tools_outside_its_scope(self):
        self.reply['prompt'] = 'Use read_source to inspect an original.'
        with self.assertRaisesRegex(ValueError,'access'):
            self.send(taskOnly='editor')
        self.assertEqual(len(self.calls),1)
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_saved_turn_binds_task_reply_and_result(self):
        saved = []
        builder.propose(self.g,self.request['intent'],self.turn,saved.append,task_only='scout')
        self.assertEqual(len(saved),1)
        record = saved[0]
        self.assertEqual(record['reply'],self.reply)
        self.assertEqual(record['format'],16)
        for delta in (dict(taskOnly='editor'),dict(reply=dict(self.reply,prompt='Other.')),
                      dict(source=deepcopy(self.g)|{'version':'2.2.2'}),dict(result='c'*64),
                      dict(request='a'*64),dict(intent='Other'),dict(share=True),dict(format=15)):
            with self.subTest(fields=list(delta)),self.assertRaises(ValueError):
                builder.reopen(dict(record,**delta))

    def test_changed_source_during_call_stops_before_receipt(self):
        kept = []
        def mutate(prompt,schema):
            self.g['nodes'][2]['label']='Revised after review'
            return self.turn(prompt,schema)
        with self.assertRaisesRegex(ValueError,'changed'):
            builder.propose(self.g,self.request['intent'],mutate,kept.append,task_only='scout')
        self.assertFalse(kept)

    def test_large_prompt_requires_review_and_stays_complete(self):
        text = '底稿 ' * 12500
        self.g['nodes'][1]['config']['prompt']=text
        with self.assertRaisesRegex(ValueError,'UTF-8'):
            self.ticket()
        view = self.studio.request('build-preview',dict(self.request,fullPrompt=True),local_log=True)
        self.assertIn(text,view['prompt'])
        self.assertGreater(view['bytes'],65536)
        self.assertFalse(self.calls)

    def test_mcp_can_compare_but_cannot_send_the_window_ticket(self):
        s = bridge.Session(home=self.root / 'test_mcp', actor='mcp')
        self.addCleanup(s.close)
        view = s.call('build-preview', self.request)
        ticket = self.ticket()
        self.assertEqual(ticket['material'], view['material'])
        with self.assertRaisesRegex(ValueError, 'Studio or the CLI'):
            s.call('build', ticket)
        self.assertFalse(self.calls)
        result = self.studio.request('build', ticket, local_log=True)
        change = dict(op='update', id='scout',
                      fields=dict(config=result['graph']['nodes'][1]['config']))
        request = dict(graph=self.g, expected=result['base'], changes=[change])
        self.assertEqual(s.call('graph-edit', request)['graph'], result['graph'])
        with self.assertRaises(ValueError):
            s.call('graph-edit', dict(request, expected=graph.digest(result['graph'])))
        self.assertEqual(len(self.calls), 1)

    def test_changed_identity_routing_and_access_must_not_be_accepted(self):
        original = deepcopy(self.g)
        kept = []
        patched = deepcopy(self.g)
        patched['nodes'][1]['config']['prompt'] = self.new
        for n in range(4):
            draft = deepcopy(patched)
            if n == 0:
                draft['nodes'][1]['config'].pop('access')
            elif n == 1:
                draft['nodes'][2]['label'] = 'Changed'
            elif n == 2:
                draft['nodes'][-1]['config']['criteria'] = ['Approve any result']
            else:
                draft['edges'][0]['port'] = 'different'
            with self.subTest(case=n),patch.object(edits, 'edit', return_value={'graph':draft}), \
                    self.assertRaisesRegex(ValueError, 'Other parts'):
                builder.propose(self.g, self.request['intent'], self.turn, kept.append,
                                task_only='scout')
        self.assertEqual(self.g, original)
        self.assertFalse(kept)

    def test_keep_is_optional_and_reconstructing_an_older_prompt_does_not_retry(self):
        self.assertNotIn('receipt', self.send(keep=False))
        self.assertFalse(list(self.studio.proposals.glob('*.json')))
        item = self.send()
        with patch('builder_task._RULES', 'New revision of authoring instructions.'):
            old = self.studio.proposal(item['receipt'])
        self.assertFalse(old['sameInstructions'])
        self.assertEqual(old['graph'], item['graph'])
        self.assertEqual(len(self.calls), 2)

    def test_question_does_not_disclose_another_agent(self):
        self.reply = dict(prompt='', summary='Check this first.', question='Which input?')
        question = self.send(taskOnly='editor')
        self.assertNotIn(self.old, self.calls[0][0])
        self.assertIn('Check the confidential sources.', self.calls[0][0])
        self.assertIn('"access":"empty"', self.calls[0][0])
        self.assertEqual(question['taskOnly'], 'editor')
        self.assertEqual(question['graph'], self.g)
        self.assertEqual(question['question'], 'Which input?')
        self.assertEqual(len(self.calls), 1)

    def test_bridge_preview_retains_its_existing_permissions(self):
        bridge._validate('build-preview',self.request)
        with self.assertRaises(ValueError):
            bridge._validate('build-preview',dict(self.request,taskOnly=True))
        p = self.studio.request('build-preview',self.request)
        self.assertEqual(p['taskOnly'],'scout')
        self.assertNotIn('hidden-method',p['prompt'])
        self.assertEqual(self.calls,[])
