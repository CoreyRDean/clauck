"""Check saved parent revisions that have identical titles and versions."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import app
import examples
import graph


class SnapshotHistoryTests(unittest.TestCase):
    def test_same_minute_snapshots_keep_their_own_child_criteria(self):
        with tempfile.TemporaryDirectory() as folder:
            invoke = Mock(side_effect=AssertionError('Unexpected inference'))
            studio = app.Studio(Path(folder), invoke=invoke)
            expected = []
            try:
                for second, term in [(5, 'apple'), (48, 'pear')]:
                    child = examples.cycle('Fruit check', [
                        examples.node('text', 'Text', 'input', 0),
                        examples.node('match', 'Match', 'check', 1, op='contains', arg=term),
                    ], [('text', 'match')])
                    parent = examples.cycle('Fruit basket', [
                        examples.node('source', 'Source', 'input', 0),
                        examples.node('check', 'Check fruit', 'cycle', 1, pin=graph.digest(child)),
                    ], [('source', 'check', 'text')], [child])
                    pin = studio.save_graph(parent)
                    stamp = 1_704_067_200 + second
                    os.utime(studio.library / (pin + '.json'), (stamp, stamp))
                    expected.append((parent, pin, stamp * 1000))
                view = studio.bootstrap()
            finally:
                studio.stop()
            invoke.assert_not_called()
            self.assertNotEqual(expected[0][1], expected[1][1])
            saved = []
            for g, pin, source in zip(view['graphs'], view['savedPins'], view['graphSources']):
                if source['origin'] == 'saved':
                    self.assertEqual(source['pin'], pin)
                    saved.append((g, pin, source['modified']))
            self.assertEqual(saved, expected[::-1])
            for g, pin, _ in saved:
                self.assertEqual(graph.digest(g), pin)
                self.assertEqual(g['version'], '1.0.0')

    def test_times_are_attached_by_digest_even_when_saves_arrive_out_of_order(self):
        with tempfile.TemporaryDirectory() as folder:
            studio = app.Studio(Path(folder), invoke=Mock(side_effect=AssertionError))
            try:
                expected = {}
                for label, offset in [('Later', 999_999_999), ('Earlier', 500_000_000)]:
                    g = examples.cycle('Two versions', [
                        examples.node('text', 'Text', 'input', 0),
                        examples.node('trim', label, 'script', 1, op='trim', arg=''),
                    ], [('text', 'trim')])
                    pin = studio.save_graph(g)
                    path = studio.library / (pin + '.json')
                    stamp = 1_704_067_200_000_000_000 + offset
                    os.utime(path, ns=(stamp, stamp))
                    expected[pin] = path.stat().st_mtime_ns // 1_000_000
                    studio.save_graph(g)
                rows = studio.request('graph-list', {})['items']
                actual = [(row['pin'], row['modified']) for row in rows if row['origin'] == 'saved']
                self.assertEqual(actual, list(expected.items()))
                self.assertTrue(all(row['modified'] is None for row in rows if row['origin'] != 'saved'))
                self.assertNotIn(folder, str(rows))
            finally:
                studio.stop()
