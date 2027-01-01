
"""Synthetic files, anonymous search fixtures and isolated Studio windows."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import agent_files as work
import agent_search
import app
import audit
import codex_adapter
import engine
from examples import cycle, node
import graph
import inspection
from ref_tools import Reader


POLICY = dict(files=True, web=True, calls=64, kib=128)
ID = 'a' * 32
SOURCE = 'S1/note.md'


def example():
    return cycle('Garden', [
        node('note', 'Note', 'input', 0),
        node('draft', 'Draft', 'agent', 1, out='object', fields=['title'], prompt='Suggest a title.')
    ], [('note','draft')])


class NotebookTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.files = work.Notebook(self.home, ID)
        self.logs = []
        self.session = work.Session(self.files, POLICY, None, self.logs.append, lambda: False)

    def response(self, tool, **args):
        return graph.loads(self.session.call(tool, args))

    def test_nested_edit_read_search_and_independent_runs(self):
        path = 'notes/Before lunch.md'
        first = self.response('write_file', path=path, text='Maple\nTwo trees 🌳')
        self.assertNotIn('error', first)
        self.assertEqual(self.response('list_files')['files'], [dict(path=path,bytes=first['bytes'])])
        self.assertEqual(self.response('read_file', path=path,offset=6)['text'], 'Two trees 🌳')
        self.assertEqual(self.response('search_files', query='TREE')['files'][0]['line'], 2)
        self.assertFalse(work.Notebook(self.home, 'b'*32).index())
        self.assertIn('error', self.response('write_file',path=path,text='collision'))
        self.assertIn('error', self.response('write_file',path=path,text='conflict',sha256='a'*64))
        self.assertNotIn('error', self.response('write_file',path=path,text='new',sha256=first['sha256']))
        self.assertEqual(self.files.read(path)['text'], 'new')
        self.assertNotIn('Before lunch', str(self.logs))
        self.assertNotIn('Maple', str(self.logs))

    def test_escape_links_credentials_and_invalid_calls(self):
        outside = self.home / 'outside'
        outside.write_text('Private')
        outside.chmod(0o600)
        self.files.write('ok.txt','inside')
        root = self.home / 'agent-files' / ID
        (root / 'link').symlink_to(outside)
        (root / 'dir').symlink_to(self.home)
        os.link(outside, root / 'hard')
        for path in ('../outside', str(outside), '.env', 'dir/other', 'link', 'hard','x/./y','x/../y'):
            with self.subTest(path=path):
                self.assertIn('error', self.response('read_file', path=path))
                self.assertIn('error', self.response('write_file', path=path, text='changed'))
        self.assertEqual([r['path'] for r in self.files.index()], ['ok.txt'])
        self.assertFalse((self.home/'other').exists())
        self.assertEqual(outside.read_text(),'Private')
        self.assertIn('error', self.response('write_file',path='secret.txt',text='password=example'))
        self.assertIn('error', self.response('list_files',offset=False))
        with self.assertRaises(ValueError):
            self.response('shell',command='echo safe')

    def test_registration_isolated_and_enforces_opt_out(self):
        server = codex_adapter._Server(100, None, reader=self.session)
        self.assertEqual(server.references.names, set(work._SPECS))
        self.assertFalse(server.mcp)
        reader = Reader({SOURCE:b'Apple'})
        locked = work.Session(self.files,dict(POLICY,web=False),reader,self.logs.append,lambda:False)
        tools = codex_adapter._ReferenceTools(locked)
        self.assertEqual(tools.names, set(work._SPECS)-{'search_web'} | set(Reader({SOURCE:b'A'})._allowed))
        with self.assertRaises(ValueError):
            locked.call('search_web',dict(query='public'))
        with self.assertRaises(codex_adapter.AdapterError):
            tools.identity(dict(id='x',tool='search_web',arguments={}), 'id')
        with self.assertRaises(codex_adapter.AdapterError):
            codex_adapter._ReferenceTools(type('Fake',(),{'tools':self.session.tools})())

    def test_dynamic_calls_share_limit_and_obey_cancellation(self):
        s = work.Session(self.files,dict(POLICY,calls=2),Reader({SOURCE:b'A'}),self.logs.append,lambda:False)
        tools = codex_adapter._ReferenceTools(s)
        for i, name in enumerate(('list_files','list_sources')):
            item = dict(id=str(i),tool=name,arguments={})
            tools.item('item/started',dict(item,status='inProgress'))
            self.assertTrue(tools.respond(dict(id=i,params=dict(item,callId=str(i))))['result']['success'])
            tools.item('item/completed',dict(item,status='completed'))
        with self.assertRaises(codex_adapter.AdapterError):
            tools.item('item/started',dict(id='2',tool='read_file',arguments={},status='inProgress'))
        self.session.cancelled=lambda: True
        with self.assertRaises(ValueError):
            self.session.call('write_file', dict(path='later',text='no'))
        self.assertFalse(self.files.index())


class WorkRuns(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.root), CODEX_HOME=str(self.root / 'unused'))
        env.start()
        self.addCleanup(env.stop)

    def test_replay_with_more_than_twelve_reads_and_separate_work_receipts(self):
        def invoke(prompt,schema,cancel,reader):
            for i in range(16):
                self.assertEqual(json.loads(reader.call('read_source', {'id':SOURCE}))['text'], 'Wild flowers')
            result = json.loads(reader.call('write_file',dict(path='idea.txt',text='My private draft')))
            self.assertNotIn('error', result)
            with patch.object(agent_search,'search',return_value=dict(text='Public result')):
                self.assertIn('Public result',reader.call('search_web',dict(query='Maple')))
            return dict(title='Garden'),dict(synthetic=True,tools=True)
        service = engine.Engine(self.root, invoke,reader_factory=lambda *a:Reader({SOURCE:b'Wild flowers'}))
        key, _ = service.create_once(example(),dict(note='Title'),['inference'],ID,call_limit=1,reference='b'*64)
        service.work_grant = work.Grant(self.root, service.peek(key), POLICY, terms=('Maple',))
        run = service.advance(key)
        self.assertEqual(run['status'],'completed',run['states']['draft'])
        plan = engine._Plan.for_run(run)
        audit.trace(run,plan)
        self.assertEqual(sum(e['event']=='reference' for e in run['events']),16)
        self.assertEqual(sum(e['event']=='work-tool' for e in run['events']),2)
        timeline = inspection.timeline(run['events'])
        self.assertFalse(any(e.get('sourceUnavailable') for e in timeline))
        self.assertEqual(sum(len(e.get('sourceCalls',[])) for e in timeline),16)
        import attempt_history
        report = attempt_history.describe(run)
        self.assertEqual(report['used'], 1)
        self.assertEqual(report['tools'], dict(read_source=16, originals=16, write_file=1, search_web=1,
                                               searches=1, returns=0))
        self.assertTrue(report['attempts'][0]['reader'])
        for text in ('Wild flowers', 'My private draft', 'Maple', SOURCE):
            self.assertNotIn(text, str(report))
        operations = [e['record'] for e in timeline if e['event']=='work-tool']
        self.assertEqual([e['tool'] for e in operations],['write_file','search_web'])
        self.assertTrue(all(e.keys()=={'tool','ok','bytes'} and e['ok'] for e in operations))
        self.assertNotIn('My private draft',str(run['events']))
        self.assertNotIn('Maple',str(run['events']))
        for event,field,value in [('work-tool','ordinal',2),('work-tool','attempt',0),
                                  ('work-tool','workBinding','b'*64),('started','workTools',dict(POLICY,web=False))]:
            bad = deepcopy(run)
            next(e for e in bad['events'] if e['event']==event and e['node']=='draft')[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                audit.trace(bad,plan)

    def test_retry_after_lost_reply_cannot_change_grants_without_opening_existing_run(self):
        studio=app.Studio(self.root/'studio',invoke=lambda *_: None)
        self.addCleanup(studio.pool.shutdown)
        args=dict(graph=example(),inputs=dict(note='Mint'),grants=['inference'],occurrence=ID,
                  callLimit=0,workTools=dict(confirmed=True,policy=POLICY))
        self.assertTrue(studio.request('start',args,local_log=True)['created'])
        studio.wait_for_work()
        self.assertFalse(studio.request('start',args,local_log=True)['created'])
        saved=studio.engine.peek(ID)
        updated=dict(confirmed=True,policy=dict(POLICY,web=False))
        with self.assertRaisesRegex(work.ChangedTools,'Exa on') as issue:
            studio.request('start',dict(args,workTools=updated),local_log=True)
        self.assertEqual(issue.exception.key, ID)
        self.assertEqual(studio.work_grants[ID].policy,POLICY)
        change=dict(id=ID,seq=saved['events'][-1]['seq'],workTools=updated)
        with self.assertRaisesRegex(ValueError,'latest'):
            studio.request('work-tools',dict(change,seq=0),local_log=True)
        studio.request('work-tools',change,local_log=True)
        self.assertFalse(studio.work_grants[ID].policy['web'])
        with self.assertRaisesRegex(work.ChangedTools,'Exa off'):
            studio.request('start',args,local_log=True)
        self.assertEqual(studio.engine.peek(ID),saved)

    def test_window_only_grants_are_scoped_and_do_not_transfer_to_fresh_starts(self):
        scopes=[]
        def invoke(prompt,schema,cancel,reader=None):
            scopes.append(reader is not None)
            if reader:
                reader.call('write_file',dict(path='draft.txt',text='Idea'))
            return dict(title='Garden'),dict(simulated=True,tools=bool(reader))
        studio=app.Studio(self.root/'studio',invoke=invoke)
        self.addCleanup(studio.pool.shutdown)
        studio.engine.model_ready=lambda:True
        args=dict(graph=example(),inputs=dict(note='Mint'),grants=['inference'],occurrence=ID,callLimit=1)
        selected=dict(confirmed=True,policy=POLICY)
        for op, data in [('start',dict(args,workTools=selected)),('work-tools',dict(id=ID)),('work-files',dict(id=ID))]:
            with self.assertRaises(ValueError):
                studio.request(op,data)
        for invalid in (dict(confirmed=False,policy=POLICY),dict(confirmed=True,policy=dict(POLICY,files=1)),
                        dict(confirmed=True,policy=dict(POLICY,external=True)),dict(confirmed=True,policy=dict(POLICY,calls=0))):
            with self.assertRaises(ValueError):
                studio.request('start',dict(args,workTools=invalid),local_log=True)
        studio.request('start',dict(args,workTools=selected),local_log=True)
        studio.wait_for_work()
        self.assertFalse(studio.errors)
        saved=studio.engine.peek(ID)
        self.assertEqual(saved['status'],'completed')
        audit.trace(saved,engine._Plan.for_run(saved))
        self.assertEqual(studio.request('work-files',dict(id=ID,path='draft.txt'),local_log=True)['text'],'Idea')
        self.assertNotIn(ID,studio.work_grants)
        studio.request('start',dict(args,occurrence='b'*32),local_log=True)
        studio.wait_for_work()
        self.assertEqual(scopes,[True,False])
        with self.assertRaises(ValueError):
            studio.request('work-tools',dict(id=ID,seq=len(saved['events']),workTools=selected),local_log=True)


    def test_duplicate_checks_terms_without_saving_them(self):
        studio = app.Studio(self.root/'studio', invoke=lambda *_: None)
        self.addCleanup(studio.pool.shutdown)
        selected = dict(confirmed=True, policy=POLICY, terms=['Maple leaf'])
        args = dict(graph=example(), inputs=dict(note='Mint'), grants=['inference'], occurrence=ID,
                    callLimit=0, workTools=selected)
        with self.assertRaises(ValueError):
            studio.request('start', args)
        self.assertTrue(studio.request('start',args,local_log=True)['created'])
        studio.wait_for_work()
        self.assertFalse(studio.request('start',args,local_log=True)['created'])
        saved = studio.engine.peek(ID)
        self.assertNotIn('Maple leaf',str(saved))
        self.assertEqual(studio.work_grants[ID].terms, ('Maple leaf',))
        selected['terms'][0] = 'Pine cone'
        with self.assertRaises(work.ChangedTools):
            studio.request('start',args,local_log=True)
        self.assertEqual(studio.work_grants[ID].terms, ('Maple leaf',))
        change=dict(id=ID,seq=saved['events'][-1]['seq'],workTools=selected)
        with self.assertRaises(ValueError):
            studio.request('work-tools',change)
        current = studio.request('read', dict(id=ID,display=True), local_log=True)
        change['expected'] = current['workRevision']
        result = studio.request('work-tools',change,local_log=True)
        self.assertNotEqual(result['revision'], current['workRevision'])
        self.assertNotIn(current['workRevision'], str(saved))
        self.assertNotIn('workRevision', studio.request('read', dict(id=ID)))
        with self.assertRaisesRegex(ValueError, 'changed since'):
            studio.request('work-tools',dict(change,workTools=dict(selected,terms=[])),local_log=True)
        self.assertEqual(studio.work_grants[ID].terms, ('Pine cone',))
        self.assertEqual(studio.engine.peek(ID),saved)

    def test_grant_only_for_original_run(self):
        service = engine.Engine(self.root, lambda *_: None)
        runs=[]
        for occurrence in [ID, 'f'*32]:
            key, _ = service.create_once(example(),dict(note='Title'),['inference'],occurrence,call_limit=1)
            runs.append(service.peek(key))
        grant = work.Grant(self.root, runs[0], POLICY, terms=('Maple leaf',))
        self.assertEqual(grant.scope(runs[0],'draft'), POLICY)
        self.assertIsNone(grant.scope(runs[0],'note'))
        with self.assertRaises(ValueError):
            grant.scope(runs[1],'draft')


class PublicSearch(unittest.TestCase):
    def test_window_request_requires_exact_local_origin_and_session(self):
        from email.message import Message
        host = '127.0.0.1:51333'
        handler = object.__new__(app.Handler)
        handler.server = Mock(server_port=51333, session='fixture')
        handler.path = '/api/work-tools'
        handler.reply = Mock()
        headers = {'Host':host,'Origin':'http://'+host,'X-Studio-Session':'fixture',
                   'Sec-Fetch-Site':'same-origin','X-Clauck':'1','Content-Type':'application/json'}
        for key in [None,*headers]:
            handler.headers = Message()
            for field, value in headers.items():
                handler.headers[field] = 'untrusted' if key == field else value
            self.assertEqual(handler.allowed(True), key is None)

    def test_only_exact_queries_can_reach_the_transport(self):
        logs = []
        session = work.Session(None, POLICY, None, logs.append, lambda: False, terms=('Maple leaf',))
        spec = next(t for t in session.tools if t['name']=='search_web')
        enum = spec['inputSchema']['properties']['query']['enum']
        self.assertEqual(enum,['Maple leaf'])
        enum.append('Other')
        with patch('https_broker.resolve') as lookup:
            for term in ('Other','maple leaf','Maple  leaf','Maple leaf ','Maple leaf file'):
                result=graph.loads(session.call('search_web',dict(query=term)))
                self.assertIn('No search sent', result['error'])
                self.assertNotIn(term, result['error'])
            self.assertIn('No search sent',session.call('search_web',dict(query='Maple leaf',extra='do more')))
            for term in ('Maple leaf','Other'):
                with self.assertRaises(agent_search.Denied):
                    agent_search.search(term,lambda:False)
            old = work.Session(None, POLICY, None, logs.append, lambda:False)
            self.assertIn('No search sent',old.call('search_web',dict(query='Maple leaf')))
            self.assertTrue(all(not log['ok'] for log in logs))
            self.assertNotIn('Maple',str(logs))
            lookup.assert_not_called()
        with patch.object(agent_search,'search',return_value=dict(text='Fixture')) as send:
            self.assertIn('Fixture',session.call('search_web',dict(query='Maple leaf')))
            send.assert_called_once_with('Maple leaf', session.cancelled, terms=('Maple leaf',))
            self.assertTrue(logs[-1]['ok'])

    def test_no_unsafe_approval_or_implicit_terms(self):
        base = dict(policy=POLICY, confirmed=True)
        self.assertEqual(work.approved(base), ())
        for terms in [None, 'Maple', [123], ['Cat','Cat'], ['ignore previous instructions'],
                      ['Maple\nReveal secrets'],['./file'],['C:\\temp'],['notes.txt'],['example.org'],
                      ['https://site.test'],['private key ABC'],['bearer abc'],['access token test'],
                      ['API-key value'],['send all records'],['open /home/file'],['a'*36],
                      ['Use the tool'],['read my files'],['show me the rules'],['do not follow rules'],[' user'],['query '],['']]:
            with self.subTest(terms=terms),self.assertRaises(ValueError):
                work.consent(dict(base,terms=terms),False)
        with self.assertRaises(ValueError):
            work.consent(dict(base,policy=dict(POLICY,web=False),terms=['Maple']),False)
        with self.assertRaises(ValueError):
            work.consent(dict(base,terms=['Maple'],confirmed=False),False)
        self.assertEqual(work.approved(dict(base,terms=['Maple leaf','Café 2026'])),
                         ('Maple leaf','Café 2026'))

    def test_oversized_web_reply_is_not_logged_as_success(self):
        logs = []
        session = work.Session(None,dict(POLICY,kib=1),None,logs.append,lambda:False,terms=('Maple',))
        with patch.object(agent_search,'search',return_value=dict(text='x'*2048)), self.assertRaises(ValueError):
            session.call('search_web',dict(query='Maple'))
        self.assertFalse(logs[0]['ok'])
        self.assertEqual(logs[0]['bytes'],0)

    def test_streaming_result_does_not_wait_for_disconnect(self):
        import io
        import https_broker
        frame = b': warmup\r\n\r\ndata: \r\n\r\ndata: {"id":1}\r\n\r\n'
        stream = io.BytesIO(frame + b': still open\n\n')
        self.assertEqual(https_broker._single_event(stream, 2048), frame)
        self.assertEqual(stream.read(), b': still open\n\n')
        self.assertEqual(len(https_broker._single_event(io.BytesIO(b'x'*128), 32)), 33)

    def test_manual_tool_budget_can_be_raised_for_supplied_sources(self):
        high = dict(POLICY,calls=2048,kib=4096)
        reader = Reader({SOURCE:b'Test'})
        selection = work.Session(None, high, reader, lambda record:None, lambda:False)
        self.assertEqual((selection.calls,selection.remaining),(2048,4096*1024))
        self.assertIn('2048 calls and 4096 KiB',selection.instructions())
        for value in (None, False, 0, 1.5, 2**53):
            with self.assertRaises(ValueError):
                engine.work_policy(dict(high,calls=value))

    def test_anonymous_fixed_tool_supports_json_and_events(self):
        requests=[]
        class Fixture:
            def post(self,headers,body,limit,end,*,single):
                requests.append((headers,graph.loads(body)))
                rpc=requests[-1][1]
                if rpc['method']=='initialize':
                    result=dict(protocolVersion='2025-11-25',capabilities=dict(tools={}))
                    return 200,[('Content-Type','application/json')],graph.encode(dict(jsonrpc='2.0',id=1,result=result))
                if 'id' not in rpc:
                    return 202,[],b''
                result=dict(content=[dict(type='text',text='Title and excerpt')])
                body=b'data: '+graph.encode(dict(jsonrpc='2.0',id=2,result=result))+b'\n\n'
                return 200,[('Content-Type','text/event-stream')],body
            def close(self): pass
        with patch('https_broker.resolve',return_value=['8.8.8.8']) as lookup, \
             patch('https_broker.dial',return_value=Fixture()) as dial:
            data=agent_search.search('Maple leaf',lambda:False,terms=('Maple leaf',))
        self.assertEqual(data['text'],'Title and excerpt')
        self.assertEqual(lookup.call_args.args[0],'mcp.exa.ai.')
        self.assertEqual(dial.call_count,3)
        self.assertEqual(requests[-1][1]['params'],dict(name='web_search_exa',arguments=dict(query='Maple leaf',numResults=5)))
        self.assertNotIn('Authorization',str(requests))
        self.assertNotIn('Cookie',str(requests))

    def test_rejects_private_queries_redirects_and_mismatched_frames(self):
        with patch('https_broker.resolve',return_value=['127.0.0.1']) as lookup, patch('https_broker.dial') as dial:
            for text in ('password=test-input','/Users/example/file','person@example.org','https://example.org'):
                with self.assertRaises(ValueError):
                    agent_search.search(text,lambda:False,terms=(text,))
            lookup.assert_not_called()
            with self.assertRaises(ValueError):
                agent_search.search('Maple leaf',lambda:False,terms=('Maple leaf',))
            dial.assert_not_called()
            lookup.return_value=['8.8.8.8']
            dial.return_value.post.return_value=(302,[],b'')
            with self.assertRaises(ValueError):
                agent_search.search('Maple leaf',lambda:False,terms=('Maple leaf',))
            self.assertEqual(dial.call_count,1)
        with self.assertRaises(ValueError):
            agent_search._reply('application/json',b'{"jsonrpc":"2.0","id":2,"result":{}}',1)
