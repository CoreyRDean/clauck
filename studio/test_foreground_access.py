"""No account, model or network. Exercise the actual adapter over two local pipes."""
from contextlib import ExitStack, contextmanager
import json
import threading
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import app
import codex_adapter as adapter
import engine
import foreground_access as access
import foreground_store as store
import graph
import one_use
import provider
import retention
import test_codex_adapter
import trial_state as guard
import unknown_actions


class ForegroundAccess(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(TemporaryDirectory()))
        self.track = root / 'method-log'
        self.home = root / 'private'
        self.home.mkdir(mode=0o700)
        self.mode = 'zero_event'
        stack.enter_context(patch.object(guard, 'STORE', self.home))
        stack.enter_context(patch.object(socket, 'create_connection', side_effect=AssertionError))
        stack.enter_context(patch.object(adapter, '_command', self.command))
        stack.enter_context(patch.object(adapter, '_link_login', lambda folder: None))
        choice = dict(version=1, salt='a'*64, binding='b'*64, reserve=45)
        pref = dict(version=1, base=graph.digest(choice), revision='c'*64, reserve=0)
        for name, item in [(provider.FILENAME, choice), (provider.RESERVE_FILE, pref)]:
            retention.atomic(self.home / name, graph.encode(item))
            os.utime(self.home / name, (1700000000, 1700000000))
        self.host = self.studio()
        self.host.foreground = True
        fake = Mock(side_effect=[adapter.AdapterError('service_error', attempted=True),
                                 adapter.AdapterError('trial_stopped')])
        runtime = engine.Engine(self.host.runs, fake)
        self.key = runtime.create(one_use._definition(), {'note':'Historical'}, ['inference'], call_limit=3)
        step = runtime.advance(self.key)['states']['draft']
        runtime.action(self.key, 'retry', 'draft', step['token'], 'Historical synthetic retry')
        run = runtime.advance(self.key)
        self.ref = dict(id=self.key, seq=len(run['events']), digest=run['digest'])
        self.pending = dict(version=1, id='d'*32, at=1700000010, status='pending')
        lock = self.home / 'guarded-turn.lock'
        lock.touch(mode=0o600)
        retention.commit(lock, guard.BINDING, graph.digest(self.pending),
                         lambda: retention.atomic(lock.with_suffix('.json'), graph.encode(self.pending)), new=True)
        self.evidence = [*self.host.runs.glob(self.key+'.*'), *self.home.glob('guarded-turn.*'),
                         self.home / provider.FILENAME, self.home / provider.RESERVE_FILE]
        self.before = self.originals()

    def originals(self):
        return [(p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns) for p in self.evidence]

    def studio(self):
        result = app.Studio(self.home)
        self.addCleanup(result.stop)
        return result

    def command(self):
        values = getattr(self, 'reply', one_use.plan()['expected'])
        if self.mode == 'wrong':
            values['bullet2'] = 'Wrong'
        source = test_codex_adapter._CHILD.replace(
            'assert msg["method"] == method',
            'assert msg["method"] == method\n    with open(log, "a") as f: print(method, file=f)')
        source = source.replace('and p["outputSchema"] == schema', 'and p["outputSchema"]')
        source = source.replace('p["input"] == [{"type":"text","text":prompt}]', 'p["input"][0]["text"]')
        if self.mode == 'paid_after':
            source = source.replace('if mode == "zero_event": rate["credits"]["balance"]="0"',
                'rate["credits"]["balance"]="0"').replace('if True:\n    assert request("account/read")',
                'if True:\n    mode="weekly_paid"\n    assert request("account/read")')
        if self.mode == 'missing_by_id':
            source = source.replace('rateLimitsByLimitId={"codex":mapped}', 'rateLimitsByLimitId=None')
        if self.mode in ('disconnect', 'service', 'missing_by_id', 'wrong'):
            source = source.replace('balance=None', 'balance="0"')
        return [sys.executable, '-IB', '-c',
                'mode=%r\nraw=%r\nlog=%r\n' % (self.mode, json.dumps(values), str(self.track)) + source]

    def count(self):
        return self.track.read_text().splitlines().count('turn/start') if self.track.exists() else 0

    def review(self):
        unknown_actions._preview(self.host, self.ref)
        session = self.host.unknown_review
        access.inspect_account(self.host, self.ref, session)
        return session

    def record(self, manual=True):
        session = self.review()
        return access.record(self.host, self.ref, session, approval=access.approval_hash(session, manual),
                             manual=manual)

    def check_closed(self):
        self.assertEqual(guard.inspect_pending(), self.pending)
        self.assertTrue(guard.automatic_inference_blocked())
        self.assertEqual(self.originals(), self.before)
        with guard.locked() as ledger:
            with self.assertRaises(guard.StateError):
                ledger.acknowledge(self.pending)
        self.assertEqual(adapter.status()['reason'], 'prior_attempt')
        self.assertEqual(engine.replay_locks(self.host.engine.peek(self.key)), {'draft'})

    def test_success(self):
        token = self.record()
        self.assertEqual(self.count(), 0)
        self.assertIsNone(access.token(self.host))
        result = access.test_once(self.host, token)
        self.assertEqual(result.get('phase'), 'enabled', result)
        self.assertEqual(self.count(), 1)
        self.assertEqual(result['output'], one_use.plan()['expected'])
        self.assertEqual(access.token(self.host), token)
        self.assertIsNone(access.token(self.host, self.key))
        self.assertIsNone(access.token(self.host, result['test']))
        with self.assertRaises(guard.StateError):
            access.test_once(self.host, token)
        self.check_closed()
        self.assertEqual(self.count(), 1)

    def test_credit_or_missing_claim_denied(self):
        for self.mode in ('weekly_paid', 'missing_by_id', 'plus', 'denied', 'negative', 'expired'):
            with self.subTest(mode=self.mode), self.assertRaises(adapter.AdapterError):
                self.record()
        self.assertEqual(self.count(), 0)
        self.assertFalse(guard.separated())

    def test_wrong_owner_or_stale_review(self):
        session = self.review()
        with self.assertRaises(ValueError):
            access.record(self.host, self.ref, session, approval=access.approval_hash(session, False), manual=True)
        session['deadline'] = 0
        with self.assertRaises(ValueError):
            access.record(self.host, self.ref, session, approval=access.approval_hash(session, True), manual=True)
        self.assertFalse(guard.separated())
        self.assertEqual(self.count(), 0)

    def test_one_shot_only(self):
        token = self.record(manual=False)
        self.assertEqual(access.test_once(self.host, token)['phase'], 'tested')
        self.assertIsNone(access.token(self.host))
        with self.assertRaises(adapter.AdapterError):
            access.Foreground(self.host, token, 'builder')('different', test_codex_adapter.SCHEMA)
        self.assertEqual(self.count(), 1)
        self.check_closed()

    def test_changed_prompt(self):
        token = self.record()
        with self.assertRaises(adapter.AdapterError):
            key = access.view(self.host)['test']
            access.Foreground(self.host, token, 'test', key)('different', test_codex_adapter.SCHEMA)
        self.assertEqual(self.count(), 0)
        self.check_closed()

    def _failure(self, mode):
        token = self.record()
        self.mode = mode
        self.assertEqual(access.test_once(self.host, token)['phase'], 'incomplete')
        self.assertEqual(self.count(), 1)
        restored = self.studio()
        restored.foreground = True
        self.assertIsNone(access.token(restored))
        with self.assertRaises(guard.StateError):
            access.test_once(restored, token)
        self.check_closed()
        self.assertEqual(self.count(), 1)

    def test_lost_response(self):
        self._failure('disconnect')

    def test_credit_change_after_send(self):
        self._failure('paid_after')

    def test_wrong_output(self):
        token = self.record()
        self.mode = 'wrong'
        with self.assertRaises(guard.StateError):
            access.test_once(self.host, token)
        self.assertIsNone(access.token(self.host))
        self.assertEqual(self.count(), 1)
        self.check_closed()

    def test_hold_cannot_be_reconciled_or_cancelled(self):
        self.record()
        with self.assertRaises(ValueError):
            self.host.engine.action(self.key, 'cancel', note='old')
        state = self.host.request('provider-hold', {})
        self.assertFalse(state['canSetReserve'] or state['canAcknowledge'])
        self.check_closed()

    def test_held_lock_prevents_concurrent_send(self):
        token = self.record()
        with guard.locked():
            with self.assertRaises(guard.StateError):
                access.test_once(self.host, token)
        self.assertEqual(self.count(), 0)
        self.check_closed()

    def test_older_account_changed_before_record(self):
        session = self.review()
        session['account']['binding'] = 'f'*64
        with self.assertRaises(adapter.AdapterError):
            access.record(self.host, self.ref, session, approval=access.approval_hash(session, True),
                          manual=True)
        self.assertFalse(guard.separated())
        self.assertEqual(self.count(), 0)

    def test_interrupted_reservation(self):
        token = self.record()
        with guard.locked() as ledger, store.checked(self.host, ledger.pending()) as (seal, state):
            receipt = store.Receipt(self.host, ledger.pending(), seal, state)
            receipt.begin()
        with self.assertRaises(guard.StateError):
            access.test_once(self.host, token)
        self.assertEqual(self.count(), 0)
        self.check_closed()

    def test_replaced_snapshot_invalidates_grant(self):
        token = self.record()
        self.assertEqual(access.test_once(self.host, token)['phase'], 'enabled')
        path = store.folder() / 'state.json'
        retention.atomic(path, graph.encode(store._state('test-ready')))
        self.assertIsNone(access.token(self.host))
        with self.assertRaises(guard.StateError):
            access.test_once(self.host, token)
        self.assertEqual(self.count(), 1)
        self.check_closed()

    def test_stop_after_partial_record(self):
        with patch.object(store, '_save', side_effect=OSError('fixture')):
            with self.assertRaises(guard.StateError):
                self.record()
        self.assertIsNone(access.token(self.host))
        self.assertEqual(self.count(), 0)
        self.check_closed()

    def test_foreground_tool_with_separate_hold(self):
        import packet, test_ref_adapter, test_stdio_broker
        token = self.record()
        access.test_once(self.host,token)
        gui = self.studio()
        gui.foreground = True
        gui.mcp_root = root = self.home/'codex-fixture'
        root.mkdir(mode=0o700)
        script = root/'example.py'
        script.write_text(test_stdio_broker.SERVER)
        (root/'config.toml').write_text('[mcp_servers.demo]\ncommand='+json.dumps(str(Path(sys.executable).resolve()))+
            '\nargs='+json.dumps([str(script),'normal'])+'\nenabled_tools=["alpha"]\n')
        def api(op,**data):
            return gui.request(op,data,local_log=True)
        child = test_codex_adapter._CHILD.replace('        p = request("thread/start")',
            '        request("configRequirements/read")\n        reply(requirements=None)\n        p = request("thread/start")')
        child = child.replace('not p["dynamicTools"]',
            'len(p["dynamicTools"])==1 and p["dynamicTools"][0]["name"].startswith("mcp_")\n        alias=p["dynamicTools"][0]["name"]')
        call = (test_ref_adapter._CALL.replace('else 2):','else 1):').replace('"search_sources"','alias')
                .replace('{"query":"synthetic query"}','{"text":"synthetic query"}')
                .replace('assert result["contentItems"] == [dict(type="inputText", text=text)]',
                         'assert "synthetic query" in result["contentItems"][0]["text"]'))
        child = child.replace('if mode == "hang":', call + '\nif mode == "hang":')
        with patch.object(test_codex_adapter,'_CHILD',child):
            ticket = api('mcp-preview',node='draft',server='demo')['ticket']
            api('mcp-launch',ticket=ticket,confirmed=True)
            self.assertEqual(self.count(),1)
            row = api('mcp-select',ticket=ticket,tools=['alpha'])['selection']
            g = one_use._definition()
            g['nodes'][1]['config']['access'] = dict(instructions=[],tools=[],mcp=[row])
            consent = api('agent-review', graph=g)['ticket']
            created = api('start',graph=g,inputs=dict(note='New request'),grants=['inference'],
                callLimit=1,occurrence='2'*32,accessConsent=dict(ticket=consent,confirmed=True))
            for stage in ['call','result']:
                for i in range(500):
                    items = api('mcp-pending')['items']
                    if items:
                        break
                    if i>5 and not gui.active:
                        break
                    threading.Event().wait(.01)
                self.assertTrue(items, (gui.errors,gui.engine.peek(created['id'])['states']['draft']))
                self.assertEqual(items[0]['stage'],stage)
                api('mcp-answer',ticket=items[0]['ticket'],allow=True)
            gui.wait_for_work()
        run = gui.engine.peek(created['id'])
        self.assertEqual(run['status'],'completed', (gui.errors,run['states']['draft']))
        self.assertEqual(run['callBudget']['used'],1)
        self.assertEqual(self.count(),2)
        self.assertEqual(sum(len(e.get('mcpCalls',[])) for e in run['events']),1)
        self.assertNotIn('synthetic query',json.dumps(run))
        packet.evidence(run)
        self.check_closed()

    def test_installed_editor_and_builder_after_restart(self):
        import examples
        token = self.record()
        access.test_once(self.host, token)
        gui = self.studio()
        gui.foreground = True
        self.assertTrue(gui.bootstrap()['provider']['manualOnly'])
        self.assertEqual(gui.bootstrap()['providerHold'], '')
        self.assertEqual(gui.request('provider-hold', {}, local_log=True)['manualPhase'], 'enabled')
        self.assertTrue(gui.request('status', {}, local_log=True)['available'])
        self.assertFalse(gui.request('status', {})['available'])
        self.assertTrue(gui.request('read', dict(id=self.key, display=True),
                                    local_log=True)['recoveryReview']['separateHold'])
        self.assertEqual(self.count(), 1)
        request = dict(graph=examples.library()[0], intent='Rename this graph.', mode='codex')
        view = gui.request('build-preview', request, local_log=True)
        body = dict(request, ticket=view['ticket'], material=view['material'], confirmed=True)
        import builder
        proposal = graph.loads(view['prompt'][len(builder.RULES):])['current']
        proposal.update(name='Renamed')
        self.reply = dict(graph=graph.encode(proposal).decode(), summary='Renamed the graph.', question='')
        result = gui.request('build', body, local_log=True)
        self.assertEqual(result['graph']['name'], 'Renamed')
        self.assertEqual(self.count(), 2)
        with self.assertRaises(ValueError):
            gui.request('build', body, local_log=True)
        del self.reply
        payload = dict(graph=one_use._definition(), inputs=dict(note='Fresh request'), step=True,
                       occurrence='e'*32, grants=['inference'], callLimit=1)
        created = gui.request('start', payload, local_log=True)
        gui.wait_for_work()
        self.assertEqual(gui.engine.peek(created['id'])['status'], 'paused', gui.errors)
        self.assertEqual(self.count(), 2)
        restored = self.studio()
        restored.foreground = True
        self.assertEqual(access.token(restored, created['id']), token)
        restored.request('action', dict(id=created['id'], command='resume'), local_log=True)
        restored.wait_for_work()
        current = restored.engine.peek(created['id'])
        self.assertEqual(current['status'], 'completed', (current['states'], restored.errors))
        self.assertEqual(current['callBudget']['used'], 1)
        self.assertFalse(restored.request('start', payload, local_log=True)['created'])
        self.assertEqual(self.count(), 3)
        self.check_closed()

    def test_display_poll_does_not_consume_an_attempt(self):
        """Put the display read exactly between local dispatch and file admission."""
        token = self.record()
        access.test_once(self.host, token)
        gui = self.studio()
        gui.foreground = True
        payload = dict(graph=one_use._definition(), inputs=dict(note='New request'), step=False,
                       occurrence='e'*32, grants=['inference'], callLimit=1)
        entering, reading, acquiring, finished = (threading.Event() for _ in range(4))
        reader = threading.current_thread()
        admit, checked = adapter._admit, store.checked

        @contextmanager
        def dispatch(trial, *args, **kwargs):
            self.assertEqual(trial.purpose, 'run')
            entering.set()
            self.assertTrue(reading.wait(4))
            acquiring.set()
            try:
                with admit(trial, *args, **kwargs) as ticket:
                    yield ticket
            finally:
                finished.set()

        @contextmanager
        def inspect(studio, marker):
            with checked(studio, marker) as state:
                if threading.current_thread() is reader and entering.is_set():
                    reading.set()
                    self.assertTrue(acquiring.wait(4))
                    # Give the worker time to attempt the nonblocking flock
                    # while the display still holds its shared descriptor.
                    finished.wait(0.05)
                yield state

        with patch.object(adapter, '_admit', dispatch), patch.object(store, 'checked', inspect):
            created = gui.request('start', payload, local_log=True)
            self.assertTrue(entering.wait(4))
            gui.request('read', dict(id=created['id'], display=True), local_log=True)
            gui.wait_for_work()
        self.assertTrue(reading.is_set() and finished.is_set())
        run = gui.engine.peek(created['id'])
        self.assertEqual(run['status'], 'completed', run['states']['draft'].get('error'))
        self.assertEqual((run['callBudget']['used'], self.count()), (1, 2))
        self.check_closed()

    def test_display_coordination_never_replaces_the_file_lock(self):
        import fcntl
        token = self.record()
        access.test_once(self.host, token)
        attempts = self.count()
        route = access.Foreground(self.host, token, 'check')
        with (self.home / 'guarded-turn.lock').open('rb') as reader:
            fcntl.flock(reader, fcntl.LOCK_SH | fcntl.LOCK_NB)
            self.assertEqual(route.status()['reason'], 'busy')
        with guard.locked():
            # A real writer keeps priority. A display read must not wait
            # for its conclusion or report a grant using the last snapshot.
            self.assertIsNone(access.token(self.host))
            self.assertEqual(route.status()['reason'], 'busy')
        self.assertEqual(self.count(), attempts)
        self.check_closed()

    def test_stalled_display_read_releases_no_guard(self):
        from concurrent.futures import ThreadPoolExecutor
        token = self.record()
        access.test_once(self.host, token)
        route = access.Foreground(self.host, token, 'check')
        original = self.track.read_bytes()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with guard.inspect_locked(display=True):
                self.assertEqual(pool.submit(route.status).result(timeout=3)['reason'], 'busy')
        self.assertEqual(self.track.read_bytes(), original)
        self.assertEqual(access.token(self.host), token)
        self.check_closed()

    def test_old_run_and_headless_requests_stay_closed(self):
        token = self.record()
        old = self.host.engine.create(one_use._definition(), dict(note='Before'), ['inference'], call_limit=1)
        access.test_once(self.host, token)
        self.assertIsNone(access.token(self.host, old))
        self.host.request('action', dict(id=old, command='continue'), local_log=True)
        self.host.wait_for_work()
        self.assertEqual(self.host.engine.peek(old)['status'], 'paused')
        self.assertEqual(self.host.engine.peek(old)['callBudget']['used'], 0)
        self.assertEqual(self.count(), 1)
        cli = self.studio()
        created = cli.request('start', dict(graph=one_use._definition(), inputs=dict(note='Headless'),
                                           grants=['inference'], callLimit=1))
        cli.wait_for_work()
        self.assertEqual(cli.engine.peek(created['id'])['status'], 'paused')
        self.assertEqual(self.count(), 1)
        self.check_closed()
