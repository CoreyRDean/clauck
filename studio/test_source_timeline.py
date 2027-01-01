"""Project reference receipts without repeating terminal summaries or source text."""
import unittest

from inspection import timeline
from ref_tools import Reader


class SourceTimeline(unittest.TestCase):
    def test_project_prepared_calls_and_legacy_receipts(self):
        reader = Reader({'S1/note': b'synthetic excerpt'})
        reader.call('list_sources', {})
        reader.call('search_sources', {'query': 'synthetic'})
        reader.call('read_source', {'id': 'S1/note', 'start': 3, 'limit': 4})
        reader.call('read_source', {'id': 'S2/missing'})
        receipts = reader.evidence
        events = [dict(event='reference', node='draft', attempt=1, ordinal=n, record=r)
                  for n, r in enumerate(receipts, 1)]
        for outcome in ('interrupted', 'error', 'inference'):
            terminal = dict(event=outcome, node='draft', attempt=1, evidence=receipts)
            log = timeline(events + [terminal])
            self.assertEqual(len(log), 5)
            self.assertNotIn('sourceCalls', log[-1])
            calls = [e['sourceCalls'][0] for e in log[:-1]]
            self.assertEqual(calls, timeline([terminal])[0]['sourceCalls'])
            self.assertEqual(calls[0]['results'], [{'id': 'S1/note', 'bytes': 17}])
            self.assertEqual(calls[1]['results'][0]['id'], 'S1/note')
            self.assertEqual(calls[2]['results'], [{'id': 'S1/note', 'start': 3, 'end': 7}])
            self.assertTrue(calls[3]['failed'])
            for private in ('synthetic', 'missing', 'sha256'):
                self.assertNotIn(private, str(log))
        self.assertTrue(timeline(events + [dict(terminal, evidence=[])])[-1]['sourceUnavailable'])
        self.assertTrue(timeline([dict(events[0], record={'tool': 'other'})])[0]['sourceUnavailable'])
        self.assertNotIn('sourceCalls', timeline([dict(event='interrupted', node='draft')])[0])
