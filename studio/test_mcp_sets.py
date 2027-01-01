"""Two independent registered command fixtures. No external accounts or network."""
import copy
import json
from types import SimpleNamespace
import unittest

import agent_mcp as m
import app
import test_agent_mcp


class SavedTools(unittest.TestCase):
    setUp = test_agent_mcp.Manual.setUp
    configure = test_agent_mcp.Manual.configure
    api = test_agent_mcp.Manual.api
    make_run = test_agent_mcp.Manual.make_run

    def setup_call(self, action='list', **fields):
        return self.api('sets', action=action, **fields)

    def pick(self, agent='author', name='local', tools=('alpha',), expected=None):
        extra = {} if expected is None else dict(selection=expected)
        preview = self.api('preview', node=agent, server=name, **extra)
        ticket = preview['ticket']
        self.api('launch', ticket=ticket, confirmed=True)
        selection = self.api('select', ticket=ticket, tools=list(tools))['selection']
        return dict(node=agent, ticket=ticket, selection=selection)

    def keep(self, selection, label='Garden notes'):
        return self.setup_call('keep', label=label, **selection)

    def test_explicit_save_does_not_launch_a_second_server_or_save_an_identity(self):
        root = self.root / 'mcp-tool-sets'
        self.assertEqual(self.setup_call(), dict(items=[], skipped=False))
        self.assertFalse(root.exists())
        selection = self.pick()
        self.assertFalse(root.exists())
        row = self.keep(selection)
        self.assertEqual(self.keep(selection), row)
        self.assertEqual(self.setup_call('read', key=row['key']), row)
        self.assertEqual(self.setup_call(), dict(items=[row], skipped=False))
        self.assertEqual(len(m._state(self.studio).tickets), 1)
        self.assertNotIn('Garden notes', json.dumps(self.make_run(selection['selection'])))
        path = root / (row['key'] + '.json')
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(root.stat().st_mode & 0o777, 0o700)
        data = path.read_text()
        for secret in (str(self.root), selection['ticket'], 'beta', 'command', 'author', 'arguments', 'inputSchema'):
            self.assertNotIn(secret, data)
        self.assertEqual(set(json.loads(data)), {'label', 'revision', 'selection', 'version'})

    def test_restart_finds_setup_but_does_not_restore_access(self):
        picked = self.pick()
        row = self.keep(picked)
        run = self.make_run(row['selection'])
        m.shutdown(self.studio)
        old = self.studio
        self.studio = SimpleNamespace(home=self.root, mcp_root=self.root, stopping=False,
                                      mcp_preflight=old.mcp_preflight, mcp_eligible=old.mcp_eligible)
        self.addCleanup(m.shutdown, self.studio)
        self.assertEqual(self.setup_call()['items'], [row])
        self.assertFalse(m._state(self.studio).tickets)
        with self.assertRaises(ValueError):
            m.verify(self.studio, run['graph'])
        self.pick(expected=row['selection'])
        m.verify(self.studio, run['graph'])
        grant = m.bind(self.studio, run)
        self.assertIsNotNone(grant)
        self.assertFalse(grant.router(run, 'peer', 1, lambda: False))
        with self.assertRaises(ValueError):
            self.keep(picked)

    def test_two_registrations_choose_per_agent_no_fallback(self):
        config = self.config.read_text()
        self.config.write_text(config + config.replace('servers.local]', 'servers.personal]'))
        self.studio.mcp_eligible = lambda name: name in ('local', 'personal')
        self.studio.mcp_preflight = lambda name: None
        garden = self.keep(self.pick(), 'Club')
        personal = self.keep(self.pick('peer', 'personal', ['beta']), 'Personal')
        self.assertEqual([r['label'] for r in self.setup_call()['items']], ['Club', 'Personal'])
        first = self.pick('third', expected=garden['selection'])
        self.assertEqual(first['selection'], garden['selection'])
        self.assertEqual(len(m._state(self.studio).staged), 3)
        self.assertEqual([t['name'] for t in personal['selection']['tools']], ['beta'])
        self.configure('ok')
        with self.assertRaises(ValueError):
            self.pick('fourth', 'personal', ['beta'], personal['selection'])
        self.assertEqual(self.pick('fourth', expected=garden['selection'])['selection'], garden['selection'])

    def test_stale_preview_and_changed_definition_do_not_gain_access(self):
        selected = self.pick()
        row = self.keep(selected)
        expected = copy.deepcopy(row['selection'])
        expected['tools'][0]['digest'] = '3' * 64
        with self.assertRaises(ValueError):
            self.pick('peer', expected=expected)
        self.script.write_text(self.script.read_text() + '\n# new executable\n')
        with self.assertRaises(ValueError):
            self.pick('peer', expected=row['selection'])
        with self.assertRaises(ValueError):
            self.keep(selected)
        self.assertEqual(self.setup_call()['items'], [row])

    def test_cannot_save_unreviewed_extra_closed_or_cross_agent_tools(self):
        p = self.api('preview', node='author', server='local')
        with self.assertRaises(ValueError):
            self.keep(dict(ticket=p['ticket'], node='author', selection={}))
        self.api('close', ticket=p['ticket'])
        selected = self.pick()
        bad = copy.deepcopy(selected)
        bad['selection']['tools'].append(dict(name='beta', digest='a'*64))
        for data in [bad, dict(selected, node='peer'), dict(selected, token='other'), dict(selected, ticket=[])]:
            with self.assertRaises(ValueError):
                self.keep(data)
        self.api('close', ticket=selected['ticket'])
        with self.assertRaises(ValueError):
            self.keep(selected)
        self.assertEqual(self.setup_call()['items'], [])

    def test_corrupt_entry_isolated_unsafe_entries_never_followed(self):
        ok = self.keep(self.pick())
        folder = self.root / 'mcp-tool-sets'
        bad = folder / ('1' * 64 + '.json')
        bad.write_text('{}')
        bad.chmod(0o600)
        link = folder / ('2' * 64 + '.json')
        link.symlink_to(self.config)
        self.assertEqual(self.setup_call(), dict(items=[ok], skipped=True))
        before = self.config.read_bytes()
        for key in [link.stem, bad.stem, '../config.toml', 'caller', None, []]:
            with self.assertRaises(ValueError):
                self.setup_call('forget', key=key)
        self.assertEqual(before, self.config.read_bytes())
        self.assertTrue(link.is_symlink())
        self.assertTrue(bad.is_file())

    def test_name_conflicts_escaping_and_replayed_forget(self):
        selected = self.pick()
        for name in ['', ' ', '_', '_label', 'a'*65, '<script>', 'a/b', 'https://example.invalid', 'a\nb']:
            with self.assertRaises(ValueError):
                self.keep(selected, name)
        row = self.keep(selected)
        peer = self.pick('peer', tools=['beta'])
        with self.assertRaises(ValueError):
            self.keep(peer, 'GARDEN NOTES')
        self.assertEqual(self.setup_call('forget', key=row['key']), dict(forgot=row['key']))
        m.verify(self.studio, self.make_run(selected['selection'])['graph'])
        again = self.keep(selected)
        self.assertNotEqual(again['key'], row['key'])
        with self.assertRaises(ValueError):
            self.setup_call('forget', key=row['key'])
        self.assertEqual(self.setup_call()['items'], [again])

    def test_policy_and_window_only(self):
        selected = self.pick()
        self.studio.mcp_eligible = lambda name: False
        with self.assertRaises(ValueError):
            self.keep(selected)
        host = app.Studio(self.root / 'workspace', invoke=lambda *args: self.fail('unexpected call'))
        with self.assertRaises(ValueError):
            host.request('mcp-sets', dict(action='list'))
        self.assertEqual(host.request('mcp-sets', dict(action='list'), local_log=True), dict(items=[], skipped=False))
        with self.assertRaises(ValueError):
            self.setup_call('grant', key='a'*64)
        self.assertFalse((self.root/'mcp-tool-sets').exists())
