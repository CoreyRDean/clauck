"""Exercise the Studio request path with a temporary home and in-memory GitHub."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import app
import bridge
import publish
import registry
from test_publish import Catalog


class RegistryWorkflow(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(home.cleanup)
        self.remote = Catalog()
        for target, attr, substitute in (
                (registry, 'api', self.remote), (publish, 'api', self.remote),
                (subprocess, 'Popen', self.fail)):
            guard = patch.object(target, attr, substitute)
            guard.start()
            self.addCleanup(guard.stop)
        self.studio = app.Studio(Path(home.name), invoke=self.fail)
        self.addCleanup(self.studio.stop)
        self.call = self.studio.request
        self.private = dict(source='lab', online=True)
        self.package = dict(name='handoff', version='1.0.0')
        self.public = self.call('catalog-review', self.package)
        self.proposal = dict(namespace='lab', login='reader', name='handoff',
                             license='Local test notice', graph=dict(self.public['graph'], name='Private copy'))
        connection = dict(self.private, login='reader', repo='example/private', user_id=17, repo_id=23)
        preview = self.call('catalog-connect', connection)
        self.assertFalse(self.studio.workspace.registry.exists())
        self.call('catalog-connect', dict(connection, confirm=True, preview=preview['preview']))
        self.remote.calls.clear()

    def approve(self, view):
        return dict(self.proposal, review=view['review'], confirm=view['confirm'],
                    authorized_redistribution=True)

    def test_review_per_submission_then_discover_review_and_install(self):
        view = self.call('publish-preview', self.proposal)
        approved = self.approve(view)
        for changes in (dict(review=self.public['preview']), dict(authorized_redistribution=False),
                        dict(graph=self.public['graph']), dict(confirm=True), dict(name='other')):
            with self.subTest(fields=list(changes)), self.assertRaises(ValueError):
                self.call('publish-submit', dict(approved, **changes))
        self.assertFalse(self.remote.writes)
        receipt = self.call('publish-submit', approved)
        self.assertEqual(receipt['state'], 'submitted')
        self.assertTrue(self.remote.pulls[0]['draft'])
        self.assertEqual(self.remote.head, view['head'])
        writes = list(self.remote.writes)
        with self.assertRaises(ValueError):
            self.call('publish-submit', approved)
        self.assertEqual(self.remote.writes, writes)
        self.assertFalse(self.call('catalog-search', self.private)['items'])
        self.remote.calls.clear()
        status = dict(namespace='lab', login='reader', review=view['review'])
        self.assertEqual(self.call('publish-status', status), receipt)
        self.assertFalse(self.remote.calls)
        self.assertTrue(writes)

        # Model a separate curator accepting the two commits.
        self.remote.refs['main'] = receipt['catalog_commit']
        found, = self.call('catalog-suggest', dict(self.private, query='handoff'))['items']
        self.assertEqual(found['sha256'], view['entry']['sha256'])
        self.assertNotIn('graph', found)
        self.assertFalse(any('packages/' in path for path, _, _ in self.remote.calls))
        selection = dict(self.package, **self.private)
        private = self.call('catalog-review', selection)
        self.assertEqual(private['graph'], self.proposal['graph'])
        self.assertTrue(any('packages/' in path for path, _, _ in self.remote.calls))
        self.assertNotEqual(private['pin'], self.public['pin'])
        install = dict(selection, confirm=True, acceptLicense=private['license'], preview=private['preview'])
        for changes in (dict(preview=self.public['preview']), dict(confirm=False),
                        dict(acceptLicense=self.public['license']), dict(source='public')):
            with self.subTest(fields=list(changes)), self.assertRaises(ValueError):
                self.call('catalog-install', dict(install, **changes))
        self.assertFalse(self.studio.saved_graphs([]))
        installed = self.call('catalog-install', install)
        self.assertEqual(self.call('catalog-install', install), installed)
        self.assertEqual(self.studio.saved_graphs([]), [private['graph']])
        self.assertFalse(self.remote.writes)
        self.remote.calls.clear()
        public, = self.call('catalog-search', dict(query='handoff'))['items']
        self.assertEqual(public['source'], 'public')
        self.assertEqual(public['sha256'], self.public['sha256'])
        self.assertEqual(self.call('catalog-review', self.package), self.public)
        self.call('catalog-install', dict(self.package, confirm=True, acceptLicense=self.public['license'],
                                          preview=self.public['preview']))
        self.assertFalse(self.remote.calls)
        records = [json.loads(p.read_bytes()) for p in (self.studio.home / 'catalog').glob('*/source.json')]
        self.assertCountEqual([(r['source'], r['pin']) for r in records],
                              [('public', self.public['pin']), ('lab', private['pin'])])
        self.assertFalse(list(self.studio.runs.iterdir()))

    def test_private_reads_and_writes_require_the_selected_account(self):
        for online in (None, False, 1):
            with self.assertRaises(ValueError):
                self.call('catalog-search', dict(source='lab', online=online))
        self.assertFalse(self.remote.calls)
        approved = self.approve(self.call('publish-preview', self.proposal))
        self.remote.user.update(id=18)
        for op, data in [('catalog-search', self.private), ('publish-preview', self.proposal),
                         ('publish-submit', approved)]:
            with self.subTest(op=op), self.assertRaises(ValueError):
                self.call(op, data)
        self.assertFalse(self.remote.writes)

    def test_private_catalog_and_publish_are_unavailable_to_mcp(self):
        session = bridge.Session(self.studio.home, actor='mcp')
        self.addCleanup(session.close)
        for op, data in [('catalog-sources', {}), ('catalog-search', self.private),
                         ('publish-preview', self.proposal)]:
            with self.subTest(op=op), self.assertRaises(ValueError):
                session.call(op, data)
        self.assertEqual(session.call('catalog-review', self.package), self.public)
        self.assertFalse(self.remote.calls)

    def test_legacy_subscription_cannot_make_public_a_publish_destination(self):
        root = self.studio.workspace.registry
        state = json.loads((root / 'lab.lock.json').read_bytes())
        registry.save(root / 'public.lock.json', dict(state, namespace='public'))
        sources = self.call('catalog-sources', {})['sources']
        self.assertEqual([s['source'] for s in sources], ['public', 'lab'])
        self.assertEqual(self.call('catalog-review', self.package), self.public)
        legacy = dict(self.proposal, namespace='public')
        review = '1' * 64
        record = dict(namespace='public', source=state['source'], review=review, state='preview')
        registry.private_dir(root / 'submissions')
        registry.save(root / 'submissions' / (review + '.json'), record)
        status = dict(namespace='public', login='reader', review=review)
        self.assertEqual(self.call('publish-status', status), record)
        for op, data in [('publish-preview', legacy),
                         ('publish-submit', dict(legacy, review=review, authorized_redistribution=True,
                                                 confirm='Submit to example/private'))]:
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, 'read-only'):
                self.call(op, data)
        self.assertFalse(self.remote.calls)
