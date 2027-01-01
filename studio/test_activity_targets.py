"""Check the private history against the actual bridge and saved workspace."""
import base64
import json
from pathlib import Path
import tempfile
import unittest

import activity
import activity_meta
import activity_store
import bridge
import examples
import graph


class ActivityTargets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.session = bridge.Session(self.root, actor='mcp')
        self.addCleanup(self.session.close)
        self.call = self.session.call

    def history(self):
        view = activity.snapshot(self.root)
        self.assertFalse(view['partial'])
        self.assertFalse(view['truncated'])
        self.assertNotIn('PrivateMarker', json.dumps(view))
        return view['events']

    def test_saved_graph_targets_open_the_exact_version(self):
        original = dict(examples.library()[0], name='PrivateMarker Original')
        self.call('save', dict(graph=original))
        copy = self.call('copy-graph', dict(graph=original, name='PrivateMarker Copy', version='1.0.0'))
        args = dict(graph=original, selected=['headline', 'length'], name='PrivateMarker Branch')
        preview = self.call('extract-preview', args)
        with self.assertRaises(ValueError):
            self.call('extract-save', dict(args, preview='0' * 64))
        branch = self.call('extract-save', dict(args, preview=preview['preview']))
        child = branch['graph']['packages'][branch['pin']]
        successor = dict(child, version='1.0.1')
        self.call('version-save', dict(previous=child, graph=successor))
        source = base64.b64encode(b'---\nname: PrivateMarker Import\n---\nPrivateMarker body').decode()
        plan = self.call('legacy-preview', dict(source=source))
        choices = dict(sha256=plan['sha256'], name=plan['name'], inputs=['Observation'],
                       prompt=plan['body'], fields=['summary'], accepted=[r['id'] for r in plan['review']])
        imported = self.call('legacy-create', dict(source=source, choices=choices))
        expected = {'save': original, 'copy-graph': copy['graph'], 'extract-save': child,
                    'version-save': successor, 'legacy-create': imported['graph']}
        history = self.history()
        failed, = [e for e in history if e['status'] == 'failed']
        self.assertEqual(failed['operation'], 'extract-save')
        self.assertNotIn('pin', failed)
        for op, cycle in expected.items():
            with self.subTest(operation=op):
                row, = [e for e in history if e['operation'] == op and e['status'] == 'succeeded']
                self.assertEqual(row['pin'], graph.digest(cycle))
                self.assertEqual(self.call('graph-read', {'pin': row['pin']})['graph'], cycle)
        self.assertNotIn(plan['sha256'], json.dumps(history))

    def test_handoff_target_and_private_token(self):
        cycle = examples.cycle('PrivateMarker', [
            examples.node('title', 'Title', 'input', 0),
            examples.node('review', 'Review', 'human', 1, prompt='PrivateMarker prompt')
        ], [('title', 'review')])
        self.call('start', dict(graph=cycle, occurrence='1' * 32, inputs={'title': 'PrivateMarker'}, grants=[]))
        self.session.studio.wait_for_work()
        item, = self.call('inbox', {})['items']
        args = dict(id=item['id'], node=item['node'], token=item['token'],
                    command='approve', note='PrivateMarker note')
        with self.assertRaises(ValueError):
            self.call('handoff-submit', dict(args, id=item['token']))
        receipt = self.call('handoff-submit', args)['receipt']
        opened = self.call('handoff-open', dict(receipt=receipt))
        self.assertEqual(opened['status'], 'pending')
        self.assertEqual(opened['arguments'], args)
        rows = [e for e in self.history() if e['operation'].startswith('handoff-')]
        self.assertCountEqual([(e['operation'], e['status'], e.get('run_id')) for e in rows], [
            ('handoff-submit', 'failed', None), ('handoff-submit', 'succeeded', item['id']),
            ('handoff-open', 'succeeded', item['id'])])
        raw = json.dumps(activity_store.recent(self.root))
        for private in (receipt, item['token'], 'PrivateMarker', 'approve'):
            self.assertNotIn(private, raw)

    def test_catalog_review_targets_the_graph(self):
        result = self.call('catalog-review', dict(name='handoff', version='1.0.0'))
        row, = self.history()
        self.assertEqual(row.get('pin'), graph.digest(result['graph']))
        self.assertNotIn(result['preview'], json.dumps(row))

    def test_fractional_seconds_across_python_versions(self):
        for digits in ('', '.1', '.12', '.123', '.1234', '.12345', '.123456'):
            row = dict(operation='save', actor='mcp', status='started', session_id='1' * 32,
                       request_id='2' * 32, timestamp='2026-01-01T00:00:01' + digits + 'Z')
            self.assertEqual(activity_meta.validate(row), row)
