"""Consumer reports must identify repairable snapshots without disclosing their contents."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import consumers
import graph
from examples import cycle, node


class SyntheticJournals:
    def __init__(self, root):
        self.root = root
        root.mkdir()

    def peek(self, key, *, limit):
        path = self.root / (key + '.json')
        if path.stat().st_size > limit:
            raise ValueError('Synthetic journal too large')
        return graph.loads(path.read_bytes())


class ConsumerOmissions(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Path(folder.name) / 'private-library'
        self.library.mkdir()
        self.service = SyntheticJournals(Path(folder.name) / 'private-runs')
        self.current = cycle('Current', [node('text', 'Text', 'input', 0)], [])
        self.pin = graph.digest(self.current)

    def report(self):
        report = consumers.workspace(self.library, self.service, self.current, self.pin)
        self.assertIsInstance(report['warnings'], list)
        self.assertTrue(all(isinstance(item, str) for item in report['warnings']))
        encoded = graph.encode(report)
        for marker in (str(self.library.parent), 'private-', 'HiddenName', 'HiddenLabel',
                       'HiddenPayload', 'HiddenJournal', 'HiddenStep', '.json', '.head'):
            self.assertNotIn(marker.encode(), encoded)
        return report

    def legacy(self, kind, blank, version):
        step = node('HiddenStep', 'HiddenLabel', kind, 1, op='contains', arg='needle',
                    out='text' if kind == 'check' else 'boolean')
        item = cycle('HiddenName', [node('text', 'HiddenPayload', 'input', 0), step],
                     [('text', 'HiddenStep')])
        item['version'] = version
        step['config']['arg'] = blank
        with self.assertRaises(graph.EmptyCriterion):
            graph.validate(item)
        return item

    def test_both_legacy_kinds_return_only_the_original_digest_and_version(self):
        expected = []
        for item in (self.legacy('check', '', '1.2.3'), self.legacy('script', ' \t', '2.0.1')):
            key = graph.digest(item)
            (self.library / (key + '.json')).write_bytes(graph.encode(item))
            expected.append(dict(digest=key, version=item['version']))
        parent = cycle('Valid parent', [node('text', 'Text', 'input', 0),
                       node('child', 'Child', 'cycle', 1, pin=self.pin)],
                       [('text', 'child')], [self.current])
        (self.library / (graph.digest(parent) + '.json')).write_bytes(graph.encode(parent))
        report = self.report()
        self.assertEqual(report['instances'], 1)
        self.assertEqual([c['digest'] for c in report['consumers']], [graph.digest(parent)])
        self.assertTrue(report['consumers'][0]['saved'])
        omitted = report['omitted']
        self.assertCountEqual(omitted['repairs'], expected)
        self.assertEqual(omitted, dict(saved=0, runs=0, missing=0, repairs=omitted['repairs']))

    def test_misnamed_and_malformed_snapshots_never_offer_repair(self):
        legacy = self.legacy('check', '', '3.0.0')
        for stem in ('0' * 64, 'private-invalid'):
            (self.library / (stem + '.json')).write_bytes(graph.encode(legacy))
        unrelated = {'name': 'HiddenName', 'version': 'HiddenPayload'}
        (self.library / (graph.digest(unrelated) + '.json')).write_bytes(graph.encode(unrelated))
        (self.library / 'private-broken.json').write_bytes(b'{"HiddenPayload":')
        report = self.report()
        self.assertTrue(report['warnings'])
        self.assertEqual(report['omitted'], dict(saved=4, runs=0, missing=0, repairs=[]))
        self.assertNotIn(graph.digest(legacy), graph.encode(report).decode())

    def test_unrelated_invalid_field_and_nested_blank_do_not_offer_repair(self):
        invalid = self.legacy('check', '', '1.0.0')
        # Fixing the first blank must not conceal another invalid criterion.
        invalid['nodes'].append(node('second', 'Bad', 'check', 2, op='contains', arg=None))
        invalid['edges'].append(dict(invalid['edges'][0], to='second'))
        nested = self.legacy('script', '', '1.0.0')
        outer = cycle('Parent', [node('text', 'Text', 'input', 0),
                     node('child', 'Child', 'cycle', 1, pin=self.pin)],
                     [('text', 'child')], [self.current])
        key = graph.digest(nested)
        outer['packages'] = {key: nested}
        outer['nodes'][1]['config']['pin'] = key
        outer['nodes'][1]['out'] = 'boolean'
        for item in (invalid, outer):
            with self.assertRaises(graph.EmptyCriterion):
                graph.validate(item)
            raw = graph.encode(item)
            with self.assertRaises(ValueError):
                graph.check_search_repair(item)
            self.assertEqual(graph.encode(item), raw)
            (self.library / (graph.digest(item) + '.json')).write_bytes(raw)
        self.assertEqual(self.report()['omitted'], dict(saved=2, runs=0, missing=0, repairs=[]))

    def test_invalid_versions_offer_verified_ids_without_names_or_data(self):
        expected = []
        for version, reason in [('HiddenPayload', 'version'), (['HiddenLabel'], 'version'),
                                ('2.3.4', 'definition'), ('8.1.2', 'format')]:
            item = dict(self.current, name='HiddenName', version=version, nodes=[])
            if reason == 'format':
                item['format'] = 12
            key = graph.digest(item)
            (self.library / (key + '.json')).write_bytes(graph.encode(item))
            expected.append(dict(digest=key, reason=reason, **(
                {'version':version} if reason != 'version' else {})))
        # A valid-looking ID is not sufficient evidence of identity.
        (self.library / ('f'*64 + '.json')).write_bytes(graph.encode(item))
        (self.library / 'private-corrupt.json').write_bytes(b'HiddenPayload')
        before = {file:file.read_bytes() for file in self.library.iterdir()}
        report = self.report()
        self.assertEqual(report['instances'], 0)
        self.assertEqual(report['omitted']['saved'], 6)
        self.assertEqual(report['skippedRecords'], dict(
            invalid=4, snapshots=sorted(expected, key=lambda r:r['digest'])))
        self.assertEqual(before, {file:file.read_bytes() for file in self.library.iterdir()})

    def test_invalid_details_are_bounded_without_reducing_counts(self):
        from unittest.mock import patch
        keys = []
        for i in range(3):
            item = dict(self.current, nodes=[], version='123456.1.' + str(i))
            keys.append(graph.digest(item))
            (self.library / (keys[-1] + '.json')).write_bytes(graph.encode(item))
        with patch.object(consumers, '_MAX_DETAILS', 1):
            report = self.report()
        self.assertEqual(report['omitted']['saved'], 3)
        self.assertEqual(report['skippedRecords'], dict(
            invalid=3, snapshots=[dict(digest=min(keys), reason='definition')]))

    def test_bad_journals_and_missing_journals_are_disjoint(self):
        for stem in ('HiddenJournal1', 'HiddenJournal2', 'HiddenJournal3'):
            (self.service.root / (stem + '.head')).touch()
        (self.service.root / 'HiddenJournal1.json').write_bytes(b'HiddenPayload')
        (self.service.root / 'HiddenJournal2.json').write_bytes(graph.encode(
            dict(graph=self.legacy('script', '', '2.0.0'), status='completed')))
        report = self.report()
        self.assertTrue(report['warnings'])
        self.assertEqual(report['omitted'], dict(saved=0, runs=2, missing=1, repairs=[]))
        (self.service.root / 'HiddenJournal3.json').write_bytes(graph.encode(
            dict(id='run3', graph=self.current, digest=self.pin, status='completed')))
        self.assertEqual(self.report()['omitted'], dict(saved=0, runs=2, missing=0, repairs=[]))


if __name__ == '__main__':
    unittest.main()
