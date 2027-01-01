"""All fixtures live under a private synthetic user home."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import agent_catalog as catalog


class Catalog(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = mock.patch.dict(os.environ, HOME=str(self.root), CODEX_HOME=str(self.root / 'wrong'))
        env.start()
        self.addCleanup(env.stop)
        self.assertEqual(Path.home(), self.root)
        self.workspace = self.root / 'private'
        self.workspace.mkdir(mode=0o700)

    def write(self, relative, text='Sample'):
        file = self.root / relative
        file.parent.mkdir(0o700, parents=True, exist_ok=True)
        file.write_bytes(text.encode())
        file.chmod(0o600)
        return file

    def load(self):
        return catalog.catalog(self.workspace)

    def preview(self, row):
        return catalog.preview(self.workspace, row['id'], row['digest'])

    def test_no_side_effect_and_sources(self):
        self.assertEqual(self.load(), dict(instructions=[], servers=[], warnings=[]))
        self.assertEqual(list(self.root.iterdir()), [self.workspace])
        for path in ('.codex/skills/tea/SKILL.md', '.agents/skills/tea/SKILL.md',
                     '.codex/skills/.system/bake/SKILL.md', '.codex/AGENTS.md'):
            self.write(path, 'private text')
        self.write('wrong/skills/skip/SKILL.md')
        result = self.load()
        self.assertNotIn('private text', json.dumps(result))
        self.assertEqual({r['id'] for r in result['instructions']},
                         {'codex/tea', 'agents/tea', 'system/bake', 'user/AGENTS.md'})
        self.assertEqual(result['warnings'], [])
        for row in result['instructions']:
            self.assertEqual(self.preview(row)['text'], 'private text')

    def test_immutable_private_snapshot(self):
        text = '---\r\nname: tea\r\n---\n café  \r\n'
        row = catalog.add(self.workspace, 'tea', text)
        self.assertEqual(row['digest'], hashlib.sha256(text.encode()).hexdigest())
        self.assertEqual(self.preview(row)['text'], text)
        self.assertEqual(self.load()['instructions'], [row])
        file = self.workspace / 'agent-skills/tea.md'
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            catalog.add(self.workspace, 'tea', 'different')
        self.assertEqual(file.read_bytes(), text.encode())
        file.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.preview(row)
        file.chmod(0o644)
        self.assertFalse(self.load()['instructions'])

    def test_bad_input_never_written(self):
        for name in ('..', '../file', '/x', '.hidden', 'a/b', 'x' * 65, None):
            with self.assertRaises(ValueError):
                catalog.add(self.workspace, name, 'hello')
        for value in ('', '  ', None, 'a\0b', 'é' * 32769, 'password=example-only', '\udfff'):
            with self.assertRaises(ValueError):
                catalog.add(self.workspace, 'tea', value)
        self.assertFalse(list(self.workspace.iterdir()))

    def test_links_specials_size_permissions_and_invalid_encoding(self):
        original = self.write('.codex/skills/tea/SKILL.md')
        row = self.load()['instructions'][0]
        hard = self.root / 'second'
        os.link(original, hard)
        with self.assertRaises(ValueError):
            self.preview(row)
        hard.unlink()
        original.chmod(0o666)
        self.assertFalse(self.load()['instructions'])
        original.chmod(0o600)
        with mock.patch.object(os, 'getuid', return_value=os.getuid()+1):
            self.assertFalse(self.load()['instructions'])
        for data in (b'\xff', b'x' * 65537, b'password=example-only'):
            original.write_bytes(data)
            self.assertFalse(self.load()['instructions'])
        original.unlink()
        os.mkfifo(original)
        self.assertFalse(self.load()['instructions'])
        original.unlink()
        original.symlink_to(self.write('other.md'))
        self.assertFalse(self.load()['instructions'])
        with self.assertRaises(ValueError):
            self.preview(dict(row, id='codex/../other'))
        (self.root / '.agents').symlink_to(self.root / '.codex')
        (self.workspace / 'agent-skills').symlink_to(self.root)
        with self.assertRaises(ValueError):
            catalog.add(self.workspace, 'tea', 'hello')
        self.assertFalse((self.root / 'tea.md').exists())

    def test_display_name_with_spaces_does_not_hide_other_tools(self):
        self.write('.codex/config.toml','[mcp_servers."My Local Server"]\ncommand="/example"\n[mcp_servers.second]\n')
        self.assertEqual([r['name'] for r in self.load()['servers']],['My Local Server','second'])

    def test_unrelated_arrays_of_tables_are_isolated(self):
        text = ('[[skills.config]]\npath="one"\nenabled=false\n[mcp_servers.example]\n'
                'command="/bin/example"\n[[skills.config]]\npath="another"\nenabled=true\n')
        self.assertEqual(catalog._simple_tables(text), {"example":{"command":"/bin/example"}})
        with self.assertRaises(ValueError):
            catalog._simple_tables(text+'[[mcp_servers.example]]\ncommand="a"')

    def test_config_never_returns_server_details(self):
        text = '''[mcp_servers.local]
command = "do-not-run"
enabled_tools = ["find", "omit"]
disabled_tools = ["omit"]
[mcp_servers.local.env]
TOKEN = "private value"
[mcp_servers.remote]
url = "https://private.example"
[mcp_servers.off]
enabled = false
'''
        self.write('.codex/config.toml', text)
        result = self.load()
        self.assertEqual(result, dict(instructions=[], warnings=[], servers=[
            dict(name='local', tools=['find']), dict(name='remote', tools=[])]))
        self.assertEqual(set(catalog._simple_tables(text)), {'local', 'remote', 'off'})
        for broken in ('[mcp_servers.x]\nenabled_tools = "secret"', '[mcp_servers.partial',
                       '[mcp_servers.x]\nenabled = 1', '[mcp_servers.x]\nenabled_tools = [12]'):
            self.write('.codex/config.toml', broken)
            result = self.load()
            self.assertEqual(result['servers'], [])
            self.assertTrue(result['warnings'])
            self.assertNotIn('secret', str(result))
        with self.assertRaises(ValueError):
            catalog._simple_tables('note = """\n[mcp_servers.fake]\n"""')

    def test_quoted_project_and_multiline_arguments(self):
        source = """[projects."/example/.local/foo"]
trust_level = 'trusted'
[mcp_servers."test.tools"]
args = ["#test,]" , 'test']
enabled_tools = [
    'one', # note
    "two",
]
disabled_tools = [ 'two' ]
"""
        self.write('.codex/config.toml', source)
        self.assertEqual(self.load()['servers'], [dict(name='test.tools', tools=['one'])])
        self.assertEqual(catalog._simple_tables(source)['test.tools']['enabled_tools'], ['one', 'two'])
        for invalid in ('[', '[1]', '["a" "b"]', '["a",\n[mcp_servers.fake]\n]'):
            with self.assertRaises(ValueError):
                catalog._simple_tables('args = ' + invalid)
