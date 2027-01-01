"""Offline source isolation and verification at the point of installation."""
import json
from unittest import TestCase
from unittest.mock import patch

import catalog
import examples
import graph
import registry
import test_catalog
import transport


class CatalogBoundaries(TestCase):
    setUp = test_catalog.CatalogTests.setUp
    call = test_catalog.CatalogTests.call
    publish_fixture = test_catalog.CatalogTests.publish_fixture
    connect = test_catalog.CatalogTests.connect
    approval = test_catalog.CatalogTests.approval
    snapshot = test_catalog.CatalogTests.snapshot

    def test_starters_do_not_share_mutable_children(self):
        starters = catalog.starters()
        _, _, first = next(starters)
        next(iter(first['packages'].values()))['name'] = 'Changed by editor'
        name, _, second = next(starters)
        self.assertEqual(graph.digest(second), catalog.PINS[name])

    def test_damaged_bundle_notice_is_never_offered(self):
        module = self.base / 'studio' / 'catalog.py'
        notice = self.base / 'LICENSE'
        notice.write_text('Private unrelated text')
        with patch.object(catalog, '__file__', str(module)):
            with self.assertRaises(ValueError):
                self.call('search')
        self.assertFalse(self.github.calls)

    def test_same_package_two_origins(self):
        self.publish_fixture(license='First notice')
        self.connect()
        first = self.approval(self.selection)
        old = self.github
        self.github = transport.Fake('example/other', repo_id=33)
        self.registration.update(source='garden', repo='example/other', repo_id=33)
        with patch.object(registry, 'api', self.github):
            self.publish_fixture(license='Second notice')
            self.connect()
            before = self.snapshot()
            with self.assertRaises(ValueError):
                self.call('install', **dict(first, source='garden', acceptLicense='Second notice'))
            self.assertEqual(before, self.snapshot())
            second = self.approval(dict(self.selection, source='garden'))
            self.call('install', **second)
            self.assertNotIn('First notice', json.dumps(self.call('search', source='garden', online=True)))
            self.assertTrue(all('example/private' not in path for path, _, _ in self.github.calls))
        self.call('install', **first)
        self.assertTrue(all('example/other' not in path for path, _, _ in old.calls))
        records = [json.loads(p.read_bytes()) for p in (self.workspace.home / 'catalog').glob('*/source.json')]
        self.assertCountEqual([(r['identity']['repo_id'], r['license']) for r in records],
                              [(23, 'First notice'), (33, 'Second notice')])
        self.assertEqual(len(self.workspace.saved_graphs([])), 1)
        self.assertNotIn('season', json.dumps(self.call('suggest', query='season')))

    def test_access_or_tip_change_while_validating_prevents_install(self):
        self.publish_fixture()
        self.connect()
        approval = self.approval(self.selection)
        before = self.snapshot()
        compatible = registry.compatible
        for change in (lambda: self.github.user.update(id=18),
                       lambda: self.github.visibility(False), lambda: self.github.advance({})):
            def validate(*args):
                result = compatible(*args)
                change()
                return result
            with patch.object(registry, 'compatible', validate):
                with self.assertRaises(ValueError):
                    self.call('install', **approval)
            self.assertEqual(before, self.snapshot())
            self.github.user.update(id=17)
            self.github.visibility(True)

    def test_changed_grandchild_cannot_use_a_saved_local_copy(self):
        child = examples.library()[0]
        self.workspace.save_graph(child)
        parent = examples.cycle('Outer', [
            examples.node('title', 'Title', 'input', 0),
            examples.node('inner', 'Inner', 'cycle', 1, pin=graph.digest(child))
        ], [('title', 'inner')], [child])
        parent['version'] = '1.1.0'
        self.publish_fixture(parent)
        self.connect()
        review = self.call('review', **self.selection)
        self.assertEqual(len(review['dependencies']), 2)
        before = self.snapshot()
        next(iter(child['packages'].values()))['name'] = 'Tampered nested definition'
        parent['packages'] = {graph.digest(child): child}
        parent['nodes'][1]['config']['pin'] = graph.digest(child)
        self.publish_fixture(parent)
        with self.assertRaisesRegex(ValueError, 'dependency'):
            self.call('review', **self.selection)
        self.assertEqual(before, self.snapshot())

    def test_unrelated_tip_change_requires_review_and_preserves_first_receipt(self):
        self.publish_fixture()
        self.connect()
        approval = self.approval(self.selection)
        first = self.call('install', **approval)
        before = self.snapshot()
        self.github.advance({})
        with self.assertRaises(ValueError):
            self.call('install', **approval)
        self.assertEqual(first, self.call('install', **self.approval(self.selection)))
        self.assertEqual(before, self.snapshot())

    def test_changed_starter_on_disk_is_never_replaced(self):
        approval = self.approval(dict(source='public', name='copy-length', version='1.0.0'))
        self.call('install', **approval)
        original, = (self.workspace.home / 'catalog').glob('*/graph.json')
        original.write_bytes(b'{}')
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.call('install', **approval)
        self.assertEqual(before, self.snapshot())
        self.assertFalse(self.github.calls)
