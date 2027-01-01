"""Offline occurrence identity checks. No run is advanced."""
from tempfile import TemporaryDirectory
import unittest

from engine import Engine
from examples import cycle, node


class ReferenceRunIdentity(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        graph = cycle('Label', [
            node('note', 'Note', 'input', 0),
            node('label', 'Label', 'agent', 1, out='object', prompt='Label the note', fields=['title'])
        ], [('note', 'label')])
        self.rid = '1' * 32
        self.request = (graph, {'note': 'Oak'}, ['inference'], self.rid)

    def test_legacy_replay(self):
        engine = Engine(self.root, self.fail)
        self.assertEqual(engine.create_once(*self.request), (self.rid, True))
        self.assertEqual(Engine(self.root, self.fail).create_once(*self.request), (self.rid, False))

    def test_receipt_replay_after_reopen(self):
        engine = Engine(self.root, self.fail, reader_factory=None)
        receipt = '0123456789abcdef' * 4
        for bad in ('', receipt[:-1], receipt + 'a', receipt.upper(), receipt[:-1] + 'g', False):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                engine.create_once(*self.request, reference=bad)
        self.assertEqual(engine.create_once(*self.request, reference=receipt), (self.rid, True))
        saved = engine.peek(self.rid)
        reopened = Engine(self.root, self.fail)
        for other in (receipt[:-1] + '0', None):
            with self.subTest(other=other), self.assertRaises(ValueError):
                reopened.create_once(*self.request, reference=other)
        self.assertEqual(reopened.create_once(*self.request, reference=receipt), (self.rid, False))
        self.assertEqual(reopened.peek(self.rid), saved)
