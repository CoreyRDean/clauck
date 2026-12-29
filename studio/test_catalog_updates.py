"""A loaded registry index can advise a reader without changing any saved pin."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import catalog
import cycles
import engine
import examples
import graph
import registry
import transport


class CatalogUpdates(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / 'subscriptions'
        self.library = self.home / 'cycles'
        self.library.mkdir(mode=0o700)
        self.studio = SimpleNamespace(home=self.home, versions=cycles.Versions(self.library),
                                      save_graph=self.save)
        self.fake = transport.Fake()
        hook = patch.object(registry, 'api', self.fake)
        hook.start()
        self.addCleanup(hook.stop)
        self.source = dict(source='orchard', online=True)
        data = dict(self.source, repo='example/private', repo_id=23, user_id=17, login='reader')
        preview = self.call('connect', **data)
        self.call('connect', **data, confirm=True, preview=preview['preview'])
        self.base = self.package('1.2.0')
        self.publish(self.base)
        chosen = dict(self.source, name='label', version='1.2.0')
        review = self.call('review', **chosen)
        self.pin = self.call('install', **chosen, preview=review['preview'],
                             acceptLicense=review['license'], confirm=True)['pin']

    def save(self, definition):
        pin = graph.digest(definition)
        (self.library / (pin + '.json')).write_bytes(graph.encode(definition))
        return pin

    def call(self, op, **data):
        return catalog.request(self.studio, 'catalog-' + op, data, root=self.root)

    def package(self, version, name='label', revoked=False):
        g = dict(examples.library()[0], version=version)
        raw = json.dumps(g, indent=2).encode()
        commit = self.fake.advance({f'packages/{name}/{version}.json': raw})
        return dict(name=name, version=version, license='Synthetic notice', revoked=revoked,
                    sha256=hashlib.sha256(raw).hexdigest(), commit=commit)

    def publish(self, *items):
        self.fake.advance({'registry.json': graph.encode(dict(format='registry-v1', packages=items))})

    def search(self, **extra):
        return self.call('search', **self.source, **extra)['items']

    def test_index_only_and_original_pin_untouched(self):
        self.publish(self.base, self.package('1.10.0'), self.package('1.9.0'),
                     self.package('3.0.0', revoked=True), self.package('9.0.0', name='other'))
        before = {p: p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        self.fake.calls.clear()
        self.assertNotIn('installedPin', self.search()[0])
        normal = list(self.fake.calls)
        self.fake.calls.clear()
        row, = self.search(includeUpdates=True, query='1.2.0')
        self.assertEqual(self.fake.calls, normal)
        self.assertEqual(row['installedPin'], self.pin)
        self.assertEqual(row['newerVersion'], '1.10.0')
        self.assertIsNone(row['effects'])
        self.assertEqual(self.studio.versions.chain(self.pin), [])
        self.assertEqual(before, {p: p.read_bytes() for p in self.home.rglob('*') if p.is_file()})
        self.assertEqual(self.studio.versions.read(self.pin)['version'], '1.2.0')
        results = self.call('suggest', **self.source, query='label', includeUpdates=True)
        self.assertFalse(any('installedPin' in item for item in results['items']))

    def test_no_same_name_inference_or_duplicate_version_aliases(self):
        self.publish(self.base, self.package('2.0.0', name='other'), self.package('3.00.0'))
        base, other, alias = self.search(includeUpdates=True)
        self.assertEqual(base['installedPin'], self.pin)
        self.assertNotIn('newerVersion', base)
        self.assertNotIn('installedPin', other)
        self.assertIn('updateWarning', alias)
        self.publish(dict(self.base, license='Changed'), self.package('1.3.0'))
        base = self.search(includeUpdates=True)[0]
        self.assertIn('updateWarning', base)
        self.assertNotIn('newerVersion', base)

    def test_missing_saved_graph_or_changed_identity(self):
        self.publish(self.base, self.package('1.3.0'))
        state = catalog._subscription(self.root, 'orchard')
        items, _, _ = catalog._remote(state, 'orchard', None)
        with patch.object(registry, 'api', side_effect=AssertionError('Unexpected fetch')):
            def lookup(state):
                return catalog.installed_updates(self.studio, 'orchard', items, state)

            self.assertEqual(lookup(dict(state, source=dict(state['source'], repo_id=99))), {})
            with self.assertRaises(ValueError):
                lookup(dict(state, revoked=True))
            key = 'label', '1.2.0'
            changed = dict(self.base, commit='a'*40)
            conflict = dict(state, pins={'demo': [dict(catalog='a'*40, package=changed)]})
            self.assertIn('updateWarning', lookup(conflict)[key])
            (self.library / (self.pin + '.json')).unlink()
            self.assertIn('updateWarning', lookup(state)[key])

    def test_run_keeps_its_original_definition(self):
        definition = self.studio.versions.read(self.pin)
        runs = engine.Engine(self.home / 'runs', self.fail)
        key = runs.create(definition, {'title': '  Summer '}, [])
        before = runs.peek(key)
        self.publish(self.base, self.package('2.0.0'))
        self.assertEqual(self.search(includeUpdates=True)[0]['newerVersion'], '2.0.0')
        self.assertEqual(runs.peek(key), before)
        done = runs.advance(key)
        self.assertEqual(done['digest'], self.pin)
        self.assertEqual(done['states']['headline']['output'], 'SUMMER')

    def test_starter_and_corrupt_original(self):
        chosen = dict(name='handoff', version='1.0.0')
        review = self.call('review', **chosen)
        self.call('install', **chosen, preview=review['preview'], acceptLicense=review['license'], confirm=True)
        with patch.object(registry, 'api', side_effect=AssertionError('Unexpected fetch')):
            row, = self.call('search', query='handoff', includeUpdates=True)['items']
            self.assertEqual(row['installedPin'], review['pin'])
            self.assertNotIn('newerVersion', row)
            folder = self.home / 'catalog' / catalog._copy_key(review, None)
            (folder / 'graph.json').write_bytes(b'{}')
            bad, = self.call('search', query='handoff', includeUpdates=True)['items']
            self.assertNotIn('installedPin', bad)
            self.assertIn('updateWarning', bad)
