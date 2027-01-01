"""Authenticated shortcut routing with disposable files and no dispatch threads."""
from copy import deepcopy
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import app
import graph
import one_use
from examples import cycle, node


class DashboardStart(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.provider = Mock(side_effect=AssertionError('Unexpected provider call'))
        self.host = app.Studio(self.home, self.provider)
        self.addCleanup(self.host.stop)
        self.host.schedule = Mock()
        self.local = cycle('Only this version', [
            node('text', 'Input', 'input', 0),
            node('clean', 'Clean', 'script', 1, op='trim', arg='')], [('text', 'clean')])
        self.pin = self.host.save_graph(self.local)
        self.assertEqual(self.pin, graph.digest(self.local))

    def tearDown(self):
        self.provider.assert_not_called()

    def ask(self, op, **data):
        return self.host.request(op, data, local_log=True)

    def change(self, action, pin):
        revision = self.ask('dashboard-read')['revision']
        return self.ask('dashboard-change', action=action, pin=pin, revision=revision)

    def start_data(self, agent=False):
        pin = self.host.save_graph(one_use._definition()) if agent else self.pin
        ref = dict(pin=pin, revision=self.change('pin', pin)['revision'])
        view = self.ask('dashboard-review', **ref)
        self.assertEqual(graph.digest(view['graph']), pin)
        data = dict(graph=view['graph'], dashboard=ref, occurrence='a'*32,
                    inputs={'text':'  Mint  '}, grants=[])
        if agent:
            data.update(grants=['inference'], inputs={'note':'Mint Sage Basil'}, callLimit=1)
        return data

    def delete(self, pin):
        ref = dict(selected=pin, pins=[pin])
        ticket = self.ask('graph-delete-preview', **ref)['ticket']
        self.ask('graph-delete', **ref, ticket=ticket, allListed=False, confirmed=True)

    def no_start(self):
        self.assertFalse(list(self.host.runs.glob('*.json')))
        self.host.schedule.assert_not_called()
        self.assertFalse(self.host.turns.rows())

    def test_local_only(self):
        data = self.start_data()
        ref = data['dashboard']
        for op, payload in [('dashboard-read', {}), ('dashboard-review', ref),
                            ('dashboard-change', dict(ref, action='remove')),
                            ('start', data), ('start', dict(data, whenBusy='queue'))]:
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, 'Studio'):
                self.host.request(op, payload)
        for key in (None, '', 'invalid', 123):
            payload = dict(data, occurrence=key)
            if key is None:
                del payload['occurrence']
            for queued in (False, True):
                if queued:
                    payload['whenBusy'] = 'queue'
                with self.subTest(key=key, queued=queued), self.assertRaises(ValueError):
                    self.ask('start', **payload)
        self.assertEqual(self.ask('dashboard-read')['pins'], [self.pin])
        self.no_start()

    def test_view_only(self):
        self.assertEqual(self.ask('dashboard-read')['pins'], [])
        self.assertFalse((self.home/'dashboard.json').exists())
        data = self.start_data()
        before = (self.home/'dashboard.json').read_bytes()
        view = self.ask('dashboard-review', **data['dashboard'])
        self.assertEqual(view, dict(data['dashboard'], graph=self.local))
        view['graph']['name'] = 'Caller mutation'
        self.assertEqual(self.ask('dashboard-review', **data['dashboard'])['graph'], self.local)
        self.assertEqual((self.home/'dashboard.json').read_bytes(), before)
        self.no_start()

    def test_replaced_graph_and_permissions(self):
        data = self.start_data(agent=True)
        changed = deepcopy(data['graph'])
        changed['nodes'][-1]['config']['prompt'] = 'Different request'
        for change in (dict(graph=changed), dict(grants=[]), dict(grants=['inference','usageCredits']),
                       dict(dashboard=dict(data['dashboard'], grants=['inference']))):
            with self.subTest(keys=list(change)), self.assertRaises(ValueError):
                self.ask('start', **dict(data, **change))
        self.no_start()

    def test_repin_invalidates_review(self):
        data = self.start_data()
        self.change('remove', self.pin)
        new = self.change('pin', self.pin)
        self.assertNotEqual(data['dashboard']['revision'], new['revision'])
        self.refuse(data)

    def test_deleted_version(self):
        data = self.start_data()
        self.delete(self.pin)
        self.refuse(data)

    def refuse(self, data):
        with self.assertRaises(ValueError):
            self.ask('dashboard-review', **data['dashboard'])
        for payload in (data, dict(data, whenBusy='queue')):
            with self.assertRaises(ValueError):
                self.ask('start', **payload)
        self.no_start()

    def test_lost_reply_after_removal_and_deletion(self):
        data = dict(self.start_data(), whenBusy='queue')
        rid = data['occurrence']
        self.assertEqual(self.ask('start', **data), dict(id=rid, created=True))
        path = self.host.engine._path(rid)
        before = path.read_bytes()
        run = self.host.engine.peek(rid)
        self.assertEqual((run['graph'],run['inputs'],run['grants']), (self.local,data['inputs'],[]))
        self.change('remove', self.pin)
        for deleted in (False,True):
            if deleted:
                self.delete(self.pin)
            self.assertEqual(self.ask('start', **data), dict(id=rid, created=False))
            for change in (dict(occurrence='b'*32), dict(inputs={'text':'Other'})):
                with self.assertRaises(ValueError):
                    self.ask('start', **dict(data, **change))
        self.assertEqual(before, path.read_bytes())
        self.host.schedule.assert_called_once()
        self.assertEqual(list(self.host.runs.glob('*.json')), [path])

    def defer(self, data):
        # Simulate contention in this disposable window. Never start a worker.
        turns = self.host.turns
        submit = turns.submit
        def check_submission(*args, **kwargs):
            # A direct Start on another thread must not slip between lookup and submission.
            slipped = []
            def concurrent_start():
                if self.host.mutex.acquire(blocking=False):
                    self.host.mutex.release()
                    slipped.append(True)
            contender = threading.Thread(target=concurrent_start)
            contender.start()
            contender.join()
            self.assertFalse(slipped)
            return submit(*args, **kwargs)
        with patch.object(turns, 'owner', object()), patch.object(turns, 'worker', object()), \
                patch.object(turns, 'submit', check_submission):
            result = self.ask('start', **dict(data, whenBusy='queue'))
        self.assertTrue(result['queued'])
        self.assertFalse(self.host.engine._path(result['id']).exists())
        self.host.schedule.assert_not_called()
        entry, = turns.pending
        turns.pending.clear()
        self.assertIs(turns.jobs.pop(result['id']), entry)
        return entry

    def test_deferred_exact_grants(self):
        data = self.start_data(agent=True)
        entry = self.defer(data)
        self.assertEqual(entry.payload, data)
        data['grants'].append('usageCredits')
        data['inputs']['note'] = 'Other'
        with patch.object(self.host, 'model_ready', return_value=True):
            self.host.turns._dispatch(entry)
        run = self.host.engine.peek(data['occurrence'])
        self.assertEqual(run['grants'], ['inference'])
        self.assertEqual(run['inputs'], dict(note='Mint Sage Basil'))
        self.assertEqual(run['callBudget']['maximum'], 1)
        self.assertEqual(run['digest'], data['dashboard']['pin'])
        self.host.schedule.assert_called_once()

    def test_deferred_removal(self):
        data = self.start_data(agent=True)
        entry = self.defer(data)
        self.change('remove', data['dashboard']['pin'])
        with patch.object(self.host, 'model_ready', return_value=True), self.assertRaisesRegex(ValueError, 'changed'):
            self.host.turns._dispatch(entry)
        self.no_start()

    def test_deferred_deletion(self):
        data = self.start_data(agent=True)
        entry = self.defer(data)
        self.delete(data['dashboard']['pin'])
        with patch.object(self.host, 'model_ready', return_value=True), self.assertRaisesRegex(ValueError, 'saved Cycle'):
            self.host.turns._dispatch(entry)
        self.no_start()

    def test_lost_reply_while_busy(self):
        data = dict(self.start_data(agent=True), whenBusy='queue')
        rid = data['occurrence']
        self.assertEqual(self.ask('start', **data), dict(id=rid, created=True))
        self.change('remove', data['dashboard']['pin'])
        turns = self.host.turns
        with patch.object(turns, 'owner', object()), patch.object(turns, 'worker', object()):
            duplicate = self.ask('start', **data)
        self.assertEqual(duplicate, dict(id=rid, created=False))
        self.assertFalse(turns.rows())
        self.host.schedule.assert_called_once()

    def test_deferred_permission_change(self):
        data = self.start_data(agent=True)
        entry = self.defer(data)
        policy = dict(self.host.provider_info(), credits=True)
        with patch.object(self.host, 'provider_info', return_value=policy), self.assertRaises(ValueError):
            self.host.turns._dispatch(entry)
        self.no_start()
