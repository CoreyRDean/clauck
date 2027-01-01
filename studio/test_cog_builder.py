"""Temporary Cogs and simulated turns only. A suggestion cannot confer a grant."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import app
import cog_builder
import graph
import structured


class CogBuilder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.calls = []
        self.studio = app.Studio(Path(tmp.name), self.invoke)
        self.addCleanup(self.studio.stop)
        self.port = dict(port='brief', type='text', when='always', required=True)
        self.config = dict(prompt='', fields=['result'], access=dict(instructions=[], tools=[]))
        self.step = dict(id='answer', kind='agent', label='Researcher', out='object', config=self.config)
        self.spec = dict(name='Unsent name', version='1.0.0', inputs=[self.port], step=self.step)
        self.source = dict(target='new', spec=self.spec)
        self.request = dict(mode='codex', intent='Design a public research scout.', cogDraft=self.source)
        self.search = dict(kind='capability', name='choose_searches', reason='Find leads.',
                           level='required', data='Approved public topic.')
        self.reply = dict(summary='Review the job.', question='', label='Public scout',
                          prompt='Find public leads. Identify open questions.', inputs=[], output='', fields=[],
                          resources=[self.search])

    def invoke(self, prompt, schema, cancel=None):
        self.calls.append((prompt, schema, hasattr(cancel, 'studio_wait')))
        return deepcopy(self.reply), dict(simulated=True)

    def ask(self, op, data):
        return self.studio.request(op, data, local_log=True)

    def ticket(self, **options):
        data = dict(self.request, **options)
        view = self.ask('build-preview', data)
        return dict(data, ticket=view['ticket'], material=view['material'], confirmed=True, longRequest=False)

    def send(self, **options):
        return self.ask('build', self.ticket(**options))

    def test_one_turn_bound_to_exact_draft_and_existing_wait_controls(self):
        baseline = deepcopy(self.source)
        hint = self.ask('build-check', self.request)
        view = self.ask('build-preview', self.request)
        structured.validate(view['schema'])
        self.assertTrue(structured.matches(self.reply, view['schema']))
        self.assertEqual(hint, dict(bytes=len(view['prompt'].encode()), files=0))
        self.assertFalse(self.calls)
        approved = dict(self.request, ticket=view['ticket'], material=view['material'], confirmed=True, longRequest=False)
        answer = self.ask('build', approved)
        self.assertEqual(self.calls, [(view['prompt'], view['schema'], True)])
        self.assertEqual(answer['base'], graph.digest(baseline))
        self.assertEqual(answer['material'], view['material'])
        self.assertEqual(set(answer['design']), {'inputs', 'output', 'fields', 'prompt', 'label'})
        self.assertEqual(answer['suggestions'], [self.search])
        self.assertEqual(self.source, baseline)
        self.assertNotIn('access', str(answer))
        self.assertFalse(list(self.studio.proposals.iterdir()))
        with self.assertRaises(ValueError):
            self.ask('build', approved)
        self.assertEqual(len(self.calls), 1)

    def test_no_inventory_pins_accounts_graph_or_contract_data(self):
        self.source['target'] = 'instance'
        self.config.update(prompt='Read the brief.', needs=dict(read_source='required'),
                           access=dict(instructions=[dict(id='studio/hidden-revision', digest='f'*64)],
                                       tools=['read_source'], mcp=[dict(server='local-alias', registration='a'*64,
                                       tools=[dict(name='internal-operation', digest='b'*64)])]))
        view = self.ask('build-preview', self.request)
        self.send()
        for value in ('brief', 'Researcher', 'Read the brief.', 'read_source', 'connectedTools', 'portsLocked'):
            self.assertIn(value, view['prompt'])
        for value in ('Unsent name', 'hidden-revision', 'f'*64, 'a'*64, 'b'*64, 'local-alias', 'internal-operation'):
            self.assertNotIn(value, view['prompt'])
        self.assertEqual(self.calls[0][0], view['prompt'])
        self.source['target'] = 'library'
        with self.assertRaises(ValueError):
            self.ask('build-preview', self.request)

    def test_explicit_empty_and_run_defaults_remain_distinct(self):
        first = self.ask('build-preview', self.request)
        del self.config['access']
        second = self.ask('build-preview', self.request)
        self.assertIn('"empty"', first['prompt'])
        self.assertIn('"default"', second['prompt'])
        self.assertNotEqual(first['material'], second['material'])
        self.assertFalse(self.calls)

    def test_drift_suppresses_send_even_when_prompt_is_identical(self):
        self.config['access']['instructions'] = [dict(id='studio/research', digest='b'*64)]
        ticket = self.ticket()
        self.config['access']['instructions'][0]['digest'] = 'a'*64
        with self.assertRaisesRegex(ValueError, 'Review'):
            self.ask('build', ticket)
        for change in ({'intent': 'Try a different source.'}, {'confirmed': False},
                       {'fullPrompt': True}, {'cogDraft': dict(self.source, target='library')}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.ask('build', dict(self.ticket(), **change))
        self.assertFalse(self.calls)

    def test_exclusive_window_scope(self):
        for name in ('path', 'keep', 'repair', 'taskOnly', 'reuse', 'graph', 'update', 'wireEditor', 'share'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.ticket(**{name: 'x'})
        with self.assertRaises(ValueError):
            self.studio.request('build-preview', self.request)
        with self.assertRaises(ValueError):
            self.studio.request('build', self.ticket())
        with self.assertRaises(ValueError):
            self.ticket(mode='local')
        self.assertFalse(self.calls)

    def test_long_request_requires_exact_review(self):
        self.request['intent'] = 'X' * 69000
        with self.assertRaisesRegex(ValueError, 'UTF-8'):
            self.ticket()
        with self.assertRaisesRegex(ValueError, 'longer'):
            self.send(fullPrompt=True)
        self.assertFalse(self.calls)
        self.ask('build', dict(self.ticket(fullPrompt=True), longRequest=True))
        self.assertIn(self.request['intent'], self.calls[0][0])
        self.assertEqual(len(self.calls), 1)

    def test_question_is_not_a_proposal(self):
        self.reply.update(question='Which audience?', label='', prompt='', resources=[])
        self.assertNotIn('design', self.send())
        for diff in ({'resources': [self.search]}, {'prompt': 'Do this.'}, {'fields': ['surprise']}):
            with self.subTest(diff=diff), self.assertRaises(ValueError):
                self.reply.update(diff)
                self.send()
            self.reply.update(prompt='', fields=[], resources=[])

    def test_new_ports_and_output_fields_but_keep_instance_wiring(self):
        self.reply.update(inputs=[dict(self.port, port='topic')], output='sources', fields=['notes', 'citations'])
        self.assertEqual(self.send()['design']['fields'], self.reply['fields'])
        self.source['target'] = 'instance'
        with self.assertRaisesRegex(ValueError, 'wiring'):
            self.send()
        self.reply.update(inputs=[], output='')
        with self.assertRaisesRegex(ValueError, 'output fields'):
            self.send()
        self.reply.update(fields=[])
        self.assertEqual(self.send()['design']['inputs'], [self.port])

    def test_bad_rows_cannot_launder_grants_local_paths_or_invalid_jobs(self):
        before = deepcopy(self.reply)
        changes = [dict(access={}), dict(provider='other'), dict(prompt='Open /Users/sample/Library/a'),
                   dict(fields=['same', 'same']), dict(output='brief'), dict(inputs=[dict(self.port, grant=True)]),
                   dict(inputs=[dict(self.port, when='only-true')]), dict(inputs=[dict(self.port, type='number')]),
                   dict(resources=[self.search, self.search]), dict(resources=[dict(self.search, digest='a'*64)]),
                   dict(resources=[dict(self.search, name='make_payment')]),
                   dict(resources=[self.search, dict(self.search, name='search_web')])]
        for change in changes:
            self.reply = dict(before, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.send()
        self.assertEqual(len(self.calls), len(changes))
        self.assertFalse(list(self.studio.proposals.iterdir()))

    def test_reject_local_material_before_sending(self):
        for value in ('Source:/Users/sample/Library/original.md', 'Source:\u200b/Users/sample/private.md',
                      '“/Users/sample/work”', '~/private/source.md', r'\u002fUsers\u002fsample/notes', 'file:///home/local',
                      '%2Ftmp%2Fprivate'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.ticket(intent='Read ' + value)
        self.assertFalse(self.calls)

    def test_public_url_segments_do_not_count_as_local_paths(self):
        self.ticket(intent='Review https://example.org/Users/guide and explain the URL')
        self.assertFalse(self.calls)

    def test_local_check_is_read_only_and_checks_canvas_pins(self):
        layout = dict(center=dict(x=300, y=50), view=dict(x=0, y=0, z=1), cards=[])
        data = dict(cogDraft=self.source, layout=layout, priorAccess=deepcopy(self.config['access']))
        self.config['prompt'] = 'Read a brief.'
        pin = dict(id='studio/research', digest='b'*64)
        self.config['access']['instructions'] = [pin]
        layout['cards'].append(dict(pin, kind='skill', x=5, y=0))
        with self.assertRaises(ValueError):
            self.studio.request('cog-check', data)
        with self.assertRaises(ValueError):
            self.ask('cog-check', data)  # Missing on this Mac. Never bind by name alone.
        data['priorAccess'] = deepcopy(self.config['access'])
        self.assertEqual(self.ask('cog-check', data), dict(checked=graph.digest(self.source)))
        layout['cards'][0]['digest'] = 'c'*64
        with self.assertRaisesRegex(ValueError, 'different skill'):
            self.ask('cog-check', data)
        self.assertFalse(self.ask('cog-list', {})['items'])
        self.assertFalse(self.calls)

    def test_late_change_while_composing(self):
        view = cog_builder.preview(self.source, 'Edit this task.')
        def late(*_):
            self.step['label'] = 'Manual change'
            return self.reply, {}
        with self.assertRaisesRegex(ValueError, 'changed'):
            cog_builder.propose(self.source, view, late)
