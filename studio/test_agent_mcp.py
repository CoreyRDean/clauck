"""No installed configuration, model, network or live service. Temporary Python fixture only."""
from concurrent.futures import ThreadPoolExecutor
import copy
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import agent_mcp as m
import app
import audit
import codex_adapter as adapter
import packet
import call_limit
import examples
import graph
import test_stdio_broker


class Manual(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.script = self.root / 'server.py'
        self.script.write_text(test_stdio_broker.SERVER.replace('listed==2', 'listed>=2'))
        self.config = self.root / 'config.toml'
        self.configure('ok')
        self.studio = SimpleNamespace(home=self.root, mcp_root=self.root, stopping=False,
                                      mcp_eligible=lambda name: name == 'local')
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(self.pool.shutdown)
        self.studio.mcp_preflight = lambda name: self.assertEqual(name, 'local')
        self.addCleanup(m.shutdown, self.studio)

    def configure(self, mode):
        self.config.write_text('[mcp_servers.local]\ncommand=' + json.dumps(str(Path(sys.executable).resolve())) +
                               '\nargs=' + json.dumps([str(self.script),mode]) +
                               '\nenabled_tools=["alpha","beta","excluded"]\ndisabled_tools=["excluded"]\n')

    def api(self, op, **data):
        return m.request(self.studio, 'mcp-'+op, data)

    def select(self, node='author', selection=None):
        fields = {} if selection is None else dict(selection=selection)
        preview = self.api('preview', node=node, server='local', **fields)
        ticket = preview['ticket']
        self.assertEqual(preview['args'][0], str(self.script))
        listed = self.api('launch', ticket=ticket, confirmed=True)
        self.assertEqual(listed['ticket'],ticket)
        self.assertEqual([x['name'] for x in listed['tools']],['alpha','beta'])
        self.assertIn('inputSchema',listed['tools'][0])
        return self.api('select', ticket=ticket, tools=['beta','alpha'])['selection']

    def make_run(self, row):
        n = examples.node
        g = examples.cycle('Title', [n('input','Input','input',0),
            n('author','Draft','agent',1,out='object',fields=['title'],prompt='Write a title.'),
            n('peer','Peer','agent',1,out='object',fields=['title'],prompt='Review.')], [('input','author'),('input','peer')])
        g['nodes'][1]['config']['access'] = dict(instructions=[],tools=[],mcp=[row])
        rid = 'd'*32
        inputs = dict(input='Draft')
        created = dict(protocol=4,event='created',node='',step=False,occurrence=rid,
                       digest=graph.digest(g),callLimit=2, request=call_limit.request(g,inputs,['inference'],False,2))
        return dict(id=rid,graph=g,digest=created['digest'],events=[created],inputs=inputs,
                    protocol=4,grants=['inference'],status='running')

    def connect(self):
        run = self.make_run(self.select())
        m.verify(self.studio,run['graph'])
        grant = m.bind(self.studio,run)
        router = grant.router(run,'author',1,lambda:False)
        router.deadline = time.monotonic()+5
        return run,grant,router

    def pending(self, stage, future):
        for _ in range(300):
            items = self.api('pending')['items']
            if items:
                self.assertEqual(items[0]['stage'],stage)
                return items[0]
            if future.done():
                self.fail(str(future.exception()))
            time.sleep(.01)
        self.fail('No pending operator decision.')

    def ask(self, router, call='a'):
        return self.pool.submit(router.call,router.tools[0]['name'],{'text':'private argument'},call)

    def test_discovery_reused_and_bound_to_one_node_and_run(self):
        selection = self.select()
        self.assertEqual([x['name'] for x in selection['tools']],['alpha','beta'])
        with patch('subprocess.Popen') as proc:
            self.assertTrue(self.api('preview',node='author',server='local',selection=selection)['connected'])
            run = self.make_run(selection)
            wrong = copy.deepcopy(run['graph'])
            wrong['nodes'][1]['id'] = 'other'
            wrong['edges'][0]['to'] = 'other'
            with self.assertRaises(ValueError):
                m.verify(self.studio,wrong)
            m.verify(self.studio,run['graph'])
            grant = m.bind(self.studio,run)
            self.assertTrue(m.connected(self.studio,run))
            self.assertEqual(self.api('pending')['active'],[run['id']])
            self.assertIsNone(grant.router(run,'peer',1,lambda:False))
            with self.assertRaises(ValueError):
                grant.check(dict(run,id='a'*32))
            with self.assertRaises(ValueError):
                m.bind(self.studio,run)
            proc.assert_not_called()
        self.api('close',id=run['id'])
        self.assertFalse(m.connected(self.studio,run))
        self.assertFalse(self.api('pending')['active'])

    def test_manual_call_and_result_both_mandatory(self):
        run,grant,router = self.connect()
        self.assertEqual(len(router.tools),2)
        with self.assertRaises(ValueError):
            router.call('alpha',{'text':'x'},'unbound')
        for call in ('one','two'):
            future = self.ask(router,call)
            q = self.pending('call',future)
            self.assertEqual(q['id'],run['id'])
            self.assertEqual(q['arguments'],dict(text='private argument'))
            self.assertEqual(q['previousUnknown'],0)
            with self.assertRaises(ValueError):
                self.api('answer',ticket=q['ticket'],allow=1)
            self.api('answer',ticket=q['ticket'],allow=True)
            with self.assertRaises(ValueError):
                self.api('answer',ticket=q['ticket'],allow=True)
            r = self.pending('result',future)
            self.assertNotEqual(q['ticket'],r['ticket'])
            self.assertFalse(future.done())
            self.api('answer',ticket=r['ticket'],allow=True)
            self.assertEqual(json.loads(future.result(3)),r['result'])
        with self.assertRaisesRegex(ValueError,'already'):
            self.ask(router,'two').result(2)
        journal = self.root/'mcp-receipts'
        self.assertEqual(len(list(journal.glob('*.reserved'))),2)
        self.assertEqual(len(list(journal.glob('*.approved'))),2)
        for path in journal.iterdir():
            self.assertNotIn('private argument',path.read_text())
        router.close()
        with self.assertRaises(ValueError):
            self.ask(router,'three').result(2)

    def test_eligibility_and_unsolicited_access(self):
        del self.studio.mcp_eligible
        with self.assertRaisesRegex(ValueError,'policy'):
            self.api('preview',node='author',server='local')
        self.studio.mcp_eligible = lambda _:True
        ticket = self.api('preview',node='author',server='local')['ticket']
        with patch('subprocess.Popen') as proc, self.assertRaises(ValueError):
            self.api('launch',ticket=ticket,confirmed=False)
        proc.assert_not_called()
        run,grant,router = self.connect()
        future = self.ask(router)
        q = self.pending('call',future)
        self.studio.mcp_eligible = lambda _:False
        self.api('answer',ticket=q['ticket'],allow=True)
        with self.assertRaises(ValueError):
            future.result(2)
        self.assertFalse(m.connected(self.studio,run))
        self.assertFalse(list((self.root/'mcp-receipts').glob('*.reserved')))

    def test_decline_before_and_after_dispatch(self):
        _,_,router = self.connect()
        first = self.ask(router)
        self.api('answer',ticket=self.pending('call',first)['ticket'],allow=False)
        with self.assertRaisesRegex(ValueError,'declined'):
            first.result(2)
        self.assertFalse(list((self.root/'mcp-receipts').glob('*.reserved')))
        second = self.ask(router,'next')
        self.api('answer',ticket=self.pending('call',second)['ticket'],allow=True)
        self.api('answer',ticket=self.pending('result',second)['ticket'],allow=False)
        with self.assertRaisesRegex(ValueError,'declined'):
            second.result(2)
        self.assertFalse(list((self.root/'mcp-receipts').glob('*.approved')))

    def test_abort_and_shutdown(self):
        run,grant,router = self.connect()
        future = self.ask(router)
        token = self.pending('call',future)['ticket']
        m.shutdown(self.studio)
        with self.assertRaises(ValueError):
            future.result(2)
        with self.assertRaises(ValueError):
            self.api('answer',ticket=token,allow=True)
        self.assertIsNotNone(grant.bindings['author','local'].wire.proc.poll())

    def test_reconnect_unknown_history_and_duplicate_guard(self):
        self.configure('lost')
        run,grant,router = self.connect()
        future = self.ask(router)
        self.api('answer',ticket=self.pending('call',future)['ticket'],allow=True)
        with self.assertRaisesRegex(ValueError,'unknown'):
            future.result(3)
        self.assertFalse(m.connected(self.studio,run))
        saved = run['graph']['nodes'][1]['config']['access']['mcp'][0]
        self.assertEqual(self.select(selection=saved),saved)
        fresh = m.bind(self.studio,run).router(run,'author',1,lambda:False)
        with self.assertRaisesRegex(ValueError,'already'):
            self.ask(fresh).result(2)
        next_call = self.ask(fresh,'new')
        q = self.pending('call',next_call)
        self.assertEqual(q['previousUnknown'],1)
        self.api('answer',ticket=q['ticket'],allow=False)
        with self.assertRaises(ValueError):
            next_call.result(2)

    def test_nested_copy_and_edited_selection_require_fresh_review(self):
        selection = self.select()
        g = self.make_run(selection)['graph']
        altered = copy.deepcopy(g)
        altered['nodes'][1]['config']['access']['mcp'][0]['tools'][0]['digest'] = '0'*64
        with self.assertRaises(ValueError):
            m.verify(self.studio,altered)
        wrapper = dict(nodes=[examples.node('child','Nested','cycle',1,pin=graph.digest(g))],
                       edges=[], packages={graph.digest(g):g})
        with self.assertRaises(ValueError):
            m.verify(self.studio,wrapper)
        self.select(node='child/author',selection=selection)
        m.verify(self.studio,wrapper)
        self.configure('changed')
        with self.assertRaises(ValueError):
            m.verify(self.studio,wrapper)
        with self.assertRaises(ValueError):
            self.api('preview',node='child/author',server='local',selection=selection)

    def test_after_a_long_review_recheck_access_before_dispatch(self):
        run, grant, router = self.connect()
        router.deadline = None
        future = self.ask(router)
        q = self.pending('call', future)
        self.studio.mcp_eligible = lambda name: False
        self.api('answer', ticket=q['ticket'], allow=True)
        with self.assertRaises(ValueError):
            future.result(3)
        self.assertFalse(list((self.root/'mcp-receipts').glob('*.reserved')))

    def test_operator_can_stop_while_waiting_on_a_review(self):
        run, grant, router = self.connect()
        router.deadline = None
        future = self.ask(router)
        self.pending('call', future)
        router.close()
        with self.assertRaisesRegex(ValueError, 'cancelled'):
            future.result(3)
        self.assertFalse(self.api('pending')['items'])

    def test_deadline_and_disconnect_during_result_review(self):
        run,grant,router = self.connect()
        router.deadline = time.monotonic() - 1
        with self.assertRaisesRegex(ValueError,'deadline'):
            self.ask(router).result(2)
        router.deadline = time.monotonic() + 5
        future = self.ask(router)
        self.api('answer',ticket=self.pending('call',future)['ticket'],allow=True)
        ticket = self.pending('result',future)['ticket']
        self.api('close',id=run['id'])
        with self.assertRaises(ValueError):
            future.result(2)
        self.assertFalse(self.api('pending')['items'])
        with self.assertRaises(ValueError):
            self.api('answer',ticket=ticket,allow=True)
        self.assertFalse(list((self.root/'mcp-receipts').glob('*.approved')))
        self.assertIsNotNone(grant.bindings['author','local'].wire.proc.poll())

    def test_session_only_in_local_window_and_single_agent(self):
        calls = []
        def turn(prompt, schema, cancel=None, *, router=None):
            calls.append(router)
            if router is not None:
                context = adapter._ReferenceTools(None, router)
                tool = router.tools[0]["name"]
                args = {"text":"private request"}
                identity = dict(id="request1", tool=tool, arguments=args)
                context.item("item/started", dict(identity,status="inProgress"))
                frame = dict(id=3,params=dict(tool=tool,callId="request1",arguments=args))
                answer = context.respond(frame)["result"]
                self.assertTrue(answer["success"])
                self.assertIn("private request", answer["contentItems"][0]["text"])
                context.item("item/completed",dict(identity,status="completed",success=True))
                with self.assertRaises(adapter.AdapterError):
                    context.respond(frame)
                with self.assertRaises(adapter.AdapterError):
                    context.item("item/started",dict(identity,id="next",tool="read_source",status="inProgress"))
            return {"title":"Local"}, dict(synthetic=True,tools=router is not None,mcpTools=router is not None)
        old = self.studio
        host = self.studio = app.Studio(self.root/"workspace",invoke=turn)
        self.addCleanup(host.stop)
        host.engine.model_ready = lambda:True
        host.mcp_eligible, host.mcp_preflight, host.mcp_root = old.mcp_eligible,old.mcp_preflight,self.root
        for op in m.OPS:
            with self.assertRaisesRegex(ValueError, 'Studio window'):
                host.request(op,{})
        selected = self.select()
        original = self.make_run(selected)
        g = graph.validate(original["graph"])
        row = g["nodes"][1]["config"]["access"]
        for invalid in ([],[selected,selected],[dict(selected,tools=[])],
                        [dict(selected,registration="stale")],[dict(selected,server="untrusted/key")]):
            with self.assertRaises(ValueError):
                graph._access(dict(row,mcp=invalid))
        def local(op,**data):
            return host.request(op,data,local_log=True)
        info = local("agent-review",graph=g)
        self.assertEqual(info['agents'][0]['mcp'],[selected])
        self.assertNotIn(str(self.script), json.dumps(info))
        ready = dict(graph=g,inputs=original['inputs'],grants=['inference'],
                     occurrence=original['id'],callLimit=2,
                     accessConsent=dict(ticket=info['ticket'],confirmed=True))
        key = local("start",**ready)['id']
        worker = self.pool.submit(host.wait_for_work)
        for stage in ("call","result"):
            item = self.pending(stage,worker)
            self.assertEqual(item["node"],"author")
            self.assertEqual(item["id"],key)
            local("mcp-answer", ticket=item["ticket"],allow=True)
        worker.result(5)
        self.assertFalse(host.errors)
        run = host.engine.peek(key)
        self.assertEqual(run["status"],"completed",str(run['events'][-4:]))
        self.assertEqual(len(calls),2)
        self.assertEqual(calls.count(None),1)
        self.assertTrue(next(x for x in calls if x is not None).closed.is_set())
        self.assertFalse(local("mcp-pending")["active"])
        for private in ["private request",str(self.script)]:
            self.assertNotIn(private,json.dumps(run))
        event = next(e for e in run["events"] if e["event"]=="inference" and e["node"]=="author")
        self.assertEqual(event['mcpCalls'][0]['name'],'alpha')
        packet.evidence(run)
        import attempt_history
        report = local('attempt-history', id=key, seq=run['events'][-1]['seq'], digest=run['digest'])
        self.assertEqual(report['tools']['returns'], 1)
        author = next(a for a in report['attempts'] if a['node'] == 'author')
        self.assertTrue(author['selectionRecorded'] and report['checked'])
        self.assertEqual(sum(author['returns']), 1)
        self.assertFalse(any(a.get('returns') for a in report['attempts'] if a['node'] != 'author'))
        for field in ('receipt', 'arguments', 'result'):
            self.assertNotIn(event['mcpCalls'][0][field], str(report))
        event['mcpCalls'][0]['name']='injected'
        with self.assertRaises(ValueError):
            attempt_history.describe(run)
        with self.assertRaises(ValueError):
            packet.evidence(run)

    def test_managed_policy_missing_preflight_does_not_launch(self):
        pending = self.api('preview',node='author',server='local')
        def reject(name):
            raise ValueError('Cannot verify policy')
        self.studio.mcp_preflight = reject
        with patch('subprocess.Popen') as proc:
            with self.assertRaisesRegex(ValueError, 'policy'):
                self.api('launch',ticket=pending["ticket"],confirmed=True)
            proc.assert_not_called()

    def test_stale_launch_and_old_server_ticket(self):
        p = self.api('preview',node='author',server='local')
        self.api('close',ticket=p['ticket'])
        with self.assertRaises(ValueError):
            self.api('launch',ticket=p['ticket'],confirmed=True)
        p = self.api('preview',node='author',server='local')
        self.api('launch',ticket=p['ticket'],confirmed=True)
        self.api('close',ticket=p['ticket'])
        with self.assertRaises(ValueError):
            self.api('select',ticket=p['ticket'],tools=['alpha'])

    def test_app_server_sees_only_selected_tools_and_checks_requirements(self):
        import provider
        import test_codex_adapter as fixture
        import test_ref_adapter as refs

        run, grant, router = self.connect()
        route = provider.Selected(self.root, None)
        offline = fixture.Offline()
        self.addCleanup(offline.doCleanups)
        offline.setUp()
        self.addCleanup(offline.tearDown)
        source = fixture._CHILD
        target = '        p = request("thread/start")'
        preflight = '        request("configRequirements/read")\n        reply(requirements=None)\n'
        child = source.replace(target, preflight + target)
        # An administrator policy must stop admission before any thread or request.
        with patch.object(fixture, '_CHILD', child.replace('requirements=None', 'requirements={}')):
            with self.assertRaises(adapter.AdapterError) as exc:
                route(fixture.PROMPT, fixture.SCHEMA, router=router)
            self.assertEqual(exc.exception.code, 'isolation')
            self.assertFalse(exc.exception.attempted)
        # Reopen the synthetic connection after the managed policy test.
        route = provider.Selected(self.root, None)
        with patch.object(fixture, '_CHILD', child):
            self.assertTrue(adapter.check_mcp_policy(route)['available'])
        tools = [dict(t, type='function') for t in router.tools]
        child = child.replace('not p["dynamicTools"]', 'p["dynamicTools"] == '+repr(tools))
        call = (refs._CALL.replace('else 2):','else 1):').replace('"search_sources"',repr(tools[0]['name']))
                .replace('{"query":"synthetic query"}','{"text":"synthetic query"}')
                .replace('assert result["contentItems"] == [dict(type="inputText", text=text)]',
                         'assert "synthetic query" in result["contentItems"][0]["text"]'))
        child = child.replace('if mode == "hang":', call + '\nif mode == "hang":')
        with patch.object(fixture, '_CHILD', child):
            def cancel():
                return False
            phases = []
            cancel.studio_wait = phases.append
            future = self.pool.submit(route, fixture.PROMPT, fixture.SCHEMA, cancel=cancel, router=router)
            for stage in ('call','result'):
                q = self.pending(stage, future)
                # Simulate reading both prompts past the old deadline.
                grant.bindings['author','local'].wire.deadline = 0
                self.assertEqual(q['node'],'author')
                self.api('answer',ticket=q['ticket'],allow=True)
            output, meta = future.result(4)
        self.assertEqual(phases[0], 'sent')
        self.assertEqual(phases[-1], 'checking')
        self.assertIsNone(router.deadline)
        self.assertEqual(output,fixture.ANSWER)
        self.assertTrue(meta['tools'] and meta['mcpTools'])
        self.assertFalse(meta['creditsAllowed'])
        self.assertNotIn('synthetic query', str(meta))
