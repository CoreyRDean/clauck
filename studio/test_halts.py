"""Barrier-controlled root journal tests. No provider, accounts, scripts or real schedules."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import app
import engine
from examples import node, cycle
import graph
import halts
import inspection
import packet
import portable
import rehearsal
import schedules


def stop(mode=None):
    config = dict(reason='Stop the entire run.')
    if mode is not None:
        config['mode'] = mode
    return node('stop', 'Stop', 'halt', 2, out='none', **config)


def conditional(mode=None):
    return cycle('Switch', [
        node('signal', 'Stop?', 'input', 0, out='boolean'),
        node('keep', 'Pass', 'script', 1, out='boolean', op='identity', arg=''),
        stop(mode)
    ], [('signal','stop','flag','true'), ('signal','keep')])


def repeated(mode, parallel=False, limit=2):
    child = conditional(mode)
    nodes = [node('seed', 'Stop?', 'input', 0, out='boolean'),
             node('passes', 'Passes', 'repeat', 1, out='boolean', pin=graph.digest(child), limit=limit)]
    wires = [('seed','passes')]
    if parallel:
        for key in ('active','queued'):
            nodes.append(node(key, key, 'agent', 1, out='object', prompt=key, fields=['line']))
            wires.append(('seed',key))
        nodes.append(node('later', 'Later', 'script', 2, op='field', arg='line'))
        wires.append(('active','later'))
    return cycle('Root', nodes, wires, [child])


class HaltTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.service = engine.Engine(self.home / 'runs', self.fail)

    def test_terminal_shape_default_skips_and_completed_evidence(self):
        g = conditional()
        self.assertEqual(graph.interface(g)[1], {'keep':'boolean'})
        self.assertEqual(inspection.summary(g)['halts'][0]['mode'], 'soft')
        for value in (True, False):
            inputs = dict(signal=value)
            run = self.service.advance(self.service.create(g, inputs, []))
            self.assertEqual(run['status'], 'halted' if value else 'completed')
            self.assertEqual(rehearsal.preview(g, inputs)['status'], run['status'])
            self.assertEqual(portable.run(g, inputs, ephemeral=True)[1]['status'], run['status'])
            if not value:
                self.assertEqual(run['states']['stop']['status'], 'skipped')
                packet.evidence(run)
                continue
            self.assertEqual(run['states']['keep']['attempts'], 0)
            self.assertNotIn('output', run['states']['stop'])
            self.assertEqual(self.service.advance(run['id']), run)
            with self.assertRaises(ValueError):
                self.service.action(run['id'], 'resume')
        for config in [dict(reason=' '), dict(reason='x'*401), dict(reason='why', mode='immediate'),
                       dict(reason='text', confirmed=True)]:
            bad = deepcopy(g)
            bad['nodes'][-1]['config'] = config
            with self.assertRaises(ValueError):
                graph.validate(bad)
        bad = deepcopy(g)
        bad['edges'].append({'from':'stop','to':'keep','port':'fake','type':'none','when':'always'})
        with self.assertRaisesRegex(ValueError, 'terminal'):
            graph.validate(bad)

    def test_permissions_repeat_visibility_and_no_false_inference(self):
        g = repeated('hard')
        self.assertEqual(graph.effects(g), ['haltParent'])
        self.assertEqual({h['node'] for h in inspection.summary(g)['halts']},
                         {'passes:1/stop', 'passes:2/stop'})
        with self.assertRaises(ValueError):
            self.service.create(g, {'seed':True}, [])
        with self.assertRaises(ValueError):
            portable.run(g, {'seed':True}, ephemeral=True)
        run = self.service.advance(self.service.create(g, {'seed':False}, ['haltParent']))
        self.assertEqual(run['status'], 'completed')
        packet.evidence(run)
        disabled = repeated('hard', limit=0)
        self.assertEqual(graph.effects(disabled), [])
        untouched = self.service.advance(self.service.create(disabled, {'seed':True}, []))
        self.assertEqual(untouched['status'], 'completed')
        packet.evidence(untouched)

    def parallel(self, mode, escalate=False, ignore=False):
        g = repeated(mode, parallel=True)
        entered, halted, release, signal = [threading.Event() for _ in range(4)]
        called = []
        def invoke(prompt, schema, cancel):
            called.append(prompt.splitlines()[0])
            entered.set()
            if not halted.wait(5):
                raise AssertionError('Halt never committed')
            if not ignore and (mode=='hard' or escalate):
                if escalate:
                    requested.wait(5)
                if cancel():
                    signal.set()
                release.wait(5)
                raise RuntimeError('External result unavailable')
            release.wait(5)
            return {'line':'finished'}, {'synthetic':True}
        requested = threading.Event()
        class Controlled(engine.Engine):
            def _execute(self, path, plan, key, snapshot, values):
                if key == 'passes:1/signal':
                    if not entered.wait(5):
                        raise AssertionError('No active worker')
                    super()._execute(path, plan, key, snapshot, values)
                    halted.set()
                    return
                if key == 'queued':
                    release.wait(5)
                super()._execute(path, plan, key, snapshot, values)
        runtime = Controlled(self.home/'runs', invoke)
        rid = runtime.create(g, {'seed':True}, ['haltParent','inference'], call_limit=2)
        with ThreadPoolExecutor(1) as pool:
            done = pool.submit(runtime.advance,rid)
            try:
                self.assertTrue(halted.wait(5))
                saved = runtime.peek(rid)
                h = saved['halt']
                self.assertEqual((h['mode'],h['node']), (mode,'passes:1/stop'))
                self.assertEqual(h['pending'], ['active'])
                self.assertEqual(h['unresolved'], ['active'])
                self.assertEqual(saved['events'][h['seq']-1]['reserved'], ['queued'])
                self.assertEqual(saved['callBudget']['used'], 1)
                self.assertEqual(saved['states']['queued']['attempts'], 0)
                self.assertEqual(saved['states']['passes:2/signal']['status'], 'cancelled')
                if escalate:
                    with self.assertRaises(ValueError):
                        runtime.action(rid,'halt-hard',expected=h['seq']-1)
                    for _ in range(2):
                        runtime.action(rid,'halt-hard',expected=h['seq'])
                    self.assertEqual(sum(e['event']=='halt-hard' for e in runtime.peek(rid)['events']), 1)
                    requested.set()
                if not ignore and (mode=='hard' or escalate):
                    self.assertTrue(signal.wait(5))
                # No signal or stop leaks to a separate occurrence.
                other = runtime.create(conditional(), {'signal':False}, [])
                self.assertEqual(runtime.advance(other)['status'], 'completed')
            finally:
                release.set()
                requested.set()
            result = done.result(timeout=5)
        self.assertEqual(called, ['active'])
        self.assertEqual(result['status'], 'halted')
        self.assertEqual(result['halt']['pending'], [])
        self.assertFalse(any(e['event'] in ('reserved','started','waiting','assessed')
                             for e in result['events'][h['seq']:]))
        self.assertEqual(runtime.advance(rid), result)
        self.assertEqual(result['states']['later']['attempts'], 0)
        return result

    def test_soft_keeps_active_result_and_blocks_queued_attempt(self):
        result = self.parallel('soft')
        self.assertEqual(result['states']['active']['output'], {'line':'finished'})
        self.assertEqual(result['halt']['unresolved'], [])

    def test_hard_signals_before_release_and_records_uncertainty(self):
        result = self.parallel('hard')
        self.assertEqual(result['halt']['acknowledged'], ['active'])
        self.assertEqual(result['halt']['unresolved'], ['active'])
        self.assertEqual(result['states']['active']['status'], 'uncertain')

    def test_hard_escalation_is_idempotent(self):
        self.assertEqual(self.parallel('soft', escalate=True)['halt']['mode'], 'hard')

    def test_uninterruptible_reply_is_late_evidence_only(self):
        result = self.parallel('hard', ignore=True)
        self.assertEqual(result['halt']['acknowledged'], [])
        self.assertEqual(result['states']['active']['lateResult'], {'line':'finished'})
        self.assertNotIn('output', result['states']['active'])

    def test_active_script_and_waiting_human_do_not_bypass_hard_halt(self):
        g = cycle('Actions', [
            node('seed', 'Value', 'input', 0),
            node('go', 'End', 'human', 1, prompt='End this run?'),
            node('other', 'Review', 'human', 1, prompt='Should not be accepted.'),
            node('code', 'Script', 'program', 1, language='bash', source='true',
                 stdin='@none', argv=[], timeout=2, maxBytes=100), stop('hard')
        ], [('seed','go'),('seed','other'),('seed','code'),('go','stop')])
        studio = app.Studio(self.home, self.fail)
        self.addCleanup(studio.stop)
        runtime = studio.engine
        rid = runtime.create(g, {'seed':'value'}, [])
        run = runtime.advance(rid)
        before = run['states']
        entered, release, observed = [threading.Event() for _ in range(3)]
        def script(node, values, cancelled):
            entered.set()
            release.wait(5)
            if cancelled():
                observed.set()
            raise ValueError('Script stopped')
        p = studio.request('program-preview', dict(id=rid, node='code', expected=len(run['events']),
                           token=before['code']['token']), local_log=True)
        data = {k:p[k] for k in ('id','node','expected','token','ticket','material')}
        with patch('local_script.invoke', side_effect=script) as call:
            studio.request('program-run', dict(data, confirmed=True), local_log=True)
            try:
                self.assertTrue(entered.wait(5))
                runtime.action(rid, 'approve', 'go', before['go']['token'])
                with self.assertRaises(ValueError):
                    runtime.action(rid, 'approve', 'other', before['other']['token'])
            finally:
                release.set()
            studio.wait_for_work()
            self.assertTrue(observed.is_set())
            self.assertEqual(call.call_count, 1)
        final = runtime.peek(rid)
        self.assertEqual(final['halt']['unresolved'], ['code'])
        self.assertEqual(final['halt']['pending'], [])
        self.assertNotIn('token', final['states']['other'])
        self.assertNotIn('output', final['states']['other'])
        with self.assertRaises(ValueError):
            studio.request('program-run', dict(data, confirmed=True), local_log=True)

    def test_abandoned_reservation_or_started_worker_has_distinct_recovery(self):
        g = repeated('hard', parallel=True)
        for phase in ('reserved', 'started', 'halted'):
            with self.subTest(phase=phase):
                runtime = self.service
                rid = runtime.create(g, {'seed':True}, graph.effects(g), call_limit=2)
                path = runtime._path(rid)
                plan = engine._Plan(g)
                with runtime._edit(path) as run:
                    runtime._schedule(run, plan, 4)
                    runtime._start(run, plan, 'seed')
                    engine._complete(run, 'seed', True)
                    runtime._schedule(run, plan, 4)
                    run['status'] = 'running'
                    if phase != 'reserved':
                        runtime._start(run, plan, 'active')
                    if phase == 'halted':
                        runtime._start(run, plan, 'passes:1/signal')
                        engine._complete(run, 'passes:1/signal', True)
                        halts.check(run, plan)
                reopened = engine.Engine(runtime.root, self.fail)
                stale = reopened.peek(rid, activity=True)
                self.assertIn('needsRecovery', stale)
                reopened.recover(rid, stale['needsRecovery'])
                saved = reopened.peek(rid, activity=True)
                self.assertNotIn('needsRecovery', saved)
                self.assertEqual(saved['callBudget']['used'], int(phase!='reserved'))
                self.assertEqual(saved['states']['queued']['attempts'], 0)
                if phase == 'reserved':
                    self.assertEqual(saved['states']['active']['status'], 'ready')
                    self.assertEqual(saved['status'], 'ready')
                elif phase == 'started':
                    self.assertEqual(saved['states']['active']['status'], 'uncertain')
                    self.assertEqual(saved['status'], 'uncertain')
                else:
                    self.assertEqual(saved['status'], 'halted')
                    self.assertEqual(saved['halt']['pending'], [])
                    self.assertEqual(saved['halt']['unresolved'], ['active'])
                    self.assertEqual(reopened.advance(rid), saved)

    def test_legacy_request_binding_stays_unchanged_except_for_halt(self):
        simple = cycle('Ordinary', [node('signal', 'A', 'input', 0, out='boolean')], [])
        for g in (simple, conditional()):
            inputs = {'signal': True}
            rid = self.service.create(g, inputs, [])
            run = self.service.peek(rid)
            legacy = graph.digest([g, inputs, [], False])
            self.assertEqual(legacy == run['events'][0]['request'], g is simple)
            if g is not simple:
                run['events'][0]['request'] = legacy
                with self.assertRaises(ValueError):
                    engine._binding(run)

    def test_future_occurrences_keep_distinct_root_stops_no_replay(self):
        now = [60]
        service = schedules.Schedules(self.home, self.service, clock=lambda:now[0], processes=lambda:[])
        config = dict(graph=repeated('soft'), id='switch', revision=1, step=False, inputs={'seed':True},
                      confirmed=True, grants=[], rule=dict(type='cron', cron='* * * * *', timezone='UTC'))
        with self.assertRaises(ValueError):
            service.request('scheduleEnroll', config)
        service.request('scheduleEnroll', dict(config, grants=['haltParent']))
        occurrences = set()
        for stamp in (120, 180):
            now[0] = stamp
            result = service.request('scheduleTick', {'confirmed':True})
            row = result['schedules'][0]
            self.assertEqual(row['status'], 'halted')
            self.assertFalse(row['running'])
            self.assertFalse(row['paused'])
            occurrences.add(row['occurrence'])
            self.assertEqual(service.request('scheduleTick', {'confirmed':True})['admitted'], [])
        self.assertEqual(len(occurrences), 2)

    def test_no_next_loop_pass_at_soft_boundary(self):
        g = cycle('Loop', [node('seed','Text','input',0),
            node('end','End','human',1,prompt='Stop?'), stop('soft'),
            node('repeat','Passes','loop',1,op='upper',arg='',limit=5,until='')],
            [('seed','end'),('seed','repeat'),('end','stop')])
        runtime = self.service
        rid = runtime.create(g, {'seed':'input'}, [])
        entered, release = threading.Event(), threading.Event()
        transform = graph.transform
        def wait(*args):
            entered.set()
            release.wait(4)
            return transform(*args)
        with patch.object(graph, 'transform', side_effect=wait) as execute:
            with ThreadPoolExecutor(1) as pool:
                done = pool.submit(runtime.advance, rid)
                try:
                    self.assertTrue(entered.wait(4))
                    for _ in range(100):
                        snapshot = runtime.peek(rid)
                        if snapshot['states']['end']['status'] == 'waiting':
                            break
                    runtime.action(rid, 'approve', 'end', snapshot['states']['end']['token'])
                finally:
                    release.set()
                run = done.result(timeout=4)
            self.assertEqual(execute.call_count, 1)
        self.assertEqual(run['status'], 'halted')
        self.assertEqual(run['halt']['pending'], [])
        self.assertEqual(run['halt']['unresolved'], [])
