"""Synthetic checks for the activity privacy boundary."""
import json
import unittest

import activity_meta as meta
import bridge
import graph


SESSION = 'a' * 32
REQUEST = 'b' * 32
RUN = 'c' * 32
PIN = 'd' * 64
STAMP = '2026-01-02T03:04:05.012345Z'


def event(op='save', data=None, output=None, status='succeeded'):
    return meta.build(op, status, SESSION, REQUEST, data, output, timestamp=STAMP)


class ActivityMetaTests(unittest.TestCase):
    def test_every_workspace_operation_has_an_explicit_name(self):
        # These pure planning tools never open a workspace or create activity.
        pure = {'capabilities', 'run-to-plan', 'rehearse'}
        session = bridge.Session(actor='cli')
        self.addCleanup(session.close)
        workspace = {op['name'] for op in session.capabilities()} - pure
        self.assertEqual(meta._OPERATIONS, workspace)
        for op in workspace:
            self.assertEqual(event(op)['operation'], op)
        self.assertEqual(event('transfer-preview')['operation'], 'unknown')

    def test_only_record_action_context(self):
        data = dict(id=RUN, command='respond', node='private', token=SESSION,
                    note='private', answers={'private': 'value'}, raw={'key': 'private'},
                    session_id='private', actor='cli', timestamp='private')
        result = event('action', data, {'digest': PIN, 'error': 'private'})
        self.assertEqual(result, dict(actor='mcp', operation='action', session_id=SESSION,
                                     request_id=REQUEST, timestamp=STAMP, status='succeeded',
                                     run_id=RUN, command='respond'))
        data['command'] = 'private'
        self.assertEqual(result['command'], 'respond')
        self.assertNotIn('command', event('action', data, status='denied'))

    def test_no_free_text_or_generic_digest(self):
        private = 'private\n<script>'
        data = dict(id=RUN, pin=PIN, occurrence=RUN, source=private, token=private,
                    intent=private, graph={'name': private}, ticket=private, inputs=[private])
        output = dict(digest=PIN, pin=PIN, id=RUN, text=private)
        for op in ('build', 'form', 'inspect-evidence', 'capture', 'contract', 'proposal',
                   'catalog-connect', 'publish-submit', 'inbox', private, [], None):
            with self.subTest(op=op):
                row = event(op, data, output)
                self.assertEqual(set(row), {'actor', 'operation', 'session_id', 'request_id',
                                            'status', 'timestamp'})
                self.assertNotIn('private', json.dumps(row))
        self.assertEqual(event(private)['operation'], 'unknown')

    def test_target_by_operation(self):
        g = {'name': 'private'}
        start = dict(graph=g, occurrence=RUN, inputs={'private': 'value'})
        for status in ('started', 'succeeded'):
            row = event('start', start, {'id': RUN}, status)
            self.assertEqual(row['run_id'], RUN)
            self.assertEqual(row['pin'], graph.digest(g))
            self.assertNotIn('private', json.dumps(row))
        self.assertEqual(event('graph-read', {'pin': PIN})['pin'], PIN)
        self.assertEqual(event('extract-save', {}, {'pin': PIN, 'id': RUN})['pin'], PIN)
        self.assertEqual(event('copy-graph', {'graph': g}, {'digest': PIN})['pin'], PIN)
        self.assertNotIn('pin', event('copy-graph', {}, {'digest': PIN}, 'failed'))
        self.assertNotIn('pin', event('save', {'graph': {'bad': float('inf')}}))
        self.assertNotIn('run_id', event('update-preview', {'id': RUN, 'pin': PIN}))

    def test_handoff_receipt_and_payload_stay_private(self):
        args = dict(id=RUN, token=SESSION, note='private')
        receipt = dict(receipt=PIN)
        for row in (event('handoff-submit', args, receipt),
                    event('handoff-open', receipt, dict(arguments=args))):
            self.assertEqual(row['run_id'], RUN)
            self.assertNotIn(PIN, json.dumps(row))
            self.assertNotIn('private', json.dumps(row))
        self.assertNotIn('run_id', event('handoff-open', receipt, dict(arguments=args), 'failed'))
        self.assertNotIn('run_id', event('handoff-list', args))

    def test_schedule_names_stay_private(self):
        row = event('schedule-fire', {'id': 'private'})
        self.assertEqual(row['schedule_id'], event('schedule-pause', {'id': 'private'})['schedule_id'])
        self.assertNotIn('private', json.dumps(row))
        self.assertNotIn('schedule_id', event('schedule-fire', {'id': 'private\n'}))

    def test_reject_corrupt_rows_and_recover(self):
        good = event('read', {'id': RUN}, {'digest': PIN})
        for key in good:
            if key not in ('run_id', 'pin'):
                self.assertIsNone(meta.validate({k: v for k, v in good.items() if k != key}))
            for invalid in (False, None, [], {}, 'private', good[key] + '\n'):
                with self.subTest(key=key, invalid=invalid):
                    self.assertIsNone(meta.validate(dict(good, **{key: invalid})))
        for invalid in (None, [], dict(good, extra='private'), dict(good, command='retry'),
                        dict(good, timestamp='2026-02-31T00:00:00Z'), dict(good, operation='inbox'),
                        dict(good, pin='Ａ' * 64), dict(good, run_id='A' * 32)):
            self.assertIsNone(meta.validate(invalid))
        restored = meta.validate(good)
        self.assertEqual(restored, good)
        self.assertIsNot(restored, good)

    def test_generated_time_and_invalid_envelope(self):
        good = meta.build('save', 'started', SESSION, REQUEST, actor='cli')
        self.assertEqual(meta.validate(good), good)
        self.assertTrue(good['timestamp'].endswith('Z'))
        with self.assertRaisesRegex(ValueError, '^Invalid activity metadata[.]$'):
            meta.build('save', 'private', SESSION, REQUEST)


if __name__ == '__main__':
    unittest.main()
