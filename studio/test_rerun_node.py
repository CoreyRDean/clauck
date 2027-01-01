import hashlib
import tempfile
import unittest
from unittest.mock import Mock, patch

import engine
import examples
import graph
import packet
from rerun_node import origin, preview, stage


class RerunTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.invoke = Mock(side_effect=AssertionError('offline only'))
        self.addCleanup(self.invoke.assert_not_called)
        self.e = engine.Engine(root.name, self.invoke)
        self.child = 'f' * 32

    def title(self):
        rid = self.e.create(examples.library()[0], {'title': ' Moon '}, [])
        self.assertEqual(self.e.advance(rid)['status'], 'completed')
        return rid

    def files(self, rid):
        return {p.name: p.read_bytes() for p in self.e.root.glob(rid + '.*')}

    def test_join_reuses_sibling_and_cycle_without_recomputing_either(self):
        rid = self.title()
        before = self.files(rid)
        with patch.object(graph, 'compute', wraps=graph.compute) as compute:
            p = preview(self.e, rid, 'headline')
            self.assertEqual(p['inputs'], {'saved1': 'Moon', 'saved2': 4})
            self.assertEqual([r['source'] for r in p['recorded'].values()], ['clean', 'length'])
            args = (rid, 'headline', self.child, graph.digest(p))
            self.assertEqual(stage(self.e, *args), (self.child, True))
            self.e = engine.Engine(self.e.root, self.invoke)
            self.assertEqual(origin(self.e, self.child), p)
            self.assertEqual(self.e.peek(self.child)['status'], 'ready')
            self.assertFalse(compute.called)
            done = self.e.advance(self.child)
            self.assertEqual(done['states']['card']['output'], 'MOON · Source length 4')
            started = {e['node'] for e in done['events'] if e['event'] == 'started'}
            self.assertEqual(started, {'saved1', 'saved2', 'headline', 'card'})
            after = self.files(self.child)
            self.assertEqual(stage(self.e, *args), (self.child, False))
            self.assertEqual(after, self.files(self.child))
            self.assertEqual([c.args[0]['id'] for c in compute.call_args_list], ['headline', 'card'])
        self.assertEqual(self.files(rid), before)
        data = packet.evidence(done)
        self.assertEqual(set(packet.verify(data, packet.sha(data))), {'graph.json', 'journal.json'})

    def test_fork_display_during_checkpoint_write(self):
        import app
        import rerun_node
        rid = self.title()
        before = self.files(rid)
        plan = preview(self.e, rid, 'card')
        stage(self.e, rid, 'card', self.child, graph.digest(plan))
        service = object.__new__(app.Studio)
        service.engine, service.errors, service.delivery = self.e, {}, Mock(root=self.e.root)
        read = lambda **kw: service.request('read', dict(id=self.child, display=True, **kw), local_log=True)
        compute = graph.compute
        observations = []

        def while_running(node, values):
            # Hold the writer lock only between the display peek and the origin recheck.
            def busy(runtime, key):
                with engine._lock(runtime._path(key).with_suffix('.lock')):
                    return origin(runtime, key)

            with patch.object(rerun_node, 'origin', busy):
                pending = read()
            observations.append((pending, read(since=pending['frame'])))
            return compute(node, values)

        with patch.object(graph, 'compute', while_running):
            self.assertEqual(self.e.advance(self.child)['status'], 'completed')
        (pending, refreshed), = observations
        self.assertEqual(pending['status'], 'running')
        self.assertNotIn('forkWarning', pending)
        self.assertNotIn('forkParent', pending)
        self.assertTrue(pending['forkPending'])
        self.assertEqual(refreshed['forkParent'], dict(id=rid, node='card'))
        self.assertEqual(read()['forkParent'], refreshed['forkParent'])
        self.assertEqual(self.files(rid), before)

    def test_template_change_requires_new_approval(self):
        rid = self.e.create(examples.library_welcome(), {'name': 'River Library'}, [])
        prior = self.e.advance(rid)['states']['review']['token']
        with self.assertRaisesRegex(ValueError, 'completed'):
            preview(self.e, rid, 'welcome')
        self.e.action(rid, 'approve', 'review', prior)
        self.e.advance(rid)
        before = self.files(rid)
        with self.assertRaisesRegex(ValueError, 'earlier decisions'):
            preview(self.e, rid, 'final')
        edit = dict(template='Hello {check}!')
        p = preview(self.e, rid, 'welcome', **edit)
        self.assertEqual(p['decisions'], ['review'])
        args = (self.e, rid, 'welcome', self.child, graph.digest(p))
        with self.assertRaisesRegex(ValueError, 'Preview changed'):
            stage(*args)
        self.assertFalse(self.files(self.child))
        stage(*args, **edit)
        self.assertEqual(origin(self.e, self.child), p)
        wait = self.e.advance(self.child)
        self.assertEqual(wait['status'], 'waiting')
        self.assertEqual(wait['states']['review']['candidate'], 'Hello River Library!')
        self.assertEqual(wait['states']['final']['attempts'], 0)
        with self.assertRaisesRegex(ValueError, 'stale gate token'):
            self.e.action(self.child, 'approve', 'review', prior)
        self.e.action(self.child, 'approve', 'review', wait['states']['review']['token'])
        done = self.e.advance(self.child)
        self.assertEqual(done['states']['final']['output'], '✓ Hello River Library!')
        packet.evidence(done)
        self.assertEqual(before, self.files(rid))

    def test_stale_frame_and_conflicting_occurrence(self):
        rid = self.title()
        p = preview(self.e, rid, 'headline')
        other = self.title()
        with self.assertRaisesRegex(ValueError, 'Preview changed'):
            stage(self.e, other, 'headline', self.child, graph.digest(p))
        self.assertFalse(self.files(self.child))
        before = self.files(other)
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            stage(self.e, rid, 'headline', other, graph.digest(p))
        self.assertEqual(before, self.files(other))

    def test_pending_untracked_and_changed_sources_are_never_repaired(self):
        rid = self.title()
        pin = graph.digest(preview(self.e, rid, 'card'))
        path = self.e._path(rid)
        head = path.with_suffix('.head')
        pending = head.read_bytes()[:64] + bytes(32)
        head.write_bytes(pending + hashlib.sha256(pending).digest())
        for fault in ('pending', 'untracked', 'changed'):
            with self.subTest(fault=fault):
                if fault == 'untracked':
                    head.unlink()
                    path.with_suffix('.lock').write_bytes(b'')
                if fault == 'changed':
                    path.write_bytes(path.read_bytes().replace(b'Moon', b'Mars'))
                before = self.files(rid)
                with self.assertRaises(ValueError):
                    stage(self.e, rid, 'card', self.child, pin)
                self.assertEqual(before, self.files(rid))
                self.assertFalse(self.files(self.child))

    def test_refuse_conditions_nested_targets_and_inference(self):
        rid = self.title()
        for key in ('title', 'clean', 'clean/trim'):
            with self.assertRaises(ValueError):
                preview(self.e, rid, key)
        _, route, model = examples.library()[:3]
        rid = self.e.create(route, {'ready': False}, [])
        self.assertEqual(self.e.advance(rid)['status'], 'completed')
        with self.assertRaisesRegex(ValueError, 'Conditional'):
            preview(self.e, rid, 'defer')
        rid = self.e.create(model, {'note': 'buds'}, ['inference'])
        with self.assertRaisesRegex(ValueError, 'local operations'):
            preview(self.e, rid, 'season')

    def test_a_copied_label_cannot_verify_altered_inputs(self):
        p = preview(self.e, self.title(), 'card')
        altered = dict(p['inputs'], saved1='OTHER')
        child = self.e.create(p['graph'], altered, [], call_limit=0)
        with self.assertRaisesRegex(ValueError, 'no longer matches'):
            origin(self.e, child)

    def test_shared_boundary_input_keeps_both_ports_and_avoids_id_collision(self):
        node = examples.node
        g = examples.cycle('Two views', [
            node('saved1', 'Title', 'input', 0),
            node('title', 'Capitalize', 'script', 1, op='upper', arg=''),
            node('both', 'Compare', 'script', 2, op='template', arg='{new} / {old}')],
            [('saved1', 'title'), ('title', 'both', 'new'), ('saved1', 'both', 'old')])
        rid = self.e.create(g, {'saved1': 'Moon'}, [])
        self.e.advance(rid)
        p = preview(self.e, rid, 'title')
        self.assertEqual(p['inputs'], {'saved2': 'Moon'})
        stage(self.e, rid, 'title', self.child, graph.digest(p))
        child = self.e.advance(self.child)
        self.assertEqual(child['states']['both']['output'], 'MOON / Moon')

    def test_cancelled_child_is_not_restarted_by_repeated_request(self):
        rid = self.title()
        p = preview(self.e, rid, 'headline')
        args = (self.e, rid, 'headline', self.child, graph.digest(p))
        stage(*args)
        self.e.action(self.child, 'cancel')
        cancelled = self.files(self.child)
        self.assertEqual(stage(*args), (self.child, False))
        self.assertEqual(self.files(self.child), cancelled)
        self.assertEqual(self.e.peek(self.child)['status'], 'cancelled')
        self.assertEqual(self.e.peek(rid)['status'], 'completed')

    def test_http_inspector_only_rechecks_checkpoint_and_never_schedules(self):
        from threading import RLock
        import app
        rid = self.title()
        before = self.files(rid)
        service = object.__new__(app.Studio)
        service.engine, service.mutex = self.e, RLock()
        service.errors, service.active, service.stopping = {}, {}, False
        service.delivery = Mock(root=self.e.root)
        service.schedule = Mock(side_effect=AssertionError('must wait for Continue'))
        from test_operator_log import OperatorLog
        http = OperatorLog()
        http.host = service
        read = lambda key: http.post('read', dict(id=key, display=True))
        source = read(rid)
        args = dict(id=rid, node='headline', checkpoint=source['forkCheckpoint'], template=None)
        with self.assertRaisesRegex(ValueError, 'local run inspector'):
            service.request('fork-preview', args)
        http.post('fork-preview', args, session='', expected=403)
        view = http.post('fork-preview', args)
        self.assertEqual([x['value'] for x in view['recorded']], ['"Moon"', '4'])
        save = dict(args, occurrence=self.child, preview=view['preview'])
        for change in (dict(grants=['inference']), dict(reference='a'*64), dict(inputs={}),
                       dict(preview='0'*64), dict(checkpoint='0'*64), dict(node='length')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                service.request('fork-stage', {**save, **change}, local_log=True)
        service.errors[rid] = 'worker failure'
        with self.assertRaises(ValueError):
            service.request('fork-stage', save, local_log=True)
        service.errors.clear()
        self.assertFalse(self.files(self.child))
        http.post('fork-stage', save, origin='null', expected=403)
        self.assertFalse(self.files(self.child))
        self.assertTrue(http.post('fork-stage', save)['created'])
        self.assertFalse(service.request('fork-stage', save, local_log=True)['created'])
        child = read(self.child)
        self.assertEqual(child['status'], 'ready')
        self.assertEqual(child['forkParent'], {'id': rid, 'node': 'headline'})
        self.assertEqual(child['grants'], [])
        self.assertNotIn('reference', child)
        for text in [rid, args['checkpoint'], 'Moon']:
            self.assertNotIn(text, graph.encode(child['graph']).decode())
        self.e._path(self.child).with_suffix('.fork').write_bytes(b'[]')
        self.assertIn('forkWarning', read(self.child))
        service.schedule.assert_not_called()
        self.assertEqual(before, self.files(rid))

    def test_uncertainty_qa_and_unresolved_attempt_history_block_fork(self):
        from rerun_node import _source
        rid = self.title()
        for mutation in [
                lambda r: r.update(grants=['usageCredits']),
                lambda r: r.update(reference='a'*64),
                lambda r: r['states']['clean'].update(provenance={}),
                lambda r: r['states']['headline'].update(reviews=[]),
                lambda r: r['events'][1].update(status='uncertain'),
                lambda r: r['events'][1].update(event='inference'),
                lambda r: r['events'][1].update(event='report'),
                lambda r: r['events'].pop(1)]:
            run = self.e.peek(rid)
            mutation(run)
            with self.assertRaises(ValueError):
                _source(run, 'headline')

    def test_prepared_link_recovers_but_pending_child_is_never_repaired(self):
        rid = self.title()
        p = preview(self.e, rid, 'card')
        args = (self.e, rid, 'card', self.child, graph.digest(p))
        with patch.object(self.e, 'create_once', side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                stage(*args)
        self.assertFalse(self.e._path(self.child).exists())
        self.assertEqual(stage(*args), (self.child, True))
        head = self.e._path(self.child).with_suffix('.head')
        pending = head.read_bytes()[:64] + bytes(32)
        head.write_bytes(pending + hashlib.sha256(pending).digest())
        before = self.files(self.child)
        with self.assertRaises(ValueError):
            stage(*args)
        self.assertEqual(before, self.files(self.child))

    def test_orphan_files_and_source_id_are_preserved(self):
        rid = self.title()
        p = preview(self.e, rid, 'card')
        before = self.files(rid)
        with self.assertRaises(ValueError):
            stage(self.e, rid, 'card', rid, graph.digest(p))
        for name, suffix in zip('0123', ['.head', '.worker', '.lock', '.fork']):
            child = name * 32
            self.e._path(child).with_suffix(suffix).write_bytes(b'original')
            untouched = self.files(child)
            with self.assertRaises(ValueError):
                stage(self.e, rid, 'card', child, graph.digest(p))
            self.assertEqual(untouched, self.files(child))
        self.assertEqual(before, self.files(rid))
