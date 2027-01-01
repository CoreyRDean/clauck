"""A rejected Continue must leave the interrupted checkpoint available for recovery."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import examples
import graph


class EditedRecovery(unittest.TestCase):
    def test_continue_before_recovery_keeps_original_checkpoint(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        studio = app.Studio(Path(folder.name), None)
        self.addCleanup(studio.stop)
        original = examples.library()[0]
        key = studio.engine.create(original, dict(title=' Alpha '), [])
        with patch.object(studio.engine, '_execute', side_effect=SystemExit('lost worker')):
            with self.assertRaises(SystemExit):
                studio.engine.advance(key)
        studio.stop()
        reopened = app.Studio(Path(folder.name), None)
        self.addCleanup(reopened.stop)
        edited = deepcopy(original)
        edited['version'] = '2.0.0'
        next(n for n in edited['nodes'] if n['id'] == 'headline')['config']['op'] = 'trim'
        reopened.request('version-save', dict(previous=original, graph=edited))
        held = reopened.engine.peek(key, activity=True)
        checkpoint = held['needsRecovery']
        command = dict(id=key, command='continue')
        for req in (dict(command, expected=held['events'][-1]['seq']), command):
            with self.assertRaises(ValueError):
                reopened.request('action', req)
            self.assertEqual(reopened.engine.peek(key, activity=True), held)
        reopened.request('recover', dict(id=key, checkpoint=checkpoint))
        ready = reopened.engine.peek(key)
        self.assertEqual(ready['status'], 'ready')
        with self.assertRaises(ValueError):
            reopened.request('recover', dict(id=key, checkpoint=checkpoint))
        reopened.request('action', dict(command, expected=ready['events'][-1]['seq']))
        reopened.wait_for_work()
        done = reopened.engine.peek(key)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['digest'], graph.digest(original))
        self.assertEqual(done['states']['headline']['output'], 'ALPHA')
