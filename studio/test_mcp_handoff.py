"""Exercise MCP advice across reconnects with a real offline human checkpoint."""
import io
import json
from pathlib import Path
import tempfile
import unittest

import activity
import app
import examples
import mcp


class MCPHandoff(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.operator = app.Studio(self.home)
        self.addCleanup(lambda: self.operator.stop())
        cycle = examples.cycle('Review a title', [
            examples.node('title', 'Title', 'input', 0),
            examples.node('review', 'Review', 'human', 1, prompt='Approve this title?')
        ], [('title', 'review')])
        engine = self.operator.engine
        self.rid = engine.create(cycle, {'title': 'A winter walk'}, [])
        self.before = engine.advance(self.rid)
        item, = self.call('studio_inbox', {})['structuredContent']['items']
        self.target = {key: item[key] for key in ('id', 'node', 'token')}
        self.advice = dict(self.target, command='approve', note='Matches the outline.')

    def call(self, name, arguments, denied=False):
        meta = {mcp.META + 'protocolVersion': mcp.VERSION, mcp.META + 'clientCapabilities': {}}
        frame = dict(jsonrpc='2.0', id=1, method='tools/call',
                     params=dict(_meta=meta, name=name, arguments=arguments))
        sink = io.BytesIO()
        mcp.serve(home=self.home, source=io.BytesIO(json.dumps(frame).encode() + b'\n'), sink=sink)
        reply = json.loads(sink.getvalue())
        self.assertIn('result', reply)
        result = reply['result']
        self.assertEqual(result['isError'], denied, result)
        if denied:
            self.assertNotIn('structuredContent', result)
            self.assertNotIn('_meta', result)
        else:
            self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
        return result

    def test_advice_remains_separate_from_draft_and_human_choice(self):
        view = self.operator.request('decision', self.target)
        draft = dict(values={}, note='Private unfinished thought')
        saved = self.operator.request('defer', dict(self.target, candidate=view['digest'],
                                                     draftVersion='', draft=draft))
        self.call('studio_action', dict(self.advice, **saved), denied=True)
        self.call('studio_handoff-submit', dict(self.advice, draft=draft), denied=True)
        self.assertEqual(self.call('studio_handoff-list', {})['structuredContent']['items'], [])
        self.call('studio_handoff-submit', self.advice)
        result = self.call('studio_decision', self.target)
        self.assertNotIn('draft', result['structuredContent'])
        self.assertNotIn('draftVersion', result['structuredContent'])
        self.assertNotIn(draft['note'], str(result))
        self.assertNotIn(saved['draftVersion'], str(result))
        current = self.operator.request('decision', self.target)
        self.assertEqual(current['draft'], draft)
        self.assertEqual(current['draftVersion'], saved['draftVersion'])
        self.assertEqual(current['handoffs'][0]['note'], self.advice['note'])
        self.assertEqual(self.operator.engine.read(self.rid), self.before)

    def test_operator_overrides_suggestion_and_history_tracks_requests_only(self):
        advice = dict(self.advice, command='reject', note='SuggestionMarker')
        receipt = self.call('studio_handoff-submit', advice)['structuredContent']['receipt']
        review = self.operator.request('decision', self.target)
        self.assertEqual(review['handoffs'], [dict(receipt=receipt, command='reject', note=advice['note'])])
        choice = dict(self.target, command='approve', note='OperatorMarker',
                      draftVersion=review['draftVersion'])
        for attempt in (advice, choice):
            denial = self.call('studio_action', attempt, denied=True)
            self.assertIn('operator', denial['content'][0]['text'])
        self.assertEqual(self.operator.engine.peek(self.rid), self.before)

        self.operator.request('action', choice)
        self.operator.wait_for_work()
        self.operator.stop()
        self.call('studio_action', advice, denied=True)
        self.call('studio_handoff-submit', advice, denied=True)
        opened = self.call('studio_handoff-open', dict(receipt=receipt))['structuredContent']
        self.assertEqual(opened['status'], 'unavailable')
        self.assertEqual(opened['arguments'], advice)

        self.operator = app.Studio(self.home)
        run = self.operator.engine.peek(self.rid)
        self.assertEqual(run['status'], 'completed')
        decisions = [e for e in run['events'] if e['event'] in ('approve', 'reject')]
        self.assertEqual([(e['event'], e['actor'], e['note']) for e in decisions],
                         [('approve', 'local operator', choice['note'])])

        history = activity.snapshot(self.home)
        self.assertFalse(history['partial'])
        rows = [e for e in history['events'] if e['operation'] != 'inbox']
        self.assertCountEqual([(e['operation'], e['status']) for e in rows], [
            ('handoff-submit', 'succeeded'), ('handoff-submit', 'failed'), ('handoff-open', 'succeeded')])
        self.assertEqual(len({e['request_id'] for e in rows}), 3)
        for row in rows:
            self.assertEqual((row['actor'], row['run_id']), ('mcp', self.rid))
            self.assertNotIn('command', row)
        for private in (receipt, self.target['token'], advice['note'], choice['note']):
            self.assertNotIn(private, json.dumps(history))

    def test_reconnect_retry_and_recheck_after_operator_rejects(self):
        first = self.call('studio_handoff-submit', self.advice)
        retry = self.call('studio_handoff-submit', self.advice)
        self.assertEqual(first, retry)
        receipt = retry['structuredContent']['receipt']
        step, = retry['_meta']['clauck.studio/nextSteps']
        self.assertEqual(step['name'], 'studio_handoff-open')
        self.assertEqual(step['arguments'], {'receipt': receipt})
        listing = self.call('studio_handoff-list', {})
        item, = listing['structuredContent']['items']
        self.assertEqual(item['receipt'], receipt)
        self.assertNotIn(self.target['token'], str(listing))
        self.assertNotIn(self.advice['note'], str(listing))
        opened = self.call(step['name'], step['arguments'])['structuredContent']
        self.assertEqual(opened['arguments'], self.advice)
        self.assertEqual(opened['status'], 'pending')
        self.operator.request('action', dict(self.target, command='reject',
                                             note='Use another title.', draftVersion=''))
        self.call('studio_handoff-submit', self.advice, denied=True)
        stale = self.call(step['name'], step['arguments'])['structuredContent']
        self.assertEqual(stale['status'], 'unavailable')
        self.assertEqual(self.call('studio_inbox', {})['structuredContent']['items'], [])


if __name__ == '__main__':
    unittest.main()
