"""Two MCP sessions can save while Studio reads their activity."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import activity
import bridge
import examples
import graph


class ActivitySessions(unittest.TestCase):
    def test_overlapping_saves_and_fresh_reader(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'workspace'
            self.assertEqual(activity.snapshot(root)['events'], [])
            self.assertFalse(root.exists())
            ready = threading.Barrier(3, timeout=5)
            release = threading.Event()
            original = bridge.app.Studio.request

            def hold(studio, operation, data):
                ready.wait()
                self.assertTrue(release.wait(5))
                return original(studio, operation, data)

            def save(cycle):
                session = bridge.Session(root, actor='mcp')
                try:
                    return session.call('save', {'graph': cycle})['digest']
                finally:
                    session.close()

            cycles = [dict(examples.library()[0], name='Synthetic ' + suffix)
                      for suffix in ('one', 'two')]
            pins = set(map(graph.digest, cycles))
            with patch.object(bridge.app.Studio, 'request', hold), ThreadPoolExecutor(2) as pool:
                tasks = [pool.submit(save, cycle) for cycle in cycles]
                try:
                    ready.wait()
                    started = activity.snapshot(root)['events']
                    self.assertEqual(len(started), 2)
                    self.assertEqual({row['status'] for row in started}, {'started'})
                    self.assertEqual({row['pin'] for row in started}, pins)
                    self.assertEqual(len({row['session_id'] for row in started}), 2)
                finally:
                    release.set()
                self.assertEqual({task.result() for task in tasks}, pins)
            saved = activity.snapshot(root)['events']
            self.assertEqual(len(saved), 2)
            self.assertEqual({row['status'] for row in saved}, {'succeeded'})
            for field in ('session_id', 'request_id', 'pin'):
                self.assertCountEqual([e[field] for e in started], [e[field] for e in saved])
            self.assertNotIn('Synthetic', str(saved))
            reader = bridge.Session(root, actor='mcp')
            try:
                for event in saved:
                    result = reader.call('graph-read', {'pin': event['pin']})
                    self.assertEqual(graph.digest(result['graph']), event['pin'])
            finally:
                reader.close()
