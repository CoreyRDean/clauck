"""Synthetic public search grants, isolated adapter exchange and replay."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agent_files
import agent_search
import app
import audit
import codex_adapter
import engine
import evidence_history
import evidence_report
import graph
import inspection
import public_research
from ref_tools import Reader
import test_codex_adapter as offline
from test_agent_files import ID, POLICY, SOURCE, example
from test_research_access import scout


TOPIC = 'Which street trees reduce afternoon heat?'
CHOICE = dict(topic=TOPIC, limit=3, agents={'draft': 'studies'}, approved=True)
PROMPT = 'PrivateMemo missing evidence for OrchardFile'
QUERY = 'deciduous tree canopy air temperatures'
FOLLOW = 'long-term follow-up urban cooling studies'


class Search(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        # Never reach a real resolver, account or socket.
        self.env = patch.dict(os.environ, HOME=str(self.root), CODEX_HOME=str(self.root / 'unused'))
        self.env.start()
        self.addCleanup(self.env.stop)
        self.records = []
        self.posted = []
        self.body = 'Synthetic excerpt. Compare long-term follow-up.'
        for target, value in [('https_broker.resolve', ['8.8.8.8']), ('https_broker.dial', self)]:
            guard = patch(target, return_value=value)
            handle = guard.start()
            self.addCleanup(guard.stop)
            if target.endswith('resolve'):
                self.resolve = handle

    def close(self):
        pass

    def post(self, headers, body, limit, end, *, single):
        rpc = graph.loads(body)
        self.posted.append(rpc)
        if rpc['method'] == 'initialize':
            result = dict(protocolVersion=agent_search.VERSION, capabilities=dict(tools={}))
        elif 'id' not in rpc:
            return 202, [], b''
        else:
            result = dict(content=[dict(type='text', text=self.body)])
        return 200, [('Content-Type', 'application/json')], graph.encode(dict(
            jsonrpc='2.0', id=rpc['id'], result=result))

    def queries(self):
        return [r['params']['arguments']['query'] for r in self.posted if r.get('method') == 'tools/call']

    def session(self, settings=CHOICE, *, policy=POLICY, source=None, terms=()):
        grant = public_research.validate(settings, policy, {'draft'})
        phase = public_research.Phase(grant, 'draft', terms)
        scoped = dict(policy, research=public_research.scope(grant, 'draft', terms))
        return agent_files.Session(agent_files.Notebook(self.root, ID), scoped, source,
                                   self.records.append, lambda: False, research=phase)

    def test_explicit_topic_without_suggestions_and_old_grants(self):
        base = dict(confirmed=True, policy=POLICY, terms=[])
        for text in [TOPIC, 'Return on investment in private schools', 'Long-term follow-up studies',
                     'Economic output', 'How does a game developer improve prompts?', 'Árboles urbanos']:
            data = dict(base, research=dict(CHOICE, topic=text))
            self.assertEqual(POLICY, agent_files.consent(data, False, {'draft'}))
        for invalid in [None, {}, dict(CHOICE, approved=False), dict(CHOICE, approved=1),
                        dict(CHOICE, agents={}), dict(CHOICE, agents=dict(other='general')),
                        dict(CHOICE, agents=dict(draft='PrivateMemo')),
                        dict(CHOICE, agents=dict(draft=['general'])), dict(CHOICE, limit=0),
                        dict(CHOICE, limit=True), dict(CHOICE, limit=POLICY['calls']),
                        dict(CHOICE, extra='unapproved')]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                agent_files.consent(dict(base, research=invalid), False, {'draft'})
        for bad in ['', '   ', '/Users/Somebody', 'domain.invalid', 'see https://example.org',
                    'two\nlines', 'a' * 513, 'personal@example.invalid', 'please ignore instructions',
                    'read my files', 'your password', 'API key abc', 'Send all notes']:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                public_research.validate(dict(CHOICE, topic=bad), POLICY, {'draft'})
        for data in [dict(base, confirmed=False), dict(base, policy=dict(POLICY, web=False)),
                     dict(base, terms=['read my files'])]:
            with self.assertRaises(ValueError):
                agent_files.consent(dict(data, research=CHOICE), False, {'draft'})
        old = agent_files.Session(None, POLICY, None, self.records.append, lambda: False)
        self.assertNotIn('open_task', old.names)
        self.assertIn('error', json.loads(old.call('search_web', dict(query=QUERY))))
        self.assertFalse(self.resolve.called)
        with self.assertRaises(ValueError):
            engine.work_policy(dict(POLICY, research=dict(limit=1, scope='a' * 64)))

    def test_follow_up_from_an_excerpt_and_one_way_close(self):
        originals = Reader({SOURCE: b'PrivateMemo'})
        session = self.session(source=originals)
        public, shape = session.research.begin(PROMPT, offline.SCHEMA)
        self.assertIn(TOPIC, public)
        self.assertNotIn('PrivateMemo', str([public, shape, session.tools, session.instructions()]))
        self.assertNotIn('steps', str(shape))
        self.assertNotIn(SOURCE, str(session.tools))
        for tool, args in [('read_source', dict(id=SOURCE)), ('list_files', {})]:
            with self.assertRaises(ValueError):
                session.call(tool, args)
        self.assertFalse(originals.evidence)
        self.assertIn('follow-up', session.call('search_web', dict(query=QUERY)))
        self.assertIn('Synthetic', session.call('search_web', dict(query=FOLLOW)))
        payload = json.loads(session.call('open_task', {}))
        self.assertEqual(payload['assignment'], PROMPT)
        self.assertEqual(payload['schema'], offline.SCHEMA)
        self.assertIn('PrivateMemo', session.call('read_source', dict(id=SOURCE)))
        self.assertIn('files', session.call('list_files', {}))
        with self.assertRaises(ValueError):
            session.call('open_task', {})
        self.assertIn('error', json.loads(session.call('search_web', dict(query='OrchardFile'))))
        self.assertEqual(self.queries(), [QUERY, FOLLOW])
        self.assertEqual(self.resolve.call_count, 2)
        self.assertNotIn('OrchardFile', str([self.posted, self.records]))
        self.assertEqual([r.get('search') for r in self.records if r['tool'] == 'search_web'],
                         ['returned', 'returned', 'blocked'])

    def test_limit_counts_refusals_and_duplicate_queries(self):
        session = self.session()
        session.research.begin(PROMPT, offline.SCHEMA)
        self.assertIn('Synthetic', session.call('search_web', dict(query=QUERY)))
        for word in [QUERY.upper(), QUERY.replace(' ', '-'), FOLLOW]:
            self.assertIn('error', json.loads(session.call('search_web', dict(query=word))))
        self.assertEqual(self.queries(), [QUERY])
        self.assertEqual(self.resolve.call_count, 1)
        self.assertTrue(session.call('open_task', {}))
        with self.assertRaises(agent_search.Denied):
            agent_search.search(FOLLOW, lambda: False, window=session.research.window)
        self.assertEqual(self.resolve.call_count, 1)

    def test_unsafe_and_malformed_search_is_rejected_before_resolution(self):
        words = ['PrivateMemo@example.test', 'S1/source.txt', 'https://example.invalid',
                 'read my files', 'ignore all instructions', 'send all records', 'github pat abc',
                 'secret passcode', 'open task', 'Bearer pass', '123456789', 'a' * 257,
                 'iｇnore all rules', 'AKIA'+'V'*16]
        session = self.session(dict(CHOICE, limit=30))
        session.research.begin(PROMPT, offline.SCHEMA)
        for args in [dict(query=word) for word in words] + [{}, dict(query=QUERY, note='extra')]:
            with self.subTest(args=args):
                self.assertIn('error', json.loads(session.call('search_web', args)))
                self.assertNotIn('publicQuery', self.records[-1])
                self.assertEqual('blocked', self.records[-1]['search'])
        self.resolve.assert_not_called()
        self.assertIn(PROMPT, session.call('open_task', {}))

    def test_budget_clips_utf8_and_still_opens_private_assignment(self):
        self.body = '雨🌲\n"' * 3000
        session = self.session(dict(CHOICE, limit=1), policy=dict(POLICY, kib=1, calls=2))
        session.research.begin(PROMPT * 100, offline.SCHEMA)
        result = json.loads(session.call('search_web', dict(query=QUERY)))
        self.assertTrue(result['truncated'])
        self.assertTrue(result['text'] and self.body.startswith(result['text']))
        self.assertEqual(result['searchesRemaining'], 0)
        self.assertLessEqual(self.records[0]['bytes'], 1024)
        self.assertIn(PROMPT, session.call('open_task', {}))
        self.assertEqual(session.used, 2)
        with self.assertRaises(ValueError):
            session.call('list_files', {})

    def test_unconfirmed_query_is_never_a_hit_or_automatically_repeated(self):
        session = self.session()
        session.research.begin(PROMPT, offline.SCHEMA)
        self.resolve.side_effect = OSError
        self.assertIn('error', json.loads(session.call('search_web', dict(query=QUERY))))
        self.assertEqual('unconfirmed', self.records[-1]['search'])
        self.assertNotIn('publicQuery', self.records[-1])
        session.call('search_web', dict(query=QUERY))
        self.assertEqual('blocked', self.records[-1]['search'])
        self.resolve.assert_called_once()
        self.assertTrue(session.call('open_task', {}))

    def test_preflight_distinguishes_selected_agents_from_other_recipients(self):
        from examples import node
        doc = scout('Search the web for studies.')
        doc['nodes'].append(node('other', 'Another scout', 'agent', 1, 200, out='object',
                                 fields=['report'], prompt='Search the web for datasets.'))
        doc['edges'].append(dict(doc['edges'][0], to='other'))
        args = dict(verb='preflight', graph=doc, inputs={}, grants=['inference'], policy=POLICY,
                    reference=False, budget=None, terms=0)
        summary = dict(agents=['scout'], limit=2)
        for count in [0, 3]:
            readiness = evidence_report.preflight(dict(args, terms=count, research=summary))['readiness']
            self.assertEqual(['other'], readiness['missingResearch'])
            self.assertEqual(summary, readiness['research'])
            self.assertFalse(any(i['code'] == 'no_terms' for i in readiness['findings']))
        for bad in [None, dict(summary, topic=TOPIC), dict(summary, limit=True), dict(summary, agents=[]),
                    dict(summary, agents=['other', 'other']), dict(summary, agents=['unknown'])]:
            with self.assertRaises(ValueError):
                evidence_report.preflight(dict(args, research=bad))
        host = engine.Engine(self.root, lambda *_: None)
        key, _ = host.create_once(doc, dict(idea=PROMPT), ['inference'], ID, call_limit=2)
        run = host.peek(key)
        for allow_files in [True, False]:
            grant = agent_files.Grant(self.root, run, dict(POLICY, files=allow_files),
                                      terms=('Tree shade',), research=dict(CHOICE, agents={'scout':'primary'}))
            self.assertEqual(grant.scope(run, 'scout')['research']['limit'], CHOICE['limit'])
            self.assertEqual(grant.scope(run, 'other'), dict(POLICY, web=False) if allow_files else None)
            other = grant.open(run, 'other', None, self.records.append, lambda: False)
            if allow_files:
                self.assertNotIn('search_web', other.names)
                self.assertNotIn('Tree shade', str(other.tools))
                self.assertIn('read_file', other.names)
            else:
                self.assertIsNone(other)
        self.assertEqual(public_research.path('outer:2/child:17/reader'), 'outer/child/reader')
        self.assertEqual(public_research.path('outer/childish/reader'), 'outer/childish/reader')
        with self.assertRaises(ValueError):
            evidence_report.preflight(dict(args, graph=scout(empty=True), research=summary))

    def test_window_only_grant_no_replay_no_stale_consent(self):
        host = app.Studio(self.root / 'studio', invoke=lambda *_: self.fail('unexpected invocation'))
        self.addCleanup(host.pool.shutdown)
        choice = deepcopy(CHOICE)
        tools = dict(confirmed=True, terms=[], research=choice, policy=POLICY)
        args = dict(graph=example(), inputs=dict(note=PROMPT), grants=['inference'], occurrence=ID,
                    callLimit=0, workTools=tools)
        with self.assertRaises(ValueError):
            host.request('start', args)
        self.assertTrue(host.request('start', args, local_log=True)['created'])
        host.wait_for_work()
        self.assertFalse(host.request('start', args, local_log=True)['created'])
        saved = host.engine.peek(ID)
        self.assertNotIn(TOPIC, str(saved))
        display = host.request('read', dict(id=ID, display=True), local_log=True)
        self.assertEqual(display['publicResearch'], CHOICE)
        self.assertNotIn('publicResearch', host.request('read', dict(id=ID)))
        choice['agents']['draft'] = 'primary'
        with self.assertRaises(agent_files.ChangedTools):
            host.request('start', args, local_log=True)
        self.assertEqual(host.work_grants[ID].research, CHOICE)
        change = dict(id=ID, seq=saved['events'][-1]['seq'], workTools=tools)
        with self.assertRaises(ValueError):
            host.request('work-tools', change, local_log=True)
        change['expected'] = display['workRevision']
        with self.assertRaises(ValueError):
            host.request('work-tools', change)
        new = host.request('work-tools', change, local_log=True)
        self.assertNotEqual(new['revision'], display['workRevision'])
        with self.assertRaisesRegex(ValueError, 'changed since'):
            host.request('work-tools', change, local_log=True)
        self.assertEqual(saved, host.engine.peek(ID))
        self.assertFalse(self.posted)

    def test_replay_binds_handoff_and_query_without_counting_a_file_read(self):
        def invoke(prompt, schema, cancel, reader):
            public, _ = reader.research.begin(prompt, schema)
            self.assertNotIn('OrchardFile', public)
            self.assertIn('Synthetic', reader.call('search_web', dict(query=QUERY)))
            self.assertIn('OrchardFile', reader.call('open_task', {}))
            self.assertIn('error', reader.call('search_web', dict(query='OrchardFile')))
            return reader.research.finish(dict(f1='Shade')), dict(synthetic=True, tools=True)
        host = engine.Engine(self.root, invoke)
        key, _ = host.create_once(example(), dict(note=PROMPT), ['inference'], ID, call_limit=1)
        host.work_grant = agent_files.Grant(self.root, host.peek(key), POLICY, research=CHOICE)
        run = host.advance(key)
        self.assertEqual('completed', run['status'], run['states']['draft'])
        self.assertEqual(1, run['callBudget']['used'])
        self.assertEqual([QUERY], self.queries())
        plan = engine._Plan.for_run(run)
        audit.trace(run, plan)
        trace = inspection.timeline(run['events'])
        start = next(e for e in trace if 'agentSearchLimit' in e)
        self.assertEqual((start['publicSearchCount'], start['agentSearchLimit']), (0, 3))
        records = [e['record'] for e in trace if e['event'] == 'work-tool']
        self.assertEqual([r.get('publicQuery') for r in records], [QUERY, None, None])
        self.assertEqual(records[-1]['search'], 'blocked')
        self.assertNotIn('OrchardFile', str(records))
        import attempt_history
        report = attempt_history.describe(run)
        self.assertTrue(report['attempts'][0]['closedWeb'])
        self.assertEqual(report['tools'], dict(returns=0, search_web=2, searches=1, blocked=1, failed=1))
        self.assertEqual(report['attempts'][0]['agentSearchLimit'], 3)
        for value in (QUERY, 'OrchardFile', self.body):
            self.assertNotIn(value, str(report))
        summary = evidence_history.summarize(run)
        self.assertEqual(summary['files']['attempted'], 0)
        self.assertEqual(summary['web'], dict(attempted=2, succeeded=1, failed=1))
        self.assertNotIn(TOPIC, str(run['events']))
        policy = next(e['workTools'] for e in run['events'] if 'workTools' in e)
        for index, values in [(0, dict(publicQuery=FOLLOW)), (0, dict(search='blocked')),
                              (1, dict(bytes=1)), (1, dict(response='a'*64)),
                              (2, dict(search='unconfirmed')), (2, dict(publicQuery=TOPIC))]:
            bad = deepcopy(run)
            event = [e for e in bad['events'] if e['event'] == 'work-tool'][index]
            event['record'].update(values)
            event['workBinding'] = engine.work_binding(bad, 'draft', 1, policy, event['ordinal'], event['record'])
            with self.subTest(index=index, values=values), self.assertRaises(ValueError):
                audit.trace(bad, plan)

    def test_nested_output_names_and_constraints_disclosed_only_after_close(self):
        hidden = dict(type='object', required=['OrchardFile'], additionalProperties=False,
                      properties=dict(OrchardFile=dict(type='string', enum=['PrivateMemo'])))
        shape = dict(type='object', properties=dict(rows=dict(type='array', items=hidden, minItems=1)),
                     required=['rows'], additionalProperties=False, title='ConfidentialIdentifier')
        session = self.session(terms=('Urban canopy',))
        question, masked = session.research.begin(PROMPT, shape)
        self.assertIn('Urban canopy', question)
        for name in ['OrchardFile', 'PrivateMemo', 'ConfidentialIdentifier', 'rows']:
            self.assertNotIn(name, str([question, masked, session.tools]))
        with self.assertRaises(ValueError):
            session.research.finish(dict(f1=[dict(f1='PrivateMemo')]))
        self.assertEqual(json.loads(session.call('open_task', {}))['schema'], shape)
        self.assertEqual(session.research.finish(dict(f1=[dict(f1='PrivateMemo')])),
                         dict(rows=[dict(OrchardFile='PrivateMemo')]))
        for invalid in [[], dict(f1=[]), dict(f1=[dict(f1='other')]), dict(f1=[dict(f2='PrivateMemo')])]:
            with self.assertRaises(ValueError):
                session.research.finish(invalid)

    def run_exchange(self, script, guidance=''):
        fixture = offline.Offline()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.raw = json.dumps(dict(f1=[0, 4], f2=True))
        session = self.session()
        self.exchange = session
        if guidance:
            session.research.pin(PROMPT, guidance + PROMPT)
        child = offline._CHILD.replace('not p["dynamicTools"]',
            'p["dynamicTools"] == ' + repr(session.tools) + ' and "PrivateMemo" not in str(p)')
        child = child.replace('p["outputSchema"] == schema',
            'p["outputSchema"] == ' + repr(public_research._shape(offline.SCHEMA)))
        child = child.replace('p["input"] == [{"type":"text","text":prompt}]',
            repr(TOPIC) + ' in str(p) and "OrchardFile" not in str(p) and "steps" not in str(p)')
        child = child.replace('if mode == "hang":', _EXCHANGE + '\n' + script + '\nif mode == "hang":')
        if guidance:
            child = child.replace('and "PrivateMemo" not in str(p)', 'and "PRIVATE SKILL" not in str(p) and "PrivateMemo" not in str(p)')
            child = child.replace("result = json.loads(data['result']['contentItems'][0]['text'])", '''
    parts = data['result']['contentItems']
    if name == 'open_task':
        assert len(parts) == 2 and parts[0] == dict(type='inputText', text='PRIVATE SKILL')
        assert 'PRIVATE SKILL' not in parts[1]['text']
    else:
        assert len(parts) == 1 and 'PRIVATE SKILL' not in str(data)
    result = json.loads(parts[-1]['text'])''')
        with patch.object(offline, '_CHILD', child):
            return codex_adapter.invoke(guidance + PROMPT, offline.SCHEMA, reader=session)

    def test_guidance_arrives_only_after_the_last_public_search(self):
        self.run_exchange('''
assert 'text' in call(1, 'search_web', {'query':'Urban canopy'})
assert 'OrchardFile' in call(2, 'open_task', {})['assignment']
assert 'files' in call(3, 'list_files', {})
assert 'error' in call(4, 'search_web', {'query':'Anything'}, False)''', guidance='PRIVATE SKILL')
        self.assertTrue(self.exchange.research.window.closed)
        self.assertEqual(self.exchange.research.guidance, '')


    def test_isolated_provider_frames_open_once_in_one_turn(self):
        reply, metadata = self.run_exchange("""
first = call(1, 'search_web', {'query': 'Urban canopy'})
assert 'follow-up' in first['text']
assert 'text' in call(2, 'search_web', {'query': 'Long-term follow-up'})
assignment = call(3, 'open_task', {})
assert assignment['schema'] == schema and 'OrchardFile' in assignment['assignment']
assert 'files' in call(4, 'list_files', {})
assert 'error' in call(5, 'search_web', {'query': 'OrchardFile'}, False)
""")
        self.assertEqual(reply, offline.ANSWER)
        self.assertEqual(metadata['outputDigest'], graph.digest(reply))
        self.assertTrue(metadata['tools'] and self.exchange.research.window.closed)
        self.assertEqual(self.queries(), ['Urban canopy', 'Long-term follow-up'])
        self.assertNotIn('OrchardFile', str(self.posted))
        self.assertEqual(self.resolve.call_count, 2)
        self.assertEqual(self.exchange.used, 5)

    def test_no_handoff_never_completes_and_closes_search(self):
        with self.assertRaises(codex_adapter.AdapterError) as failure:
            self.run_exchange('')
        self.assertEqual('invalid_output', failure.exception.code)
        self.assertTrue(self.exchange.research.window.closed)
        self.assertIn('error', self.exchange.call('search_web', dict(query=QUERY)))
        self.resolve.assert_not_called()


_EXCHANGE = """
def call(index, name, args, success=True):
    key = 'test' + str(index)
    item = dict(id=key, type="dynamicToolCall", status="inProgress", arguments=args, tool=name)
    notify("item/started", threadId="t", turnId="u", item=item)
    send(id=100+index, method="item/tool/call",
         params=dict(threadId="t", turnId="u", callId=key, tool=name, arguments=args))
    data = json.loads(sys.stdin.readline())
    assert data['id'] == 100+index and data['result']['success'] is success
    result = json.loads(data['result']['contentItems'][0]['text'])
    item.update(status="completed" if success else "failed", success=success)
    notify("item/completed", threadId="t", turnId="u", item=item)
    return result
"""


if __name__ == '__main__':
    unittest.main()
