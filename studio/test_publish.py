"""Synthetic publication only. No credential lookup or repository access."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

import publish
import registry
from test_registry import FIRST, NOTICE, SECOND, package
from transport import Fake


class Catalog(Fake):
    def __init__(self, repo='example/private', repo_id=23):
        super().__init__(repo=repo, repo_id=repo_id)
        self.repo.update(owner={'type': 'Organization'}, permissions={'push': True})
        self.history_match = []

    def read(self, route):
        if route.startswith('pulls/'):
            pull = deepcopy(self.pulls[int(route.split('/')[1]) - 1])
            pull['user'] = self.user
            for side in ('base', 'head'):
                pull[side]['repo'] = self.repo.copy()
            return pull
        if route.startswith('git/matching-refs/heads/'):
            prefix = route[len('git/matching-refs/heads/'):]
            return [ref for ref in self.refs if ref.startswith(prefix)]
        if route.startswith('commits?sha='):
            return self.history_match
        return super().read(route)

    @property
    def writes(self):
        return [call for call in self.calls if call[1] != 'GET']


class Publishing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.remote = Catalog()
        self.lock = self.subscribe(self.remote, 'lab')
        self.data = dict(namespace='lab', login='reader', name='demo', license=NOTICE,
                         graph=SECOND.decode())
        # No test can invoke a real process, including a test that forgets the fake.
        guard = patch.object(publish.subprocess, 'run', side_effect=AssertionError('unexpected process'))
        self.process = guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(self.process.assert_not_called)

    def subscribe(self, remote, namespace):
        path = self.root / (namespace + '.lock.json')
        source = dict(login='reader', user_id=17, repo=remote.repo['full_name'], repo_id=remote.repo['id'])
        registry.save(path, dict(format='lock-v1', namespace=namespace, source=source,
                                 pins={}, revoked=False))
        return path

    def call(self, action, data):
        return publish.request('publish-' + action, data, root=self.root, api=self.remote)

    def preview(self):
        self.view = self.call('preview', self.data)
        self.status = dict(namespace=self.data['namespace'], login='reader', review=self.view['review'])
        return dict(self.data, review=self.view['review'], confirm=self.view['confirm'],
                    authorized_redistribution=True)

    def test_exact_bytes_two_commits_draft_and_independent_receipt(self):
        previous = package(1, FIRST)
        catalog = json.dumps(dict(format='registry-v1', packages=[previous]), indent=2).encode()
        base = self.remote.advance({'registry.json': catalog, 'other': b'keep'})
        original = self.lock.read_bytes()
        approved = self.preview()
        self.assertEqual(self.view['text'].encode(), SECOND)
        self.assertEqual(self.view['confirm'], 'Submit to example/private')
        self.assertEqual(self.view['head'], base)
        self.assertEqual(self.remote.writes, [])
        self.assertFalse(any('demo' in call[0] for call in self.remote.calls))
        receipt = self.call('submit', approved)
        self.assertEqual(receipt['state'], 'submitted')
        self.assertEqual(receipt['url'], 'https://github.com/example/private/pull/1')
        self.assertEqual(self.remote.head, base)
        self.assertEqual(self.remote.refs[receipt['branch']], receipt['catalog_commit'])
        self.assertEqual(len(self.remote.pulls), 1)
        self.assertTrue(self.remote.pulls[0]['draft'])
        self.assertEqual(len(self.remote.writes), 8)
        self.assertTrue(all(method == 'POST' for _, method, _ in self.remote.writes))
        self.assertEqual(self.remote.writes[-2][2]['ref'], 'refs/heads/clauck/demo/2.0.0')
        with patch.object(registry, 'api', self.remote):
            self.assertEqual(registry.content(receipt['source'], 'registry.json',
                                              receipt['graph_commit']), catalog)
            result = registry.content(receipt['source'], 'registry.json', receipt['catalog_commit'])
            first, second = json.loads(result)['packages']
            self.assertEqual(first, previous)
            self.assertEqual(second, dict(self.view['entry'], commit=receipt['graph_commit']))
            self.assertEqual(registry.fetch(receipt['source'], second), SECOND)
            self.assertEqual(registry.content(receipt['source'], 'other', receipt['catalog_commit']), b'keep')
        self.assertEqual(original, self.lock.read_bytes())
        calls = len(self.remote.calls)
        self.assertEqual(self.call('status', self.status), receipt)
        self.assertEqual(calls, len(self.remote.calls))
        self.assertNotIn('text', receipt)
        self.assertNotIn(SECOND.decode(), str(receipt))

    def test_private_repositories_are_independent(self):
        one = self.preview()
        other = Catalog('other/private', 24)
        other.repo['owner']['type'] = 'User'
        self.subscribe(other, 'other')
        remote = self.remote
        self.remote = other
        self.data.update(namespace='other', graph=json.loads(SECOND))
        two = self.preview()
        with self.assertRaises(ValueError):
            self.call('submit', dict(two, review=one['review']))
        self.assertEqual(self.call('submit', two)['state'], 'submitted')
        self.assertFalse(remote.writes)
        self.remote = remote
        self.assertEqual(self.call('submit', one)['state'], 'submitted')

    def test_stale_or_ambiguous_approval_never_writes(self):
        approved = self.preview()
        for change in [dict(authorized_redistribution=1), dict(authorized_redistribution=False),
                       dict(confirm=True), dict(confirm='Submit to other/private'), dict(login='wrong'),
                       dict(license='New terms'), dict(graph=SECOND.decode() + ' '), dict(name='new'),
                       dict(review='0' * 64), dict(repo='other/private'), dict(url='https://invalid')]:
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                self.call('submit', dict(approved, **change))
        with patch.object(publish.time, 'time', return_value=self.view['expires']), self.assertRaises(ValueError):
            self.call('submit', approved)
        self.remote.advance({'another': b'change'})
        with self.assertRaises(ValueError):
            self.call('submit', approved)
        self.assertFalse(self.remote.writes)

    def test_wrong_identity_access_and_revocation(self):
        approved = self.preview()
        for obj, change in [(self.remote.user, dict(id=18)), (self.remote.user, dict(type='Bot')),
                            (self.remote.repo, dict(id=32)), (self.remote.repo, dict(visibility='public')),
                            (self.remote.repo, dict(permissions={'push': False})),
                            (self.remote.repo, dict(private=False)), (self.remote.repo, dict(archived=True))]:
            with patch.dict(obj, change), self.assertRaises(ValueError):
                self.call('submit', approved)
        registry.save(self.lock, dict(json.loads(self.lock.read_bytes()), revoked=True))
        with self.assertRaises(ValueError):
            self.call('submit', approved)
        self.assertFalse(self.remote.writes)

    def test_invalid_or_sensitive_material_rejected_locally(self):
        for change in [dict(graph='{"a":1,"a":2}'), dict(graph='{"n":1e999}'),
                       dict(graph=SECOND.decode() + ' ' * registry.LIMIT), dict(license='none'),
                       dict(graph=dict(json.loads(SECOND), name='password=unsafe')),
                       dict(graph=dict(json.loads(SECOND), packages={'invalid': {}})),
                       dict(license='password=unsafe'), dict(name='../other')]:
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                self.call('preview', dict(self.data, **change))
        self.assertFalse(self.remote.calls)

    def test_duplicate_withdrawn_and_historical_paths(self):
        for revoked in (True, False):
            entry = dict(package(2, SECOND), revoked=revoked)
            raw = json.dumps(dict(format='registry-v1', packages=[entry])).encode()
            self.remote.advance({'registry.json': raw})
            with self.assertRaises(ValueError):
                self.preview()
        self.remote.advance({'registry.json': b'{"format":"registry-v1","packages":[]}'})
        self.remote.history_match = [{'sha': '1' * 40}]
        with self.assertRaises(ValueError):
            self.call('submit', self.preview())
        self.remote.advance({'packages/demo/2.0.0.json': FIRST})
        with self.assertRaises(ValueError):
            self.preview()
        self.assertFalse(self.remote.writes)

    def test_lost_acknowledgement_at_each_phase_blocks_replay(self):
        for step in range(1, 9):
            with self.subTest(step=step):
                self.remote = Catalog(repo_id=100 + step)
                self.subscribe(self.remote, 'lab')
                earlier = self.preview()
                approved = self.preview()
                original = self.remote.write

                def lost(*args):
                    result = original(*args)
                    if len(self.remote.writes) == step:
                        raise TimeoutError('sensitive service details')
                    return result

                with patch.object(self.remote, 'write', lost):
                    receipt = self.call('submit', approved)
                self.assertEqual(receipt['state'], 'uncertain')
                self.assertNotIn('sensitive service details', str(receipt))
                self.assertEqual(self.call('status', self.status), receipt)
                for replay in (approved, earlier):
                    with self.assertRaises(ValueError):
                        self.call('submit', replay)
                self.assertEqual(len(self.remote.writes), step)
                self.assertEqual(len(self.remote.pulls), int(step == 8))

    def test_drift_during_submission_stops_before_next_write(self):
        approved = self.preview()

        def change(remote, path, method, data):
            if method == 'POST' and path.endswith('/git/blobs'):
                remote.visibility(False)

        self.remote.before = change
        self.assertEqual(self.call('submit', approved)['state'], 'uncertain')
        self.assertEqual(len(self.remote.writes), 1)

    def test_damaged_readback_does_not_create_branch(self):
        approved = self.preview()

        def corrupt(remote, path, method, data):
            if method == 'GET' and '/git/blobs/' in path and remote.writes:
                remote.blobs[path.split('/')[-1]] = b'altered'

        self.remote.before = corrupt
        self.assertEqual(self.call('submit', approved)['state'], 'uncertain')
        self.assertEqual(len(self.remote.writes), 3)
        self.assertEqual(list(self.remote.refs), ['main'])

    def test_real_adapter_refuses_token_overrides_before_process(self):
        with patch.dict(os.environ, GH_TOKEN='synthetic'), self.assertRaises(registry.RegistryError):
            publish.api('user')

    def test_existing_branch_stops_before_upload(self):
        approved = self.preview()
        self.remote.refs[self.view['branch']] = self.remote.head
        with self.assertRaises(ValueError):
            self.call('submit', approved)
        self.assertFalse(self.remote.writes)

    def test_real_adapter_routes_only_reviewed_operations_via_stdin(self):
        def respond(argv, **kwargs):
            self.assertEqual(argv[:5], ['gh', 'api', '--hostname', 'github.com', '--method'])
            self.assertTrue(kwargs['check'])
            self.assertEqual(kwargs['stderr'], publish.subprocess.DEVNULL)
            self.assertEqual(kwargs['env']['GH_PROMPT_DISABLED'], '1')
            method = argv[5]
            if method == 'POST':
                self.assertEqual(argv[6:-1], ['--input', '-'])
                data = json.loads(kwargs['input'])
            else:
                self.assertEqual(method, 'GET')
                self.assertFalse(kwargs['input'])
                data = None
            value = self.remote(argv[-1], method, data)
            return publish.subprocess.CompletedProcess(argv, 0, json.dumps(value).encode())

        with patch.dict(os.environ, {}, clear=True), patch.object(publish.subprocess, 'run', respond):
            for args in [('https://invalid',), ('repos/example/private', 'PATCH', {}),
                         ('repos/example/private/merges', 'POST', {})]:
                with self.assertRaises(registry.RegistryError):
                    publish.api(*args)
            preview = publish.request('publish-preview', self.data, root=self.root)
            submit = dict(self.data, review=preview['review'], confirm=preview['confirm'],
                          authorized_redistribution=True)
            receipt = publish.request('publish-submit', submit, root=self.root)
            self.assertEqual(receipt['state'], 'submitted')
            self.assertEqual(len(self.remote.pulls), 1)

    def test_concurrent_reviews_share_one_attempt(self):
        first, second = self.preview(), self.preview()
        start = Barrier(4)

        def attempt(data):
            start.wait(timeout=5)
            try:
                return self.call('submit', data)['state']
            except ValueError:
                return 'blocked'

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(attempt, [first, second, first, second]))
        self.assertCountEqual(results, ['submitted', 'blocked', 'blocked', 'blocked'])
        self.assertEqual(len(self.remote.writes), 8)
        self.assertEqual(len(self.remote.pulls), 1)

    def test_rejected_draft_keeps_branch_receipt_and_blocks_retry(self):
        approved = self.preview()

        def reject(remote, path, method, data):
            if method == 'POST' and path.endswith('/pulls'):
                raise ValueError('private failure')

        self.remote.before = reject
        receipt = self.call('submit', approved)
        self.assertEqual(receipt['state'], 'uncertain')
        self.assertEqual(receipt['verified'], 'branch')
        self.assertEqual(receipt['phase'], 'draft PR')
        self.assertEqual(self.call('status', self.status), receipt)
        self.assertFalse(self.remote.pulls)
        with self.assertRaises(ValueError):
            self.call('submit', approved)
        self.assertEqual(len(self.remote.writes), 8)

    def test_draft_requires_independent_readback(self):
        for index, change in enumerate(('missing', 'draft', 'body', 'title', 'author',
                                        'head', 'base', 'number', 'state')):
            with self.subTest(change=change):
                self.remote = Catalog(repo_id=200 + index)
                self.subscribe(self.remote, 'lab')
                approved = self.preview()
                read = self.remote.read

                def drift(route):
                    result = read(route)
                    if route == 'pulls/1':
                        if change == 'missing':
                            raise TimeoutError()
                        if change in ('head', 'base'):
                            result[change]['repo']['id'] += 1
                        elif change == 'author':
                            result['user'] = dict(result['user'], id=19)
                        else:
                            result[change] = False if change == 'draft' else 'changed'
                    return result

                with patch.object(self.remote, 'read', drift):
                    receipt = self.call('submit', approved)
                self.assertEqual(receipt['state'], 'uncertain')
                self.assertEqual(receipt['verified'], 'branch')
                self.assertEqual(receipt['number'], 1)
                self.assertEqual(self.call('status', self.status), receipt)
                with self.assertRaises(ValueError):
                    self.call('submit', approved)
                self.assertEqual(len(self.remote.pulls), 1)

    def test_changed_payload_stops_before_contact(self):
        approved = self.preview()
        self.remote.calls.clear()
        for changes in (dict(graph=SECOND.decode() + ' '), dict(license='Changed'), dict(name='different')):
            with self.assertRaises(ValueError):
                self.call('submit', dict(approved, **changes))
        self.assertFalse(self.remote.calls)

    def test_disallowed_audience_before_preview_and_after_branch(self):
        for visibility in ('public', 'internal', None):
            with patch.dict(self.remote.repo, visibility=visibility), self.assertRaises(ValueError):
                self.preview()
        self.assertFalse(self.remote.writes)
        approved = self.preview()

        def switch(remote, path, method, data):
            if self.view['branch'] in remote.refs:
                remote.repo['visibility'] = 'internal'

        self.remote.before = switch
        receipt = self.call('submit', approved)
        self.assertEqual(receipt['state'], 'uncertain')
        self.assertEqual(receipt['verified'], 'branch')
        self.assertEqual(len(self.remote.writes), 7)
        self.assertFalse(self.remote.pulls)
