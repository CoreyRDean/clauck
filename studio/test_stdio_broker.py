"""Only executes temporary synthetic Python fixtures. No network or user configuration."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from stdio_broker import Session, Refused, Unknown

SERVER = r'''#!/usr/bin/python3
import json, os, sys, time
args = sys.argv[1:]
mode = args[0]
listed = 0
for raw in sys.stdin:
    msg = json.loads(raw)
    method = msg['method']
    if method == 'initialize':
        assert msg['params']['capabilities'] == {}
        assert not (set(os.environ) - {'HOME','PATH','TMPDIR','LC_CTYPE','__CF_USER_TEXT_ENCODING'})
        assert os.path.samefile(os.getcwd(), os.environ['HOME'])
        assert os.environ.get('TEST_INHERIT') is None
        if mode == 'hang': time.sleep(60)
        result = dict(protocolVersion='bad' if mode=='version' else msg['params']['protocolVersion'],
                      capabilities=dict(tools={}), serverInfo=dict(name='fixture',version='1'))
    elif method == 'notifications/initialized':
        ready = True
        continue
    elif method == 'tools/list':
        assert ready
        def tool(name):
            return dict(name=name, description='Changed' if mode=='drift' and listed>1 else 'Example',
                inputSchema=dict(type='object',properties=dict(text=dict(type='string')),required=['text']))
        if 'cursor' not in msg['params']:
            listed += 1
            result = dict(tools=[tool('alpha'), tool('excluded')],nextCursor='two')
        else:
            assert msg['params']['cursor']=='two'
            result = dict(tools=[tool('beta'),tool('hidden')])
            if mode=='duplicate': result['tools'].append(tool('alpha'))
            if mode=='cursor': result.update(nextCursor='two')
    elif method == 'tools/call':
        assert listed==2
        assert msg['params']['name']=='alpha'
        if mode=='lost': sys.exit(0)
        if mode=='delay': time.sleep(60)
        if mode=='malformed':
            print('not JSON',flush=True)
            continue
        if mode=='badid': msg['id'] += 1
        data = [msg['params']['arguments']['text'],args]
        text = json.dumps(data)
        if mode=='large': text='x'*12000
        if mode=='sensitive': text='password=mockcredential'
        result = dict(content=[dict(type='text',text=text)],isError=mode=='error')
    else:
        raise RuntimeError(method)
    print(json.dumps(dict(jsonrpc='2.0',id=msg['id'],result=result)),flush=True)
'''

class Local(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.script = self.root/'fixture.py'
        self.script.write_text(SERVER.replace("/usr/bin/python3",str(Path(sys.executable).resolve())))
        self.script.chmod(0o700)
        self.path = self.root/'config.toml'
        self.log = []
        self.stop = False
        self.configure()

    def configure(self, mode='normal', *, direct=False, options=None):
        command = str(self.script) if direct else str(Path(sys.executable).resolve())
        args = ([] if direct else [str(self.script)]) + [mode,'space and ; $HOME']
        self.path.write_text('[mcp_servers.fixture]\ncommand = '+json.dumps(command)+'\nargs = '+json.dumps(args)+'\n'+
                             ('enabled_tools=["alpha","beta","excluded"]\ndisabled_tools=["excluded"]\n'
                              if options is None else options))

    def session(self, **kw):
        broker = Session(self.root,'fixture',self.root,'r/agent/1',time.monotonic()+10,
                         lambda:self.stop,self.log.append,**kw)
        self.addCleanup(broker.close)
        return broker

    def test_group_denial_during_exit_needs_confirmation(self):
        import signal
        import subprocess
        from unittest.mock import Mock

        for exited in (True, False):
            with self.subTest(exited=exited):
                broker = self.session()
                proc = broker.proc = Mock(pid=1234)
                broker.folder = Mock()
                waiting = subprocess.TimeoutExpired('synthetic', 1)
                proc.wait.side_effect = [waiting, 0 if exited else waiting]
                proc.poll.side_effect = [None, 0 if exited else None]
                denied = PermissionError('denied')
                with patch('stdio_broker.os.killpg', side_effect=denied) as stop:
                    if exited:
                        broker.close()
                        proc.stdout.close.assert_called_once()
                        broker.folder.cleanup.assert_called_once()
                    else:
                        with self.assertRaises(PermissionError) as caught:
                            broker.close()
                        self.assertIs(caught.exception, denied)
                        broker.folder.cleanup.assert_not_called()
                    broker.close()
                    stop.assert_called_once_with(proc.pid, signal.SIGTERM)
                    self.assertEqual(proc.wait.call_count, 2)

    def start(self, **kw):
        broker = self.session(**kw)
        ticket = broker.preview()['approval']
        with patch.dict(os.environ, TEST_INHERIT='synthetic'):
            tools = broker.launch(ticket,confirmed=True)
        self.assertEqual(set(tools),{'alpha','beta'})
        return broker, tools

    def review(self, broker, selected=None):
        return broker.review_call(selected or ['alpha'],'alpha',{'text':'one'})['approval']

    def test_launch_is_explicit(self):
        broker = self.session()
        with patch('subprocess.Popen') as popen:
            preview = broker.preview()
            self.assertIn(str(self.script),preview['files'])
            for ticket, flag in [(preview['approval'],False),('different',True)]:
                with self.assertRaises(Refused):
                    broker.launch(ticket,confirmed=flag)
            self.script.write_text(self.script.read_text()+'\n')
            with self.assertRaisesRegex(Refused,'changed'):
                broker.launch(preview['approval'],confirmed=True)
            popen.assert_not_called()

    def test_literal_args_and_all_explicit(self):
        for direct in (False, True):
            with self.subTest(direct=direct):
                self.configure(direct=direct)
                broker, tools = self.start()
                self.assertIn('inputSchema',tools['alpha']['tool'])
                for selected in (['*'], ['hidden'], ['alpha','excluded'], ['beta'], ['alpha','alpha']):
                    with self.assertRaises(Refused):
                        self.review(broker,selected)
                for args in ({}, {'text':1}, {'text':'ok','other':3}):
                    with self.assertRaises(Refused):
                        broker.review_call(['alpha'],'alpha',args)
                old = self.review(broker)
                view = broker.review_call(sorted(tools),'alpha',{'text':'one'})
                view['arguments']['text']='mutated'
                with self.assertRaises(Refused):
                    broker.invoke(old,confirmed=True)
                with self.assertRaises(Refused):
                    broker.invoke(view['approval'],confirmed=False)
                result = broker.invoke(view['approval'],confirmed=True)
                self.assertEqual(json.loads(result['content'][0]['text']),['one',['normal','space and ; $HOME']])
                self.assertEqual([e['event'] for e in self.log[-4:]],['launch-reserved','listed','reserved','returned'])
                self.assertNotIn('one',json.dumps(self.log))
                self.assertIsNotNone(broker.proc.poll())
                with self.assertRaises(Refused):
                    broker.invoke(view['approval'],confirmed=True)

    def test_named_command_uses_fixed_lookup_and_pins_its_target(self):
        self.configure(direct=True)
        name='example-mcp'
        link=self.root/name
        link.symlink_to(self.script)
        self.path.write_text(self.path.read_text().replace(str(self.script), name))
        with patch('stdio_broker._locations', return_value=[self.root]):
            with self.session() as broker:
                view=broker.preview()
                self.assertEqual(view['registration']['command'],str(self.script))
                self.assertEqual(view['registration']['registeredCommand'],name)
                other=self.root/'other'
                other.write_bytes(self.script.read_bytes())
                other.chmod(0o700)
                link.unlink()
                link.symlink_to(other)
                with self.assertRaises(Refused):
                    broker.launch(view['approval'], confirmed=True)
            with self.session() as broker:
                token=broker.preview()['approval']
                self.assertIn('alpha', broker.launch(token, confirmed=True))
        for command in ['../example-mcp','./example-mcp','npx','/bin/sh','no-such-server']:
            self.path.write_text('[mcp_servers.fixture]\ncommand='+json.dumps(command))
            with self.assertRaises(Refused):
                self.session().preview()

    def test_unsupported(self):
        for options in ('enabled=false','url="https://example.invalid"','[mcp_servers.fixture.env]\nKEY="x"',
                        'env_vars=["TEST"]','cwd="/tmp"','tool_timeout_sec=3','disabled_tools="all"'):
            self.configure(options=options)
            with self.subTest(options=options), self.assertRaises(Refused):
                self.session().preview()
        self.path.write_text('[mcp_servers.fixture]\ncommand="/bin/sh"\nargs=["-c","echo x"]')
        with self.assertRaises(Refused):
            self.session().preview()
        self.configure()
        self.script.chmod(0o777)
        with self.assertRaises(Refused):
            self.session().preview()

    def test_absent_allowlist_and_explicit_empty_differ(self):
        for opts,expected in [('enabled_tools=[]',set()), ('disabled_tools=["alpha"]',{'beta','excluded','hidden'})]:
            self.configure(options=opts)
            with self.session() as broker:
                self.assertEqual(set(broker.launch(broker.preview()['approval'],confirmed=True)),expected)

    def test_pre_dispatch_drift(self):
        for mode in ('drift','registration','script','cancel'):
            with self.subTest(mode=mode):
                self.stop = False
                self.configure(mode)
                broker, _ = self.start()
                ticket = self.review(broker)
                if mode=='registration': self.configure(options='enabled=false')
                if mode=='script': self.script.write_text(self.script.read_text()+'\n')
                if mode=='cancel': self.stop = True
                with self.assertRaises(Refused):
                    broker.invoke(ticket,confirmed=True)
                self.assertEqual(self.log[-1]['event'],'listed')
                self.assertIsNotNone(broker.proc.poll())

    def test_discovery_failure(self):
        for mode in ('duplicate','cursor','version','hang'):
            self.configure(mode)
            broker = self.session()
            ticket = broker.preview()['approval']
            if mode=='hang': broker.deadline=time.monotonic()+.2
            with self.subTest(mode=mode), self.assertRaises(Refused):
                broker.launch(ticket,confirmed=True)
            self.assertIsNotNone(broker.proc.poll())

    def test_incomplete_outcomes(self):
        for mode in ('badid','lost','large','malformed','delay','sensitive'):
            self.configure(mode)
            broker,_ = self.start(max_frame=4096)
            ticket = self.review(broker)
            if mode=='delay': broker.deadline=time.monotonic()+.2
            with self.subTest(mode=mode), self.assertRaises(Unknown):
                broker.invoke(ticket,confirmed=True)
            self.assertEqual(self.log[-1]['event'],'reserved')
            self.assertIsNotNone(broker.proc.poll())
            with self.assertRaises(Refused):
                broker.invoke(ticket,confirmed=True)

    def test_tool_failure_explicit(self):
        self.configure('error')
        broker,_ = self.start()
        self.assertTrue(broker.invoke(self.review(broker),confirmed=True)['isError'])
        self.assertEqual(self.log[-1]['event'],'reported-error')

    def test_checkpoint_failure(self):
        for fail, expected in [('reserved', Refused),('returned',Unknown)]:
            broker,_ = self.start()
            def store(event):
                if event['event']==fail:
                    raise OSError('test')
                self.log.append(event)
            broker.checkpoint=store
            with self.assertRaises(expected):
                broker.invoke(self.review(broker),confirmed=True)
            self.assertEqual(self.log[-1]['event'],'listed' if fail=='reserved' else 'reserved')

    def test_active_cancel_after_dispatch(self):
        self.configure('delay')
        broker,_ = self.start()
        ticket = self.review(broker)
        # Cancel during the blocked response read, after writing the call.
        original = broker._read
        def read():
            if self.log[-1]['event']=='reserved':
                self.stop=True
            return original()
        broker._read = read
        with self.assertRaises(Unknown):
            broker.invoke(ticket,confirmed=True)
        self.assertEqual(self.log[-1]['event'],'reserved')
        self.assertIsNotNone(broker.proc.poll())

    def test_reviewed_registration_and_executable_must_stay_exact(self):
        for what in ('config','script','deny'):
            self.configure(direct=True)
            with self.session() as broker, patch('subprocess.Popen') as launch:
                approval = broker.preview()['approval']
                if what=='config':
                    self.configure('changed',direct=True)
                if what=='script':
                    self.script.write_text(self.script.read_text()+'\n')
                if what=='deny':
                    broker.checkpoint=lambda event:False
                with self.assertRaises(Refused):
                    broker.launch(approval,confirmed=True)
                launch.assert_not_called()

    def test_reject_unsupported_startup_forms(self):
        for arg in (['--api-key','synthetic'],['-c','print(1)'],['-m','example']):
            self.path.write_text('[mcp_servers.fixture]\ncommand='+json.dumps(str(Path(sys.executable).resolve()))+
                                 '\nargs='+json.dumps(arg))
            with self.assertRaises(Refused):
                self.session().preview()
        self.configure(direct=True)
        link = self.root/'alias.py'
        link.symlink_to(self.script)
        self.path.write_text(self.path.read_text().replace(str(self.script),str(link)))
        with self.assertRaises(Refused):
            self.session().preview()
