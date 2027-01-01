"""Synthetic Studio homes and fake in-process responses only."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agent_access
import app
import audit
import bridge
import builder
import codex_adapter
import engine
from examples import cycle, node
import graph
import packet
import ref_tools
import schedules


def workflow(access, sibling=False):
    nodes = [node('note', 'Note', 'input', 0),
             node('agent', 'Agent', 'agent', 1, out='object', prompt='Label', fields=['title'], access=access)]
    if sibling:
        nodes.append(node('other', 'Other', 'agent', 2, out='object', prompt='Compare', fields=['title']))
    return cycle('Read', nodes, [('note', n['id']) for n in nodes[1:]])


class ResourceEdits(unittest.TestCase):
    def test_builder_keeps_scoped_resources_local_and_prevents_silent_widening(self):
        access = dict(instructions=[dict(id='studio/private-skill',digest='d'*64)], tools=[])
        g = workflow(access)
        for replacement in (False,True):
            for inject in (False,True):
                draft = copy.deepcopy(g)
                agent = draft['nodes'][1]
                if replacement:
                    agent['id'] = draft['edges'][0]['to'] = 'replacement'
                agent['config']['prompt']='Refine it'
                del agent['config']['access']
                if inject:
                    agent['config']['access'] = dict(instructions=access['instructions'], tools=['read_source'], runTools=True)
                def send(prompt, schema):
                    self.assertNotIn('private-skill', prompt)
                    reply = dict(graph=graph.encode(draft).decode(),summary='Refine',question='')
                    return reply, dict(adapter='codex',outputDigest=graph.digest(reply))
                records=[]
                def keep(record):
                    records.append(record)
                    return graph.digest(record)
                result=builder.propose(g, 'Refine the wording', send, keep, share=True)
                changed=result['graph']['nodes'][1]['config']
                self.assertEqual(changed['prompt'],'Refine it')
                self.assertEqual(changed['access'],dict(instructions=[],tools=[]) if replacement else access)
                self.assertEqual(builder.reopen(records[0])['graph'],result['graph'])


class AgentAccess(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.root), CODEX_HOME=str(self.root / 'unused'))
        env.start()
        self.addCleanup(env.stop)
        self.assertEqual(Path.home(), self.root)
        self.calls = []
        self.studio = self.open_studio()
        self.private = 'Synthetic private text.\r\n'
        row = self.local('agent-add', name='draft', text=self.private)
        self.pin = dict(id=row['id'], digest=row['digest'])
        self.access = dict(instructions=[self.pin], tools=[])
        self.g = workflow(self.access)
        self.args = dict(graph=self.g, inputs={'note': 'Mint'}, grants=['inference'],
                         occurrence='a' * 32, callLimit=2)

    def open_studio(self):
        local = app.Studio(self.root / 'studio', invoke=self.invoke)
        local.engine.model_ready = lambda: True
        self.addCleanup(local.pool.shutdown)
        return local

    def invoke(self, prompt, schema, cancel, reader=None):
        self.calls.append((prompt, schema, reader))
        if reader:
            reader.call('list_sources', {})
        return dict(title='Label'), dict(tools=reader is not None, simulated=True)

    def local(self, op, **data):
        return self.studio.request(op, data, local_log=True)

    def consent(self, **data):
        review = self.local('agent-review', **(data or dict(graph=self.g)))
        return dict(ticket=review['ticket'], confirmed=True)

    def start(self, **changes):
        args = dict(self.args, **changes)
        args.setdefault('accessConsent', self.consent(graph=args['graph']))
        key = self.local('start', **args)['id']
        self.studio.wait_for_work()
        self.assertFalse(self.studio.errors)
        return self.studio.engine.peek(key)

    def test_run_tools_are_an_explicit_opt_in_and_do_not_grant_access(self):
        import builder_resources
        access = dict(self.access, runTools=True)
        for invalid in (False, 1, 'true', {}, None):
            with self.assertRaises(ValueError):
                workflow(dict(access, runTools=invalid))
        for bad in (dict(access, instructions=[]), dict(access, mcp=[])):
            with self.assertRaises(ValueError):
                workflow(bad)
        g = workflow(access)
        row = self.local('agent-review', graph=g)['agents'][0]
        self.assertTrue(row['runTools'])
        self.assertEqual(row['tools'], [])
        self.assertFalse(engine.work_agents(engine._Plan(self.g)))
        self.assertEqual(engine.work_agents(engine._Plan(g)), {'agent'})
        safe = builder_resources.context(g, 'Investigate this topic', False)
        self.assertNotIn(self.pin['id'], str(safe))
        self.assertEqual('runTools', safe['configuredAgents']['agent']['mode'])
        with self.assertRaises(ValueError):
            self.local('start', **dict(self.args, graph=g, accessConsent=self.consent()))
        run = self.start(graph=g)
        self.assertEqual('completed', run['status'])
        self.assertIn(self.private.split('.')[0], self.calls[0][0])
        self.assertIsNone(self.calls[0][2])
        self.assertFalse(any('workTools' in e for e in run['events']))
        audit.trace(run, engine._Plan.for_run(run))

    def test_both_search_and_skill_have_a_private_phase_and_replay(self):
        import agent_search
        import attempt_history
        from test_agent_files import POLICY
        from test_public_research import CHOICE, QUERY

        def invoke(prompt, schema, cancel, reader):
            self.assertIn('Synthetic private', prompt)
            public, fields = reader.research.begin(prompt, schema)
            for word in ('Mint', 'title', 'Synthetic private', self.pin['id']):
                self.assertNotIn(word, str([public, fields, reader.tools, reader.instructions()]))
            self.assertIn('Public lead', reader.call('search_web', {'query':QUERY}))
            with self.assertRaises(ValueError):
                reader.call('list_files', {})
            adapter = codex_adapter._ReferenceTools(reader)
            item = dict(id='test', tool='open_task', arguments={}, status='inProgress')
            adapter.item('item/started', item)
            params = dict(tool='open_task', arguments={}, callId='test')
            reply = adapter.respond(dict(id=1, params=params))
            adapter.item('item/completed', dict(item, status='completed', success=True))
            self.assertTrue(reader.research.window.closed)
            self.assertFalse(reader.research.guidance)
            skill, assignment = reply['result']['contentItems']
            self.assertIn('Synthetic private', skill['text'])
            task = json.loads(assignment['text'])
            self.assertEqual(prompt, skill['text'] + task['assignment'])
            self.assertEqual(schema, task['schema'])
            self.assertIn('Mint', task['assignment'])
            self.assertIn('error', reader.call('search_web', dict(query='Mint')))
            self.assertIn('files', json.loads(reader.call('list_files', {})))
            self.assertNotIn('list_sources', reader.names)
            with self.assertRaises(ValueError):
                reader.call('open_task', {})
            return reader.research.finish(dict(f1='Ready')), dict(tools=True, simulated=True)

        self.invoke = invoke
        self.studio = self.open_studio()
        g = workflow(dict(self.access, runTools=True))
        research = dict(CHOICE, agents={'agent':'studies'})
        with patch.object(agent_search, 'search', return_value={'text':'Public lead'}) as fake:
            run = self.start(graph=g, workTools=dict(policy=POLICY, confirmed=True, research=research))
        self.assertEqual('completed', run['status'])
        self.assertEqual('Ready', run['states']['agent']['output']['title'])
        self.assertEqual([call.args[0] for call in fake.call_args_list], [QUERY])
        self.assertEqual(run['callBudget']['used'], 1)
        self.assertNotIn('Synthetic private', str(run))
        plan = engine._Plan.for_run(run)
        audit.trace(run, plan)
        detail = attempt_history.describe(run)
        self.assertNotIn('Synthetic private', str(detail))
        self.assertIn('selectionRecorded', str(detail))
        policy = next(e['workTools'] for e in run['events'] if 'workTools' in e)
        saved = copy.deepcopy(run)
        event = next(e for e in saved['events'] if e.get('record', {}).get('tool') == 'open_task')
        event['record']['response'] = graph.digest('substituted')
        event['workBinding'] = engine.work_binding(saved, 'agent', event['attempt'], policy,
                                                   event['ordinal'], event['record'])
        with self.assertRaisesRegex(ValueError, 'Changed private assignment'):
            audit.trace(saved, plan)
        inf = next(e for e in run['events'] if e['event'] == 'inference')
        inf['request'] = graph.digest('other')
        with self.assertRaisesRegex(ValueError, 'Agent request'):
            audit.trace(run, plan)

    def test_local_only_and_exact_shape(self):
        for name in agent_access.OPS:
            with self.assertRaises(ValueError):
                self.studio.request(name, {})
        for bad in (dict(self.access, full=True), dict(self.access, tools=['shell']),
                    dict(self.access, tools=['read_source'] * 2), dict(self.access, instructions=[self.pin] * 2),
                    dict(self.access, instructions=[dict(self.pin, id='../sensitive')]),
                    dict(self.access, instructions=[dict(self.pin, text='editable')])):
            with self.assertRaises(ValueError):
                workflow(bad)
        with self.assertRaises(ValueError):
            self.local('start', **self.args)
        with self.assertRaises(ValueError):
            self.studio.request('start', dict(self.args, accessConsent=self.consent()))
        with self.assertRaises(ValueError):
            self.local('start', **dict(self.args, graph=dict(self.g, name='Edited'), accessConsent=self.consent()))
        with self.assertRaises(ValueError):
            self.local('start', **dict(self.args, accessConsent=dict(self.consent(), confirmed=1)))
        for actor in ('mcp', 'cli'):
            with self.assertRaises(ValueError):
                bridge.Session(actor=actor, home=self.root)._authorize('start', self.args)
        with self.assertRaisesRegex(ValueError, 'Agent access'):
            schedules._configuration(dict(id='local', graph=self.g, grants=['inference'], inputs={'note': 'Mint'},
                                          step=False, confirmed=True, revision=1, rule={'type': 'manual'}), 1)
        self.assertFalse(self.calls)

    def test_exact_request_and_offline_audit(self):
        grant = self.consent()
        done = self.start(accessConsent=grant)
        self.assertEqual(done['status'], 'completed')
        prompt, schema, reader = self.calls[0]
        self.assertEqual(json.loads(prompt.splitlines()[1])[0]['text'], self.private)
        event = next(e for e in done['events'] if e['event'] == 'inference')
        self.assertEqual(event['request'], graph.digest([prompt, schema]))
        self.assertNotIn('Synthetic private', str(done))
        self.assertNotIn(grant['ticket'], str(done))
        (self.studio.home / 'agent-skills/draft.md').unlink()
        raw = packet.evidence(done)
        self.assertEqual(packet.verify(raw, packet.sha(raw))['journal.json'], graph.encode(done))
        for field in ('accessBinding', 'request'):
            changed = copy.deepcopy(done)
            changed['events'][event['seq']-1][field] = 'f'*64
            with self.assertRaises(ValueError):
                audit.trace(changed, engine._Plan(self.g))
        with self.assertRaises(ValueError):
            self.local('start', **dict(self.args, accessConsent=grant, occurrence='b'*32))

    def test_stale_before_dispatch(self):
        paused = self.start(step=True)
        key = paused['id']
        self.assertFalse(self.calls)
        (self.studio.home / 'agent-skills/draft.md').write_text('replaced')
        self.local('action', id=key, command='resume')
        self.studio.wait_for_work()
        result = self.studio.engine.peek(key)
        self.assertIn('Reload the catalog', result['states']['agent']['error'])
        self.assertFalse(self.calls)
        with self.assertRaises(ValueError):
            self.consent(id=key)

    def test_restart_reconnect_does_not_dispatch_or_grant_other_runs(self):
        run = self.start(step=True)
        key = run['id']
        self.studio = self.open_studio()
        self.assertFalse(self.local('read', id=key)['accessConnected'])
        with self.assertRaises(ValueError):
            self.local('action', id=key, command='resume')
        with self.assertRaises(ValueError):
            self.studio.engine.advance(key)
        with self.assertRaises(ValueError):
            self.local('agent-reconnect', id=key, accessConsent=self.consent())
        approval = self.consent(id=key)
        self.local('agent-reconnect', id=key, accessConsent=approval)
        self.assertTrue(self.local('read', id=key)['accessConnected'])
        with self.assertRaises(ValueError):
            self.local('agent-reconnect', id=key, accessConsent=approval)
        with self.assertRaises(ValueError):
            self.studio.request('action', dict(id=key, command='resume'))
        self.assertFalse(self.calls)
        self.local('action', id=key, command='resume')
        self.studio.wait_for_work()
        self.assertEqual(len(self.calls), 1)

    def test_nested_user_instruction_and_no_sibling_leak(self):
        path = self.root / '.codex/AGENTS.md'
        path.parent.mkdir(mode=0o700)
        path.write_text('User fixture')
        row = next(row for row in self.local('agent-catalog')['instructions'] if row['kind'] == 'agents')
        pin = dict(id=row['id'], digest=row['digest'])
        self.assertEqual(self.local('agent-preview', **pin)['text'], 'User fixture')
        child = workflow(dict(instructions=[pin], tools=[]))
        g = cycle('Nested', [node('note', 'Note', 'input', 0),
                             node('nested', 'Child', 'cycle', 1, out='object', pin=graph.digest(child)),
                             node('other', 'Other', 'agent', 1, out='object', prompt='Other', fields=['title'])],
                  [('note', 'nested'), ('note', 'other')], [child])
        review = self.local('agent-review', graph=g)
        self.assertEqual([a['node'] for a in review['agents']], ['nested/agent'])
        done = self.start(graph=g)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(sum('User fixture' in p for p, _, _ in self.calls), 1)
        self.assertNotIn('User fixture', str(done))
        audit.trace(done, engine._Plan(g))

    def test_tool_subset_and_legacy_sibling(self):
        for tools in (['list_sources'], []):
            self.calls.clear()
            g = workflow(dict(self.access, tools=tools), sibling=True)
            if tools:
                with self.assertRaises(ValueError):
                    self.start(graph=g)
            with patch.object(self.studio, 'reference_input', return_value=({'note': 'Mint'}, 'b'*64)):
                self.studio.engine.reader_factory = lambda *args: ref_tools.Reader({'S1/file': b'notes'})
                done = self.start(graph=g, references={}, occurrence=('d' if tools else 'e') * 32)
            self.assertEqual(done['status'], 'completed')
            for prompt, _, reader in self.calls:
                if 'Synthetic private' not in prompt:
                    self.assertEqual(len(reader.tools), 3)
                elif tools:
                    route = codex_adapter._ReferenceTools(reader)
                    self.assertEqual(route.names, {'list_sources'})
                    with self.assertRaises(codex_adapter.AdapterError):
                        route.identity(dict(callId='abc', tool='read_source', arguments={}), 'callId')
                else:
                    self.assertIsNone(reader)
            audit.trace(done, engine._Plan(g))

    def test_other_agents_originals_dont_create_an_empty_tool_session(self):
        from test_agent_files import POLICY
        from test_public_research import CHOICE

        def invoke(prompt, schema, cancel, reader=None):
            self.calls.append((prompt, reader))
            if 'Synthetic private' in prompt:
                if reader:
                    self.assertEqual(codex_adapter._ReferenceTools(reader).names, {'list_sources'})
                    reader.call('list_sources', {})
            else:
                self.assertIsNotNone(reader)
                reader.research.begin(prompt, schema)
                reader.call('open_task', {})
                reader.call('list_sources', {})
            return dict(title='Result'), dict(simulated=True, tools=reader is not None)

        self.invoke = invoke
        self.studio = self.open_studio()
        self.studio.engine.reader_factory = lambda *args: ref_tools.Reader({'S1/file': b'notes'})
        policy = dict(POLICY, files=False)
        for tools in ([], ['list_sources']):
            self.calls.clear()
            g = workflow(dict(self.access, tools=tools, runTools=True), sibling=True)
            work = dict(confirmed=True, policy=policy, research=dict(CHOICE, agents={'other':'primary'}))
            with patch.object(self.studio, 'reference_input', return_value=({'note':'Mint'}, 'b'*64)):
                r = self.start(graph=g, workTools=work, references={}, occurrence=('c' if tools else 'd')*32)
            self.assertEqual('completed', r['status'])
            selected = next(reader for prompt, reader in self.calls if 'Synthetic private' in prompt)
            self.assertEqual(selected is not None, bool(tools))
            start = next(e for e in r['events'] if e['event']=='started' and e['node']=='agent')
            self.assertEqual('workTools' in start, bool(tools))
            self.assertNotIn('research', start.get('workTools', {}))
            audit.trace(r, engine._Plan.for_run(r))

    def test_reader_denies_unadvertised_tools_at_both_boundaries(self):
        reader = ref_tools.Reader({'S1/file': b'private'})
        reader.restrict(['list_sources'])
        self.assertEqual(json.loads(reader.call('read_source', {'id': 'S1/file'})),
                         {'error': 'Source request rejected.'})
        self.assertNotIn('private', str(reader.evidence))
        with self.assertRaises(ValueError):
            reader.restrict(['search_sources'])

    def test_one_use_expiry_duplicate_and_distinct_occurrences(self):
        with patch.object(agent_access.time, 'monotonic', return_value=1):
            expired = self.consent()
        with patch.object(agent_access.time, 'monotonic', return_value=302):
            with self.assertRaises(ValueError):
                self.local('start', **dict(self.args, accessConsent=expired))
        first = self.start(step=True)
        second = self.start(step=True, occurrence='b'*32)
        self.studio = self.open_studio()
        replay = self.local('start', **dict(self.args, step=True, accessConsent=self.consent()))
        self.assertFalse(replay['created'])
        self.assertFalse(self.local('read', id=first['id'])['accessConnected'])
        with self.assertRaises(ValueError):
            self.local('agent-reconnect', id=second['id'], accessConsent=self.consent(id=first['id']))
        self.assertFalse(self.studio.agent_grants)
        self.assertFalse(self.calls)

    def test_more_than_sixteen_short_instructions(self):
        pins = []
        for i in range(20):
            row = self.local('agent-add', name='short'+str(i), text='Use the numbered item '+str(i))
            pins.append(dict(id=row['id'], digest=row['digest']))
        g = workflow(dict(instructions=pins, tools=[]))
        review = self.local('agent-review', graph=g)
        self.assertEqual(len(review['agents'][0]['instructions']), 20)
        self.assertFalse(self.calls)

    def test_empty_access_uses_final_utf8_request_limit(self):
        result = self.start(graph=workflow(dict(instructions=[], tools=[])))
        grant = agent_access.Grant(self.studio.home, result)
        full = 'é' * (graph.LIMIT // 2)
        self.assertEqual(grant.prepare(result, 'agent', full), full)
        with self.assertRaisesRegex(engine.AgentRequestTooLarge, '2,000,001 bytes'):
            grant.prepare(result, 'agent', full+'X')

    def test_oversized_prompt_and_preflight_drift(self):
        row = self.local('agent-add', name='large', text='x'*65536)
        g = workflow(dict(instructions=[dict(id=row['id'], digest=row['digest'])], tools=[]))
        result = self.start(graph=g)
        self.assertEqual(result['states']['agent']['status'], 'completed')
        self.assertEqual(len(self.calls), 1)
        self.assertIn('x'*65536, self.calls[0][0])
        self.assertIn('Mint', self.calls[0][0])
        self.calls.clear()
        approval = self.consent()
        (self.studio.home / 'agent-skills/draft.md').write_text('new')
        with self.assertRaises(ValueError):
            self.local('start', **dict(self.args, occurrence='c'*32, accessConsent=approval))
        self.assertFalse(self.calls)
