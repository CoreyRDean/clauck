import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

import agent_mcp as m
import https_broker as h
import stdio_broker as wire

URL='https://tools.example.test/mcp'
SID='synthetic-session-only'

class Fake:
    def __init__(self, failure=None):
        self.calls=[]
        self.closed=False
        self.failure=failure
    def alive(self):
        return not self.closed
    def close(self):
        self.closed=True
    def post(self, headers, body, limit, deadline):
        req=json.loads(body)
        method=req['method']
        self.calls.append((method,dict(headers)))
        hdr=[('Content-Type','application/json')]
        if method=='initialize':
            if isinstance(self.failure,int):
                return self.failure,[('Location','https://other.example.test')],b''
            hdr.append(('Mcp-Session-Id',SID))
            result=dict(protocolVersion=wire.PROTOCOL,capabilities=dict(tools={}))
        elif method=='notifications/initialized':
            return 202,[],b''
        elif method=='tools/list':
            desc='lookup'
            if self.failure=='schema' and len(self.calls)>3: desc='changed'
            if self.failure=='leak': desc=SID
            if self.failure=='rotate': hdr.append(('Mcp-Session-Id','changed'))
            if self.failure=='sse': hdr=[('Content-Type','text/event-stream')]
            result=dict(tools=[dict(name=k,description=desc,inputSchema=dict(type='object'))
                               for k in ['read','blocked']])
        elif method=='tools/call':
            if self.failure=='lost': raise OSError('synthetic')
            if self.failure=='redirect': return 307,[('Location','https://other.example.test')],b''
            result=dict(content=[dict(type='text',text='answer')])
        else:
            raise AssertionError(method)
        return 200,hdr,wire.encode(dict(jsonrpc='2.0',id=req['id'],result=result))


class Proof(unittest.TestCase):
    def setUp(self):
        self.entry=dict(url=URL,disabled_tools=['blocked'])
        self.events=[]
        self.fake=Fake()
        self.resolve=Mock(return_value=['8.8.8.8'])
        self.dial=Mock(return_value=self.fake)
        self.args=dict(source=lambda name:self.entry,authorize=lambda name,url:name=='fixture' and url==URL,
                       resolve=self.resolve,dial=self.dial)
        for name in ('socket.socket','socket.getaddrinfo','socket.create_connection'):
            guard=patch(name,side_effect=AssertionError('No live network'))
            self.addCleanup(guard.stop)
            guard.start()

    def session(self):
        s=h.Session('fixture','scope',lambda:False,self.events.append,**self.args)
        self.addCleanup(s.close)
        return s

    def launch(self):
        s=self.session()
        preview=s.preview()
        s.launch(preview['approval'],confirmed=True)
        return s

    def test_reject_sensitive_and_unverified(self):
        for entry in [dict(url=URL+'?key=hidden'),dict(url='https://user:hidden@example.test/mcp'),
                      dict(url=URL,env_http_headers={}),dict(url=URL,enabled=False),dict(url=URL+'/private'),
                      dict(url='https://other.example.test/mcp'),dict(url='http://127.0.0.1/mcp')]:
            self.entry=entry
            with self.assertRaises(wire.Refused) as error: self.session().preview()
            self.assertNotIn('hidden',str(error.exception))
        self.resolve.assert_not_called()
        self.dial.assert_not_called()

    def test_review_precedes_dns_and_prevents_drift(self):
        s=self.session()
        ticket=s.preview()['approval']
        with self.assertRaises(wire.Refused): s.launch(ticket,confirmed=False)
        self.entry['enabled_tools']=['read']
        with self.assertRaises(wire.Refused): s.launch(ticket,confirmed=True)
        self.resolve.assert_not_called()

    def test_rebinding_and_ambiguous_addresses(self):
        for bad in ('127.0.0.1','169.254.169.254','10.1.2.3','::1','224.0.0.1','100.64.0.1','1.2.3'):
            self.resolve.return_value=['8.8.8.8',bad]
            with self.assertRaises(wire.Refused): self.launch()
        self.dial.assert_not_called()

    def test_challenge_redirect_and_invalid_response(self):
        for mode in (301,307,401,403,404,'sse','rotate','leak'):
            self.fake=Fake(mode)
            self.dial.return_value=self.fake
            with self.assertRaises(wire.Refused) as err: self.launch()
            if mode in (401,403): self.assertIn('authentication',str(err.exception))
            self.assertTrue(self.fake.closed)
            self.assertEqual(sum(k=='initialize' for k,_ in self.fake.calls),1)

    def test_no_call_replay(self):
        for mode in ('redirect','lost','schema'):
            self.fake=Fake(mode)
            self.dial.return_value=self.fake
            s=self.launch()
            token=s.review_call(['read'],'read',{})['approval']
            with self.assertRaises(wire.Refused if mode=='schema' else wire.Unknown):
                s.invoke(token,confirmed=True)
            with self.assertRaises(wire.Refused): s.invoke(token,confirmed=True)
            self.assertEqual(sum(k=='tools/call' for k,_ in self.fake.calls),0 if mode=='schema' else 1)

    def test_agent_router_call_and_result(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        (root/'config.toml').write_text('[mcp_servers.fixture]\nurl="'+URL+'"\ndisabled_tools=["blocked"]\n')
        studio=SimpleNamespace(home=root,mcp_root=root,stopping=False,mcp_eligible=lambda name:True,
                               mcp_preflight=Mock())
        for key, test in [('resolve',self.resolve),('dial',self.dial)]:
            mock=patch.object(h,key,test)
            mock.start()
            self.addCleanup(mock.stop)
        def api(op,**data): return m.request(studio,'mcp-'+op,data)
        self.addCleanup(m.shutdown,studio)
        view=api('preview',node='agent',server='fixture')
        self.assertEqual((view['transport'],view['endpoint']),('https',URL))
        self.assertNotIn('command',view)
        studio.mcp_preflight.assert_not_called()
        self.resolve.assert_not_called()
        launch=api('launch',ticket=view['ticket'],confirmed=True)
        studio.mcp_preflight.assert_called_once_with('fixture')
        self.assertEqual([t['name'] for t in launch['tools']],['read'])
        api('select',ticket=view['ticket'],tools=['read'])
        server=m._state(studio).staged['agent','fixture']
        grant=m.Grant(studio,('run','graph','binding'),{('agent','fixture'):server})
        self.addCleanup(grant.close)
        router=m.Router(grant,'agent',1,lambda:False,[server])
        router.deadline=time.monotonic()+2
        with ThreadPoolExecutor(1) as pool:
            job=pool.submit(router.call,router.tools[0]['name'],{},'call')
            for stage in ('call','result'):
                for _ in range(100):
                    items=api('pending')['items']
                    if items: break
                    time.sleep(.01)
                self.assertTrue(items, str(job.exception()) if job.done() else 'no pending item')
                self.assertEqual(items[0]['stage'],stage)
                self.assertNotIn(SID,str(items))
                self.assertFalse(job.done())
                if stage=='call': self.assertNotIn('tools/call',dict(self.fake.calls))
                api('answer',ticket=items[0]['ticket'],allow=True)
            self.assertIn('answer',job.result())
        self.assertEqual(self.resolve.call_count,1)
        self.assertEqual(self.dial.call_count,1)
        self.assertEqual(self.dial.call_args.args[:2],('tools.example.test','8.8.8.8'))
        self.assertEqual([k for k,_ in self.fake.calls],
                         ['initialize','notifications/initialized','tools/list','tools/list','tools/call'])
        for method,headers in self.fake.calls:
            self.assertNotIn('Authorization',headers)
            self.assertNotIn('Cookie',headers)
            if method!='initialize': self.assertEqual(headers['Mcp-Session-Id'],SID)
        for f in (studio.home/'mcp-receipts').iterdir():
            self.assertNotIn(SID,f.read_text())

    def test_explicit_remote_does_not_import_local_settings_or_credentials(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            studio=SimpleNamespace(home=root,mcp_root=root,stopping=False,mcp_eligible=lambda name:True)
            self.addCleanup(m.shutdown,studio)
            for block in ('http_headers={ key="no" }', 'bearer_token_env_var="FAKE"',
                          '[mcp_servers.fixture.env]\nSECRET="fake"','command="hello"'):
                (root/'config.toml').write_text('[mcp_servers.fixture]\nurl="'+URL+'"\n'+block+'\n')
                with self.assertRaises(ValueError):
                    m.request(studio,'mcp-preview',dict(node='agent',server='fixture'))
        self.resolve.assert_not_called()
        self.dial.assert_not_called()

    def test_absolute_read_deadline_interrupts_transport(self):
        import threading
        s=self.launch()
        done=threading.Event()
        self.fake.interrupt=done.set
        self.fake.post=lambda *args: (done.wait(2) and (200,[],b'{}'))
        s.deadline=time.monotonic()+.08
        with self.assertRaises(wire.Refused):
            s._list(self.entry)
        self.assertTrue(done.is_set())

    def test_dial_contract_no_implicit_connection(self):
        from unittest.mock import MagicMock
        def trial(changed):
            raw=Mock()
            tls=Mock()
            tls.getpeername.return_value=('127.0.0.1' if changed else '8.8.8.8',443)
            context=Mock()
            context.wrap_socket.return_value=tls
            http=MagicMock()
            with patch.object(h.socket,'socket',return_value=raw), \
                 patch.object(h.ssl,'SSLContext',return_value=context) as make, \
                 patch.object(h.http.client,'HTTPConnection',return_value=http):
                if changed:
                    with self.assertRaises(wire.Refused):
                        h.PinnedTLS('tools.example.test','8.8.8.8','fixture',time.monotonic()+1)
                    http.request.assert_not_called()
                else:
                    channel=h.PinnedTLS('tools.example.test','8.8.8.8','fixture',time.monotonic()+1)
                    self.assertEqual(http.auto_open,0)
                    http.getresponse.return_value.__enter__.return_value.status=401
                    self.assertEqual(channel.post({},b'{}',512,time.monotonic()+1)[0],401)
                    http.request.assert_called_once_with('POST','/mcp',body=b'{}',headers={})
                    channel.close()
                raw.connect.assert_called_once_with(('8.8.8.8',443))
                make.assert_called_once_with(h.ssl.PROTOCOL_TLS_CLIENT)
                context.wrap_socket.assert_called_once_with(raw,server_hostname='tools.example.test')
                context.load_verify_locations.assert_called_once_with(cadata='fixture')
        trial(False)
        trial(True)
