"""Offline handoff and independent subscription histories for two teams."""
import json
import unittest
from unittest.mock import patch

import test_registry as fixtures


class TeamLifecycle(unittest.TestCase):
    def setUp(self):
        # Reuse the CLI harness and its subprocess boundary, not its test cases.
        self.harness = fixtures.RegistryTests()
        self.addCleanup(self.harness.doCleanups)
        self.harness.setUp()
        self.root = self.harness.root
        self.cli = self.harness.cli
        self.teams = {'amber': 31, 'indigo': 42}
        self.catalogs = {team: [] for team in self.teams}
        self.files = {team: {} for team in self.teams}
        self.harness.gh.side_effect = self.transport

    def transport(self, argv, **kwargs):
        # Route each synthetic repository to its own catalog and blob store.
        if argv[-1] == 'user':
            return self.harness.github(argv, **kwargs)
        prefix, owner, team, *tail = argv[-1].split('/')
        self.assertEqual((prefix, owner), ('repos', 'fictional'))
        self.assertIn(team, self.teams)
        repo = dict(self.harness.repo, full_name='fictional/' + team,
                    id=self.teams[team])
        endpoint = '/'.join(['repos', 'example', 'private', *tail])
        with patch.multiple(self.harness, repo=repo, items=self.catalogs[team],
                            files=self.files[team]):
            return self.harness.github([*argv[:-1], endpoint], **kwargs)

    def stage(self, version, raw):
        source = self.root / (version + '.json')
        output = self.root / ('stage-' + version)
        source.write_bytes(raw)
        before = self.harness.gh.call_count
        result = self.cli('stage', 'demo', version, str(source), str(output),
                          '--license', fixtures.NOTICE, '--sha256', fixtures.digest(raw),
                          '--authorized-redistribution')
        self.assertEqual(self.harness.gh.call_count, before)
        self.assertNotIn('commit', result)
        self.assertEqual(json.loads((output / 'entry.json').read_bytes()), result)
        return output

    def distribute(self, team, directory, commit):
        # Only this explicit fixture operation makes staged bytes discoverable.
        item = json.loads((directory / 'entry.json').read_bytes())
        path = 'packages/{name}/{version}.json'.format(**item)
        raw = (directory / path).read_bytes()
        self.assertEqual(fixtures.digest(raw), item['sha256'])
        self.files[team][commit] = fixtures.blob(path, raw)
        item['commit'] = commit
        self.catalogs[team].append(item)
        return item.copy()

    def discover(self, team):
        return self.cli('discover', team, *fixtures.LOGIN)['packages']

    def pin(self, team, item, **options):
        return self.cli('pin', team, 'draft', item['name'], item['version'],
                        *fixtures.LOGIN, '--commit', item['commit'],
                        '--sha256', item['sha256'], '--accept-license', item['license'],
                        **options)

    def test_authorized_handoff_through_withdrawal(self):
        for team, repo_id in self.teams.items():
            state = self.cli('subscribe', team, 'fictional/' + team, *fixtures.LOGIN,
                             '--user-id', '10', '--repo-id', str(repo_id))
            self.assertEqual(state['source']['repo_id'], repo_id)

        first = self.stage('1.0.0', fixtures.FIRST)
        self.assertEqual(self.discover('amber'), [])
        amber = self.distribute('amber', first, '1' * 40)
        self.assertEqual(self.discover('indigo'), [])
        indigo = self.distribute('indigo', first, '2' * 40)
        self.pin('indigo', amber, failure=True)
        self.assertEqual(self.pin('amber', amber)['revision'], 1)
        self.assertEqual(self.pin('indigo', indigo)['revision'], 1)
        other = self.root / 'indigo.lock.json'
        parked = other.read_bytes()

        second = self.stage('2.0.0', fixtures.SECOND)
        self.assertEqual(self.discover('amber'), [amber])
        upgrade = self.distribute('amber', second, '3' * 40)
        self.assertEqual(self.discover('amber'), [amber, upgrade])
        self.assertEqual(self.discover('indigo'), [indigo])
        self.assertEqual(self.pin('amber', upgrade)['revision'], 2)
        lock = self.root / 'amber.lock.json'
        selected = lock.read_bytes()
        rollback = ['rollback', 'amber', 'draft', '1', *fixtures.LOGIN]

        # A valid transport blob with altered bytes must not restore revision one.
        commit = amber['commit']
        path = self.files['amber'][commit]['path']
        altered = fixtures.blob(path, fixtures.FIRST + b' ')
        with patch.dict(self.files['amber'], {commit: altered}):
            self.cli(*rollback, failure=True)
            self.assertEqual(lock.read_bytes(), selected)
            current = self.cli('inspect', 'amber', 'draft', *fixtures.LOGIN)
            self.assertEqual(current['text'].encode(), fixtures.SECOND)
        restored = self.cli(*rollback)
        self.assertEqual(restored['revision'], 3)
        history = self.cli('status', 'amber')['pins']['draft']
        self.assertEqual([r['package'] for r in history], [amber, upgrade, amber])

        destination = self.root / 'reviewed'
        copy_args = [*fixtures.LOGIN, '--commit', commit, '--sha256', amber['sha256']]
        receipt = self.cli('copy', 'amber', 'draft', str(destination), *copy_args)
        self.assertEqual(receipt['revision'], 3)
        self.assertEqual(receipt['pin'], restored['pin'])
        self.assertEqual(receipt['repo_id'], self.teams['amber'])
        self.assertTrue(receipt['untrusted'])
        self.assertEqual(json.loads((destination / 'source.json').read_bytes()), receipt)

        self.catalogs['amber'][0]['revoked'] = True
        denied = self.root / 'withdrawn'
        self.cli('copy', 'amber', 'draft', str(denied), *copy_args, failure=True)
        self.assertFalse(denied.exists())
        before = self.harness.gh.call_count
        self.cli('revoke', 'amber')
        self.pin('amber', upgrade, failure=True)
        state = self.cli('status', 'amber')
        self.assertTrue(state['revoked'])
        self.assertEqual(state['pins']['draft'], history)
        self.cli('remove', 'amber')
        self.assertEqual(self.harness.gh.call_count, before)
        self.assertFalse(lock.exists())
        self.assertEqual((destination / 'graph.json').read_bytes(), fixtures.FIRST)
        remaining = self.cli('inspect', 'indigo', 'draft', *fixtures.LOGIN)
        self.assertEqual(remaining['pin']['package'], indigo)
        self.assertEqual(remaining['text'].encode(), fixtures.FIRST)
        self.assertEqual(other.read_bytes(), parked)


if __name__ == '__main__':
    unittest.main()
