"""Drive saved nested runs through Studio requests without an inference provider."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import app
import bridge
import graph
import packet
from examples import cycle, node


def workflow():
    child = cycle('Prepare', [
        node('raw', 'Raw', 'input', 0),
        node('trim', 'Trim', 'script', 1, op='trim', arg=''),
        node('review', 'Review', 'human', 2, prompt='Accept this text?'),
    ], [('raw', 'trim'), ('trim', 'review')])
    return cycle('Two reviews', [
        node('text', 'Text', 'input', 0),
        node('left', 'Left', 'cycle', 1, 60, pin=graph.digest(child)),
        node('right', 'Right', 'cycle', 1, 300, pin=graph.digest(child)),
        node('pair', 'Join', 'script', 2, out='object', op='collect', arg=''),
    ], [('text', 'left'), ('text', 'right'), ('left', 'pair'), ('right', 'pair')], [child])


class InteractiveRun(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.host = self.open_host()
        pin = self.host.request('save', dict(graph=workflow()))['digest']
        saved, = self.host.saved_graphs([])
        self.assertEqual(graph.digest(saved), pin)
        self.request = dict(graph=saved, inputs=dict(text='  Amber  '), grants=[],
                            step=True, occurrence='a' * 32)
        self.key = self.host.request('start', self.request)['id']
        self.first = self.settled('paused')
        self.assertEqual(self.attempts(self.first), 1)

    def open_host(self):
        host = app.Studio(self.home, self.fail)
        self.addCleanup(host.stop)
        return host

    @staticmethod
    def attempts(view):
        return sum(s['attempts'] for s in view['states'].values())

    def read(self):
        return self.host.request('read', dict(id=self.key, display=True))

    def settled(self, status):
        with self.host.changed:
            self.assertTrue(self.host.changed.wait_for(lambda: not self.host.active, 10))
        view = self.read()
        self.assertNotIn('workerWarning', view)
        self.assertEqual(view['status'], status, view['events'])
        return view

    def action(self, command, **kwargs):
        return self.host.request('action', dict(id=self.key, command=command, **kwargs))

    def test_clients_require_checkpoint_for_step_and_resume(self):
        for index, actor in enumerate(('cli', 'mcp')):
            client = bridge.Session(self.home, actor=actor)
            self.addCleanup(client.close)
            for offset, command in enumerate(('step', 'resume')):
                with self.subTest(actor=actor, command=command):
                    request = dict(self.request, occurrence=str(2 * index + offset) * 32)
                    key = self.host.request('start', request)['id']
                    self.host.wait_for_work()
                    before = self.host.engine.peek(key)
                    self.assertEqual(before['status'], 'paused')
                    with self.assertRaises(ValueError):
                        client.call('action', dict(id=key, command=command))
                    self.assertEqual(self.host.engine.peek(key), before)

    def test_approvals_during_pause_do_not_resume_other_branches(self):
        paused = self.first
        for _ in range(6):
            self.action('step', expected=paused['events'][-1]['seq'])
            paused = self.settled('paused')
        self.assertFalse(any(t.get('eligible') == 'ready' for t in paused['trace'].values()))
        for gate in ('left/review', 'right/review'):
            self.action('approve', node=gate, token=paused['states'][gate]['token'])
            current = self.settled('paused')
            self.assertEqual(self.attempts(current), self.attempts(paused))
        self.action('resume', expected=current['events'][-1]['seq'])
        self.assertEqual(self.settled('completed')['states']['pair']['output'],
                         dict(left='Amber', right='Amber'))

    def test_two_windows_step_same_checkpoint_and_approve_separate_instances(self):
        second = self.open_host()
        self.assertEqual(second.request('start', self.request), dict(id=self.key, created=False))
        seq = self.first['events'][-1]['seq']
        barrier = threading.Barrier(2, timeout=5)

        def step(host):
            barrier.wait()
            try:
                host.request('action', dict(id=self.key, command='step', expected=seq))
            except ValueError as exc:
                return str(exc)
            return ''

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(step, [self.host, second]))
        self.assertEqual(results.count(''), 1, results)
        second.wait_for_work()
        view = self.settled('paused')
        self.assertEqual(self.attempts(view), 2)
        with self.assertRaisesRegex(ValueError, 'checkpoint changed'):
            self.action('step', expected=seq)
        self.assertEqual(self.read(), view)
        self.action('resume', expected=view['events'][-1]['seq'])
        view = self.settled('waiting')
        left, right = 'left/review', 'right/review'
        for name in (left, right):
            self.assertEqual(view['states'][name]['status'], 'waiting')
            self.assertEqual(view['states'][name]['candidate'], 'Amber')
        token = view['states'][left]['token']
        with self.assertRaises(ValueError):
            self.action('approve', node=right, token=token)
        self.assertEqual(self.read(), view)
        self.action('approve', node=left, token=token)
        partial = self.settled('waiting')
        self.assertEqual(partial['states']['left']['output'], 'Amber')
        self.assertEqual(partial['states'][right], view['states'][right])
        self.assertEqual(partial['states']['pair']['attempts'], 0)
        self.action('approve', node=right, token=view['states'][right]['token'])
        final = self.settled('completed')
        self.assertEqual(final['states']['pair']['output'], dict(left='Amber', right='Amber'))
        self.assertTrue(all(s['attempts'] == 1 for s in final['states'].values()))
        proof = packet.evidence(self.host.engine.peek(self.key))
        packet.verify(proof, packet.sha(proof))

    def test_pause_while_parallel_steps_drain_then_stop_with_gate_open(self):
        ready, release = threading.Event(), threading.Event()
        both = threading.Barrier(2, action=ready.set, timeout=5)
        compute = graph.compute

        def checkpoint(node, values):
            if node['id'] == 'trim':
                both.wait()
                self.assertTrue(release.wait(10))
            return compute(node, values)

        with patch.object(graph, 'compute', checkpoint):
            try:
                self.action('resume', expected=self.first['events'][-1]['seq'])
                self.assertTrue(ready.wait(6))
                self.action('pause')
                draining = self.read()
                self.assertEqual(draining['status'], 'paused')
                with self.assertRaises(ValueError):
                    self.action('step', expected=draining['events'][-1]['seq'])
            finally:
                release.set()
            paused = self.settled('paused')
        for branch in ('left', 'right'):
            self.assertEqual(paused['states'][branch + '/trim']['output'], 'Amber')
            self.assertEqual(paused['states'][branch + '/review']['attempts'], 0)
        self.action('step', expected=paused['events'][-1]['seq'])
        view = self.settled('paused')
        self.assertEqual(self.attempts(view), self.attempts(paused) + 1)
        gate, = [k for k, s in view['states'].items() if s['status'] == 'waiting']
        self.action('cancel')
        stopped = self.settled('cancelled')
        self.assertNotIn('token', stopped['states'][gate])
        with self.assertRaises(ValueError):
            self.action('approve', node=gate, token=view['states'][gate]['token'])
        with self.assertRaises(ValueError):
            self.action('resume', expected=stopped['events'][-1]['seq'])
        self.assertEqual(self.read(), stopped)


if __name__ == '__main__':
    unittest.main()
