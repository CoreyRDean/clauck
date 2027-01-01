"""Window controls, actual schedule admission and isolated stdio clients."""
import json
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import bridge
import examples
from test_mcp import request


class LocalServices(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.model = Mock(side_effect=AssertionError('No model'))
        self.studio = app.Studio(self.home, invoke=self.model)
        self.addCleanup(self.studio.stop)
        self.timer = self.studio.workspace.schedules
        self.now = 60
        self.timer.clock = lambda: self.now
        self.timer.processes = Mock(return_value=[])
        self.timer.dispatch = Mock()
        self.addCleanup(self.model.assert_not_called)

    def status(self):
        return self.studio.request('services', {}, local_log=True)

    def change(self, service, enabled, review=None, **extra):
        data = dict(service=service, enabled=enabled, expected=review or self.status()['revision'],
                    confirmed=True)
        return self.studio.request('set-service', dict(data, **extra), local_log=True)

    def enroll(self, name, **kw):
        data = dict(id=name, revision=1, graph=examples.library()[0], inputs={'title': 'Test'},
                    rule=dict(type='cron', cron='* * * * *'), automatic=True,
                    grants=[], step=False, confirmed=True)
        return self.studio.request('schedule-enroll', dict(data, **kw))

    def rows(self):
        return {row['id']: row for row in self.studio.request('schedule-list', {})['schedules']}

    def test_window_only_explicit_current_review(self):
        initial = self.status()
        self.assertTrue(initial['scheduler'] and initial['mcp'])
        self.assertFalse(initial['worker'] or initial['connected'])
        self.assertEqual(initial['counts']['automatic'], 0)
        self.studio.workspace.start()
        self.assertTrue(self.status()['worker'])
        for extra in ({'confirmed': 1}, {'unexpected': True}):
            with self.assertRaises(ValueError):
                self.change('mcp', False, **extra)
        with self.assertRaises(ValueError):
            self.change('scheduler', 0)
        with self.assertRaises(ValueError):
            self.studio.request('services', {})
        for actor in ['cli', 'mcp']:
            session = bridge.Session(home=self.home, actor=actor)
            self.addCleanup(session.close)
            for op in ('services', 'set-service'):
                with self.assertRaises(ValueError):
                    session.call(op, {})
        self.change('scheduler', False)
        with self.assertRaises(ValueError):
            self.change('scheduler', True, initial['revision'])
        before = self.status()
        self.enroll('new')
        with self.assertRaises(ValueError):
            self.change('scheduler', True, before['revision'])
        self.assertFalse(self.status()['scheduler'])

    def test_no_new_admissions_or_catch_up_across_clients(self):
        self.enroll('cron')
        self.enroll('event', rule=dict(type='process_starts', match='Sample'))
        self.enroll('paused')
        before = self.rows()
        self.studio.request('schedule-pause', dict(id='paused', confirmed=True,
                             expected=before['paused']['checkpoint']))
        self.assertEqual(self.status()['counts']['paused'], 1)
        self.change('scheduler', False)
        self.timer.processes.reset_mock()
        self.timer.processes.return_value = [('Sample', 123)]
        self.now = 180
        self.timer.poll()
        self.timer.processes.assert_not_called()
        peer = app.Studio(self.home, invoke=self.model)
        self.addCleanup(peer.stop)
        with self.assertRaisesRegex(ValueError, 'scheduler is off'):
            peer.request('schedule-tick', dict(confirmed=True))
        with self.assertRaisesRegex(ValueError, 'scheduler is off'):
            peer.request('schedule-fire', dict(confirmed=True, id='cron', expected=before['cron']['checkpoint']))
        self.assertFalse(list(self.studio.runs.glob('*.json')))
        self.change('scheduler', True)
        self.assertTrue(self.rows()['paused']['paused'])
        self.now = 195
        self.timer.poll()
        self.timer.dispatch.assert_not_called()
        self.now = 240
        self.timer.poll()
        self.timer.dispatch.assert_called_once()
        self.assertTrue(self.rows()['cron']['occurrence'])

    def test_revoked_between_admission_and_queue(self):
        self.enroll('cron')
        occurrence, step = self.timer._change('automatic', 'cron', None, 120)
        self.change('scheduler', False)
        self.timer._dispatch('cron', occurrence, step)
        self.now = 180
        self.change('scheduler', True)
        self.timer._dispatch('cron', occurrence, step)
        self.timer.dispatch.assert_not_called()
        self.assertEqual(self.studio.engine.peek(occurrence)['status'], 'ready')

    def client(self):
        worker = subprocess.Popen([sys.executable, '-B', 'cli.py', '--home', str(self.home), 'mcp'],
                                  cwd=Path(__file__).resolve().parent, env={'HOME': str(self.home)},
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        def close():
            if worker.poll() is None:
                worker.kill()
            worker.communicate(timeout=5)
        self.addCleanup(close)
        return worker

    def exchange(self, worker, frame):
        worker.stdin.write(frame)
        worker.stdin.flush()
        self.assertTrue(select.select([worker.stdout], [], [], 5)[0])
        return json.loads(worker.stdout.readline())

    def test_stdio_lease_revocation_and_exit(self):
        one, two = self.client(), self.client()
        self.assertFalse(self.status()['connected'])
        listing = request('tools/list', 1)
        for client in (one, two):
            self.assertTrue(self.exchange(client, listing)['result']['tools'])
        self.assertTrue(self.status()['connected'])
        two.kill()
        two.wait(timeout=5)
        self.assertTrue(self.status()['connected'])
        self.change('mcp', False)
        save = request('tools/call', 2, name='studio_save', arguments=dict(graph=examples.library()[0]))
        self.assertIn('off', self.exchange(one, save)['error']['message'])
        self.assertFalse(list(self.studio.library.glob('*.json')))
        three = self.client()
        self.assertIn('off', self.exchange(three, listing)['error']['message'])
        self.change('mcp', True)
        self.assertTrue(self.exchange(one, listing)['result']['tools'])
        self.assertEqual(one.communicate(timeout=5), (b'', b''))
        self.assertFalse(self.status()['connected'])

    def test_missing_or_invalid_settings_block_dispatch(self):
        self.enroll('cron')
        self.change('mcp', False)
        self.now = 120
        path = self.home / 'services.json'
        path.unlink()
        for invalid in (None, b'{}', b'{"scheduler":true}'):
            if invalid:
                path.write_bytes(invalid)
                path.chmod(0o600)
            with self.assertRaises(ValueError):
                self.timer.poll()
            self.assertIn('error', self.exchange(self.client(), request('tools/list', 1)))
        self.timer.dispatch.assert_not_called()

    @patch('trial_state.automatic_inference_blocked', return_value=False)
    def test_enabling_cannot_clear_a_model_hold(self, guard):
        graph = examples.cycle('Example', [
            examples.node('title', 'Title', 'input', 0),
            examples.node('agent', 'Summary', 'agent', 1, out='object',
                          prompt='Summarize', fields=['summary'])], [('title', 'agent')])
        info = dict(configured=True, credits=False, reason='')
        with patch.object(self.studio, 'provider_info', return_value=info):
            self.enroll('model', graph=graph, grants=['inference'], callLimit=1)
        guard.return_value = True
        guard.reset_mock()
        with patch.object(self.studio, 'provider_info', side_effect=AssertionError('No provider probes')):
            self.assertEqual(self.change('scheduler', False)['counts']['models'], 1)
            self.now = 240
            self.change('scheduler', True)
            guard.assert_not_called()
            self.now = 300
            self.timer.poll()
        guard.assert_called_once()
        self.assertTrue(self.rows()['model']['paused'])
        self.assertFalse(self.rows()['model']['occurrence'])
        self.timer.dispatch.assert_not_called()

    def test_unobserved_completion_during_off_does_not_fire_downstream(self):
        self.enroll('first', automatic=False, rule=dict(type='manual'))
        self.enroll('next', rule=dict(type='upstream', id='first', revision=1))
        key, = self.studio.request('schedule-fire', dict(id='first', confirmed=True,
                                          expected=self.rows()['first']['checkpoint']))['admitted']
        self.change('scheduler', False)
        self.studio.engine.advance(key)
        self.now = 240
        self.change('scheduler', True)
        self.now = 255
        self.timer.poll()
        self.assertFalse(self.rows()['next']['occurrence'])
        self.timer.dispatch.assert_called_once()

    def test_observation_has_no_workspace_writes_and_a_stale_file_is_idle(self):
        self.enroll('event', rule=dict(type='process_starts', match='Sample'))
        self.timer.processes.reset_mock()
        self.change('mcp', False)
        self.change('mcp', True)
        (self.home / 'mcp.clients').touch(mode=0o600)
        def snapshot():
            return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.home.rglob('*') if p.is_file()}
        before = snapshot()
        first = self.status()
        self.assertFalse(first['connected'])
        self.assertEqual(first, self.status())
        self.assertEqual(before, snapshot())
        self.timer.processes.assert_not_called()

    def test_schedule_review_failure_does_not_prevent_turning_off(self):
        self.enroll('cron')
        self.timer.path.write_bytes(b'{}')
        self.assertIsNone(self.status()['counts'])
        self.assertFalse(self.change('scheduler', False)['scheduler'])
        with self.assertRaisesRegex(ValueError, 'schedule journal'):
            self.change('scheduler', True)
        self.timer.poll()
        self.timer.dispatch.assert_not_called()

    def test_invalid_connection_evidence_does_not_undo_a_successful_tool(self):
        marker = self.home / 'mcp.clients'
        marker.touch(mode=0o600)
        marker.chmod(0o644)
        self.assertIsNone(self.status()['connected'])
        save = request('tools/call', 2, name='studio_save', arguments=dict(graph=examples.library()[0]))
        reply = self.exchange(self.client(), save)
        self.assertFalse(reply['result']['isError'])
        self.assertEqual(len(list(self.studio.library.glob('*.json'))), 1)
        self.assertFalse(self.change('mcp', False)['mcp'])
