"""Local window queue, Inbox and cross-run isolation. No provider, user home or network."""
import secrets
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import app
import codex_adapter
import examples
import graph
import one_use
import trial_state


def start(key=None, note='Seed'):
    return dict(graph=one_use._definition(), occurrence=key or secrets.token_hex(16),
                inputs={'note':note}, grants=['inference'], callLimit=1, whenBusy='queue')


def local():
    g = examples.cycle('Mint', [examples.node('text','Source','input',0),
                                examples.node('clean','Clean','script',1,op='trim',arg='')],
                       [('text','clean')])
    return dict(graph=g, occurrence=secrets.token_hex(16), inputs={'text':' Mint '},
                grants=[], whenBusy='queue')


class Guard(codex_adapter.GuardedTrial):
    def __init__(self):
        self._initialize(0)
        self.calls = []
        self.busy = threading.Event()
        self.release = threading.Event()

    def __call__(self, prompt, schema, cancel, **options):
        self.calls.append(prompt)
        self.busy.set()
        if not self.release.wait(10):
            raise ValueError('Fixture timeout')
        return {k:'Mint' for k in schema['properties']}, dict(simulated=True)


class Window(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        active = patch.object(trial_state, 'STORE', self.home)
        active.start()
        self.addCleanup(active.stop)
        self.route = Guard()
        self.host = app.Studio(self.home, self.route)
        self.addCleanup(self.host.stop)
        self.addCleanup(self.route.release.set)
        self.host.inbox.begin_notifications()

    def request(self, op, data=None):
        return self.host.request(op, data or {}, local_log=True)

    def wait(self, condition):
        with self.host.changed:
            self.assertTrue(self.host.changed.wait_for(condition, 6),
                            (self.host.active,self.host.errors,self.host.turns.rows()))

    def complete(self, key):
        self.wait(lambda: key not in self.host.active and not self.host.turns.for_run(key))
        item = self.host.engine.peek(key)
        self.assertEqual(item['status'], 'completed', (item['states'],self.host.errors))
        return item

    def test_local_steps_keep_moving_while_another_run_uses_the_guard(self):
        a, b, c = start(note='First'), start(note='Second'), local()
        rid = self.request('start',a)['id']
        self.assertTrue(self.route.busy.wait(3), self.host.errors)
        q = self.request('start', b)
        self.assertTrue(q['queued'])
        self.assertEqual(self.request('start', b), q)
        self.assertFalse(self.host.engine._path(q['id']).exists())
        with self.assertRaises(ValueError):
            self.request('start', dict(b, inputs={'note':'Different'}))
        b['inputs']['note'] = 'Substitution'
        self.complete(self.request('start',c)['id'])
        self.assertEqual(len(self.route.calls),1)
        self.assertEqual(len(self.request('inbox')['queue']), 1)
        self.route.release.set()
        self.complete(rid)
        self.assertEqual(self.complete(q['id'])['callBudget']['used'],1)
        self.assertEqual(len(self.route.calls),2)
        self.assertIn('Second', self.route.calls[1])

    def test_status_cannot_overlap_a_turn_or_claim_a_waiting_call(self):
        with self.host.turns.turn(probe=True) as admitted:
            self.assertTrue(admitted)
            self.assertEqual(self.request('status'), dict(available=False, reason='busy'))
            item = self.request('start', start())
            self.assertTrue(item['queued'])
            self.assertFalse(self.route.busy.is_set())
        self.route.release.set()
        self.complete(item['id'])
        self.assertEqual(len(self.route.calls), 1)

    def test_large_queue_can_be_confirmed_without_preemptive_authority(self):
        with self.host.turns.turn(probe=True), patch('run_queue.QUEUE_WARNING', 4):
            data = start()
            estimate = self.request('start', data)
            self.assertGreater(estimate['queueWarning'], 4)
            self.assertEqual(self.host.turns.rows(), [])
            self.assertEqual(self.request('start', dict(data, queueBytes=True)), estimate)
            self.assertEqual(self.request('start', dict(data, queueBytes=estimate['queueWarning']-1)), estimate)
            item = self.request('start', dict(data, queueBytes=estimate['queueWarning']))
            self.assertTrue(item['queued'])
            self.assertFalse(self.host.engine._path(item['id']).exists())
        self.route.release.set()
        self.complete(item['id'])
        self.assertEqual(len(self.route.calls), 1)

    def test_cancel_requires_the_exact_window_ticket(self):
        data = start()
        with self.host.turns.turn('builder'):
            with self.assertRaises(ValueError):
                self.host.request('start',data)
            q = self.request('start',data)
            item = {k:q[k] for k in ('id','ticket')}
            self.assertNotIn('queue',self.host.request('inbox',{}))
            for op in ('queue-inspect','queue-remove'):
                with self.assertRaises(ValueError):
                    self.host.request(op,item)
                with self.assertRaises(ValueError):
                    self.request(op,dict(item,ticket='b'*32))
            self.assertEqual(self.request('queue-inspect',item)['data']['inputs'],data['inputs'])
            self.assertTrue(self.request('queue-remove',item)['removed'])
        self.assertFalse(self.host.engine._path(q['id']).exists())
        self.assertFalse(self.host.turns.outstanding())
        self.assertFalse(self.route.calls)

    def test_route_and_checkpoint_cannot_change_under_queued_authority(self):
        data = start()
        with self.host.turns.turn('builder'):
            q = self.request('start',data)
            self.host.invoke = Guard()
        self.wait(lambda: not self.host.turns.outstanding())
        self.assertEqual(self.request('inbox')['queue'][0]['state'],'attention')
        self.assertFalse(self.host.engine._path(q['id']).exists())
        self.host.invoke = self.route
        saved = self.request('start',dict(start(),step=True))
        self.wait(lambda: not self.host.active)
        key = saved['id']
        before = self.host.engine.peek(key)
        self.assertEqual(before['status'],'paused')
        with self.host.turns.turn('builder'):
            self.request('action',dict(id=key,command='resume',whenBusy='queue'))
            self.host.engine.action(key,'cancel')
        self.wait(lambda: not self.host.turns.outstanding())
        self.assertEqual(self.host.turns.for_run(key)['state'],'attention')
        self.assertFalse(self.route.calls)

    def test_unread_is_per_checkpoint_and_survives_reopen(self):
        ids = [self.request('start',local())['id'] for _ in range(2)]
        originals = [self.complete(k) for k in ids]
        rows = self.request('inbox')['finished']
        self.assertEqual({r['id'] for r in rows if r['unread']}, set(ids))
        self.assertNotIn('finished',self.host.request('inbox',{}))
        ref = {k:rows[0][k] for k in ('id','ticket')}
        with self.assertRaises(ValueError):
            self.host.request('notice-read',ref)
        with self.assertRaises(ValueError):
            self.request('notice-read',dict(ref,id=rows[1]['id']))
        self.request('notice-read',ref)
        self.request('notice-read',ref)
        restored = app.Studio(self.home, self.route)
        self.addCleanup(restored.stop)
        restored.inbox.opened += 100
        restored.inbox.begin_notifications()
        notices = restored.request('inbox',{},local_log=True)['finished']
        self.assertEqual([x['id'] for x in notices if x['unread']], [rows[1]['id']])
        self.assertEqual([self.host.engine.peek(k) for k in ids], originals)

    def test_prior_results_are_available_without_a_badge_flood(self):
        self.complete(self.request('start',local())['id'])
        (self.home/'inbox-read'/'since').write_text(str(self.host.inbox.opened+10))
        self.assertFalse(self.request('inbox')['finished'][0]['unread'])

    def test_close_discards_pending_authority(self):
        with self.host.turns.turn('builder'):
            key = self.request('start',start())['id']
            self.host.stop()
        self.assertFalse(self.host.turns.rows())
        self.assertFalse(self.host.engine._path(key).exists())
        self.assertFalse(self.route.calls)


class Manual(unittest.TestCase):
    def test_exact_generation_window_still_checks_before_sending(self):
        import foreground_access
        import test_foreground_access
        f = test_foreground_access.ForegroundAccess()
        f.setUp()
        self.addCleanup(f.doCleanups)
        token = f.record()
        foreground_access.test_once(f.host,token)
        host = f.studio()
        host.foreground = True
        before = f.count()
        with host.turns.turn('another', token):
            q = host.request('start',start('e'*32),local_log=True)
            self.assertTrue(q['queued'])
            self.assertEqual(f.count(), before)
            self.assertFalse(host.engine._path(q['id']).exists())
        with host.changed:
            self.assertTrue(host.changed.wait_for(lambda: not host.active and not host.turns.outstanding(), 12))
        self.assertEqual(host.turns.rows(), [], host.errors)
        self.assertEqual(host.engine.peek(q['id'])['status'],'completed')
        self.assertEqual(f.count(), before+1)
        f.check_closed()
