"""Negative contracts for the provider, package and local file boundaries."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import app
import builder
import codex_adapter as adapter
import engine
import examples
import graph
import intake
import legacy
import packet


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.sentinel = 'Synthetic private text'

    def test_metadata_never_sent(self):
        g = examples.library()[0]
        calls = []
        with self.assertRaises(ValueError):
            builder.propose(dict(g, unexpected=self.sentinel), 'Rename it', lambda *a: calls.append(a))
        self.assertFalse(calls)
        with self.assertRaises(ValueError):
            builder.local(g, '.')

    def test_provider_error_and_metadata(self):
        def fail(*args, **kwargs):
            raise RuntimeError(self.sentinel)
        service = engine.Engine(self.root, fail)
        g = examples.library()[2]
        key = service.create(g, {'note': 'Buds'}, ['inference'])
        r = service.advance(key)
        self.assertEqual(r['status'], 'uncertain')
        self.assertNotIn(self.sentinel, json.dumps(r))
        self.assertEqual(engine._provenance({'extra':self.sentinel, 'model':self.sentinel}), {})
        with self.assertRaises(ValueError):
            service.action(key,'retry','classify')

    def test_limited_work(self):
        service = engine.Engine(self.root, None)
        g = examples.library()[0]
        with self.assertRaises(ValueError):
            service.create(g, {'title':'x'*2_000_001}, [])
        self.assertEqual(list(self.root.iterdir()), [])
        template = examples.node('text','text','script',0, op='template',arg='{x}'*10000)
        with patch.object(graph, 'encode', wraps=graph.encode) as encode:
            with self.assertRaises(ValueError):
                graph.compute(template, {'x':[1]*20000})
            self.assertLessEqual(sum(isinstance(c.args[0], list) for c in encode.call_args_list), 2)
        with self.assertRaises(ValueError):
            packet.bundle({'manifest': {}})

    def test_symlinks(self):
        studio = app.Studio(self.root)
        self.addCleanup(studio.pool.shutdown)
        for folder in (studio.runs, studio.library):
            (folder/'broken.json').symlink_to(self.root/'absent')
        self.assertEqual(len(studio.bootstrap()['warnings']),2)
        fifo = self.root/'fifo'
        os.mkfifo(fifo)
        with self.assertRaises(ValueError):
            intake.capture(self.root, fifo, 'invalid')

    def test_capture_rechecks(self):
        a,b = self.root/'a.txt',self.root/'b.txt'
        a.write_text('first')
        b.write_text('second')
        orig = intake.sha
        def observe(data):
            if data == b'second':
                a.write_text('replaced')
            return orig(data)
        with patch.object(intake, 'sha', observe):
            with self.assertRaises(ValueError):
                intake.scan(self.root)

    def test_cli_privacy(self):
        src = self.root/'content'
        src.mkdir()
        job = src/'job.md'
        job.write_text('---\nsemantic_hooks:\n  - hook\n---\n'+self.sentinel)
        self.assertEqual(legacy.inspect_job(job.read_bytes())['triggers'], ['  - hook'])
        def run(name,*args):
            tool = Path(__file__).with_name(name+'.py')
            return subprocess.check_output([sys.executable,'-B',tool,*args],text=True)
        inventory = self.root/'inventory'
        pin = run('intake',src,inventory).strip()
        self.assertEqual(inventory.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(self.sentinel,run('intake',src,inventory,'--verify',pin))
        self.assertNotIn('original',json.loads(run('legacy',job)))

    def test_trial_reserve(self):
        import time
        rate = dict(limitId='codex',planType='pro',rateLimitReachedType=None,
                    credits=dict(hasCredits=True,unlimited=False,balance='12.5'),
                    spendControlReached=None, normalModelSlug=None, individualLimit=None,
                    primary=dict(usedPercent=25, windowDurationMins=10080, resetsAt=int(time.time())+800),
                    secondary=None)
        with self.assertRaises(adapter.AdapterError):
            adapter._allowance(rate,'pro')
        adapter._allowance(rate,'pro','12.5')
        with self.assertRaises(adapter.AdapterError):
            adapter._allowance(rate,'pro','12.6')
        rate['primary']['usedPercent']=26
        with self.assertRaises(adapter.AdapterError):
            adapter._allowance(rate,'pro','12.5')

    def test_raw_balance_cannot_dispatch(self):
        with patch.object(adapter, '_process') as start:
            with self.assertRaises(TypeError):
                adapter.invoke('hello', {}, personal_trial='10')
            with self.assertRaises(adapter.AdapterError):
                adapter._run(personal_trial='10')
            start.assert_not_called()

    def test_session_stops_on_drift(self):
        guard = adapter.GuardedTrial()
        def data(account, balance):
            return dict(accountId=account, rateLimits=dict(credits=dict(balance=balance)))
        guard.bind(data('a','2'))
        with self.assertRaises(adapter.AdapterError):
            guard.bind(data('b','2'))
        with self.assertRaises(adapter.AdapterError):
            guard.bind(data('a','1'))
        with patch.object(adapter,'_invoke',side_effect=adapter.AdapterError('timeout')) as provider:
            for _ in range(2):
                with self.assertRaises(adapter.AdapterError):
                    guard('input',{})
            provider.assert_called_once()

    def test_wide_joins(self):
        large = 'x' * 1_000_000
        for op in ('bundle', 'join', 'collect'):
            node = examples.node('end', 'Merge', 'script', 1, op=op, arg='')
            with self.assertRaisesRegex(ValueError, 'Combined inputs'):
                graph.compute(node, dict(a=large, b=large, c=large))

    def test_export_consent(self):
        path = self.root/'result.zip'
        tool = Path(__file__).with_name('packet.py')
        result = subprocess.run([sys.executable,'-B',tool,self.root/'unread','--output',path],
                                capture_output=True, text=True)
        self.assertIn('--confirm-private-full-journal', result.stderr)
        self.assertFalse(path.exists())
