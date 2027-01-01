"""Reopen a nested local workflow at every single-step boundary."""
import tempfile
import unittest
from pathlib import Path

import engine
import examples
import graph
import packet


class JournalSizes(unittest.TestCase):
    def test_step_restart_and_export(self):
        cycle = examples.library()[0]
        self.assertEqual(cycle['name'], 'Title workshop')
        for count in (1, 91, 2048):
            with self.subTest(count=count), tempfile.TemporaryDirectory() as directory:
                def reopen():
                    return engine.Engine(directory, self.fail)

                title = 'Café 🌊' * count
                inputs = {'title': '  ' + title + '\n'}
                rid = reopen().create(cycle, inputs, [])
                path = Path(directory, rid + '.json')
                for _ in range(12):
                    snapshot = reopen().advance(rid, step=True)
                    raw = path.read_bytes()
                    self.assertEqual(snapshot, reopen().peek(rid))
                    self.assertEqual(raw, path.read_bytes())
                    if snapshot['status'] == 'completed':
                        break
                    self.assertEqual(snapshot['status'], 'paused')
                    reopen().action(rid, 'resume')
                self.assertEqual(snapshot['status'], 'completed')
                self.assertEqual(snapshot['states']['card']['output'],
                                 f'{title.upper()} · Source length {len(title)}')
                self.assertEqual((rid, False), reopen().create_once(cycle, inputs, [], rid))
                self.assertEqual(snapshot, reopen().advance(rid))
                data = packet.evidence(reopen().read(rid))
                journal = packet.verify(data, packet.sha(data))['journal.json']
                self.assertEqual(snapshot, graph.loads(journal))
