"""Compare the window dispatcher with command and tool discovery without launching a window or service."""
import ast
from contextlib import redirect_stdout
import inspect
import io
import json
from pathlib import Path
import tempfile
import textwrap
import unittest
from unittest.mock import patch

import agent_access
import agent_mcp
import app
import cli
import comments
import mcp
import packet
import workspace
import unknown_actions


BRIDGE_ONLY = {'capabilities'}
WINDOW_POST = {'dashboard-read', 'dashboard-review', 'dashboard-change',
               'review-cycle', 'inbox-stop-preview', 'graph-delete-preview', 'graph-delete', 'graph-deleted', 'graph-restore',
               'library-origins', 'cog-list', 'cog-read', 'cog-check', 'cog-review', 'cog-save', 'cog-favorite',
               'store-list', 'store-keep', 'store-skill', 'store-inspect', 'store-save-file',
               'build-connect', 'conversation-list', 'conversation-keep', 'conversation-open', 'conversation-delete',
               'long-call', 'retry-review', 'resource-inventory', 'route-preview', 'resource-plan', 'resource-check-save', 'reference-refresh', 'source-desk',
               'run-instructions', 'initial-evidence', 'work-tools', 'work-files', 'mcp-preview', 'mcp-launch', 'mcp-select', 'mcp-close', 'mcp-pending','mcp-answer','mcp-sets',
               'agent-catalog', 'agent-add', 'agent-preview', 'agent-review', 'agent-reconnect', 'attempt-history', 'attempt-guidance',
               'api-config', 'api-preview', 'api-run',
               'program-config', 'program-preview', 'program-run', 'comments-load', 'comments-change', 'show-outputs', 'reveal-evidence', 'manual-preview', 'manual-record', 'repair-preview', 'repair-sources', 'repair-measure', 'repair-apply', 'dynamic-preview', 'dynamic-repair', 'queue-inspect', 'queue-remove', 'notice-read', 'services', 'set-service', 'transfer-preview', 'unknown-preview', 'unknown-record', 'unknown-live', 'unknown-rehearse',
               'fork-preview', 'fork-stage', 'find-input', 'approved-text', 'operator-note', 'reference-preview', 'provider-ack', 'provider-hold', 'provider-compare', 'provider-reserve', 'save-appearance'}
WINDOW_GET = {'activity', 'bootstrap'}
CLI_ONLY = set("""
status select-provider draft-list draft-load draft-save draft-delete defer baseline report
deliver evidence bundle approved-bundle schedule-enroll schedule-pause schedule-resume
schedule-retire schedule-inspect schedule-fire schedule-tick catalog-sources catalog-install
catalog-connect catalog-disconnect publish-preview publish-status publish-submit
""".split())
# Review every new tool, even if the registry assigns a familiar mode.
SHARED = set("""
transfer-list transfer-history transfer-verify graph-list graph-read graph-edit validate rehearse run-to-plan pin parse script-config form contract capture
consumers extract-preview updates update-preview update-readiness legacy-preview provider
build-check proposals proposal inbox read decision handoff-list handoff-open preview-answers
run-roadmap inspect-evidence reconcile schedule-list schedule-preview catalog-search
catalog-suggest catalog-review save copy-graph extract-save version-save legacy-create
handoff-submit recover build-preview build start action
""".split())


def routes(method, expression):
    """Collect literal equality and membership guards from one dispatcher."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(method)))
    found = set()
    for item in ast.walk(tree):
        if not isinstance(item, ast.Compare) or ast.dump(item.left) != ast.dump(expression):
            continue
        value = item.comparators[0]
        if isinstance(item.ops[0], ast.Eq):
            found.add(ast.literal_eval(value))
        elif isinstance(item.ops[0], ast.In):
            if isinstance(value, ast.Attribute) and value.attr == 'OPS':
                source = {'agent_access': agent_access, 'agent_mcp': agent_mcp, 'comments': comments, 'workspace': workspace, 'unknown_actions': unknown_actions}[value.value.id]
                found.update(source.OPS)
            else:
                found.update(ast.literal_eval(value))
    return found


class SurfaceMatrix(unittest.TestCase):
    def test_store_context_comes_only_from_the_authenticated_window(self):
        from unittest.mock import Mock
        from io import BytesIO
        import window_routes

        body = b'{"local_log":true}'
        for op in ('dashboard-read', 'dashboard-review', 'dashboard-change',
                   'dashboard-read?local_log=true', 'dashboard-change?local_log=true', 'dashboard-review-extra',
                   'review-cycle', 'review-cycle?local_log=true', 'approved-text', 'approved-text?local_log=true', 'inbox-stop-preview', 'graph-delete-preview', 'graph-delete', 'graph-deleted', 'graph-restore',
                   'inbox-stop-preview?local_log=true', 'graph-delete-extra', 'graph-restore?local_log=true',
                   'library-origins', 'cog-list', 'cog-read', 'cog-check', 'cog-review', 'cog-save', 'cog-favorite', 'cog-save?local_log=true',
                   'store-list', 'store-keep', 'store-skill', 'store-inspect', 'store-save-file',
                   'catalog-search', 'save', 'store-save-file-extra', 'store-inspect?local_log=true'):
            private = op in WINDOW_POST
            self.assertEqual('/api/' + op in window_routes.LOCAL_POST, private)
            for allowed in (False, True):
                handler = Mock(path='/api/' + op, rfile=BytesIO(body), headers={'Content-Length': str(len(body))})
                handler.allowed.return_value = allowed
                handler.server.studio.request.return_value = {}
                app.Handler.do_POST(handler)
                handler.allowed.assert_called_once_with(True)
                if allowed:
                    handler.server.studio.request.assert_called_once_with(
                        op, {'local_log': True}, **({'local_log': True} if private else {}))
                else:
                    handler.server.studio.request.assert_not_called()

    def test_route_visibility(self):
        op = ast.parse('op', mode='eval').body
        post = routes(app.Studio.request, op) | routes(app.Studio._request, op)
        get = routes(app.Handler.do_GET, ast.parse('self.path', mode='eval').body)
        self.assertEqual({p[5:] for p in get if p.startswith('/api/')}, WINDOW_GET)
        self.assertEqual(post, SHARED | CLI_ONLY | WINDOW_POST)

        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'Studio',
                side_effect=AssertionError('Discovery opened a workspace')):
            home = Path(tmp) / 'workspace'
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.main(['--home', str(home), '--json', 'commands']), 0)
            self.assertEqual({c['name'] for c in json.loads(out.getvalue())}, (post - WINDOW_POST) | BRIDGE_ONLY)
            tools = mcp.StudioTools(home)
            self.addCleanup(tools.close)
            self.assertEqual({t['name'] for t in tools.list_tools()}, {'studio_' + n for n in SHARED | BRIDGE_ONLY})
            for name in sorted(CLI_ONLY | WINDOW_GET | WINDOW_POST):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Unknown Studio tool'):
                    tools.call_tool('studio_' + name, {})
            self.assertFalse(home.exists())

    def test_agent_guide_is_the_same_on_both_transports_without_workspace_access(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'Studio',
                side_effect=AssertionError('Discovery opened a workspace')):
            home = Path(tmp) / 'workspace'
            tools = mcp.StudioTools(home)
            self.addCleanup(tools.close)
            listed = {t['name']: t for t in tools.list_tools()}
            self.assertIn('studio_capabilities', listed)
            out = io.StringIO()
            with redirect_stdout(out), patch('sys.stdin', io.StringIO('{}')):
                self.assertEqual(cli.main(['--home', str(home), '--json', 'capabilities']), 0)
            guide = json.loads(out.getvalue())
            denied = tools.call_tool('studio_capabilities', {'actor': 'cli'})
            self.assertTrue(denied['isError'])
            answer = tools.call_tool('studio_capabilities', {})
            self.assertEqual(answer['structuredContent'], guide)
            self.assertEqual(json.loads(answer['content'][0]['text']), guide)
            modes = guide['toolsByMode']
            self.assertEqual(set(modes), {'read', 'write', 'preview', 'effect'})
            names = [name for group in modes.values() for name in group]
            self.assertCountEqual(names, list(listed))
            self.assertEqual(set(modes['read']), {name for name, tool in listed.items()
                                                  if tool['annotations']['readOnlyHint']})
            for boundary in guide['boundaries']:
                self.assertTrue(boundary['reason'])
                self.assertTrue(boundary['inspect'])
                self.assertTrue(set(boundary['inspect']) <= set(modes['read']))
            self.assertTrue(guide['boundaries'])
            summary = io.StringIO()
            with redirect_stdout(summary):
                self.assertEqual(cli.main(['--home', str(home), 'describe', 'capabilities', '--summary']), 0)
            self.assertIn('tool', summary.getvalue())
            self.assertNotIn(str(home), json.dumps(answer))
            self.assertFalse(home.exists())

    def test_agent_lookup_cannot_describe_hidden_tools_or_run_a_tool(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'Studio',
                side_effect=AssertionError('Lookup opened a workspace')):
            home = Path(tmp) / 'workspace'
            tools = mcp.StudioTools(home)
            self.addCleanup(tools.close)

            def lookup(name):
                return tools.call_tool('studio_capabilities', {'tool': name})

            missing = lookup('studio_no-such-tool')
            self.assertTrue(missing['isError'])
            for name in CLI_ONLY | WINDOW_GET | WINDOW_POST:
                self.assertEqual(lookup('studio_' + name), missing)
            for entry in tools.list_tools():
                name = entry['name']
                result = lookup(name)['structuredContent']
                self.assertEqual(result['name'], name)
                self.assertEqual(result['inputSchema'], entry['inputSchema'])
                self.assertEqual(result['mode'] == 'read', entry['annotations']['readOnlyHint'])
            out = io.StringIO()
            with redirect_stdout(out), patch('sys.stdin', io.StringIO('{"tool":"studio_start"}')):
                self.assertEqual(cli.main(['--home', str(home), '--json', 'capabilities']), 0)
            self.assertEqual(json.loads(out.getvalue()), lookup('studio_start')['structuredContent'])
            self.assertFalse(home.exists())

    def test_reconciliation_hint_accounts_for_a_changed_receipt(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name) / 'workspace'
        tools = mcp.StudioTools(home)
        self.addCleanup(tools.close)
        listed = {t['name']: t for t in tools.list_tools()}
        # Use only the local backend and a synthetic archive. No account lookup.
        tools.session.studio = app.Studio(home, invoke=self.fail)
        store = tools.session.studio.delivery
        occurrence, run = 'a' * 32, 'b' * 32
        raw = packet.bundle({'note': 'sample'})[1]
        store.intent(occurrence, run, raw, ['local'])
        before = store.deliver(occurrence, 'local', run, raw, True)
        folder, ledger = store.paths(occurrence)
        archive = folder / 'local.zip'
        moved = folder / 'aside.zip'
        archive.rename(moved)

        def check(identifier):
            return tools.call_tool('studio_reconcile', dict(id=identifier, occurrence=occurrence))

        self.assertTrue(check('c' * 32)['isError'])
        self.assertEqual(store.inspect(occurrence), before)
        changed = check(run)['structuredContent']['receipt']
        self.assertEqual(changed['copies'], {'local': 'uncertain'})
        self.assertEqual(len(changed['events']), len(before['events']) + 1)
        self.assertEqual(store.inspect(occurrence), changed)
        saved = ledger.read_bytes()
        self.assertEqual(check(run)['structuredContent']['receipt'], changed)
        self.assertEqual(ledger.read_bytes(), saved)
        self.assertFalse(archive.exists())
        moved.rename(archive)
        restored = check(run)['structuredContent']['receipt']
        self.assertEqual(restored['copies'], {'local': 'verified'})
        self.assertEqual(store.inspect(occurrence), restored)
        self.assertEqual(archive.read_bytes(), raw)
        self.assertFalse(listed['studio_reconcile']['annotations']['readOnlyHint'],
                         'Reconciliation changes a saved receipt when the local copy changes.')
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(['--home', str(home), '--json', 'describe', 'reconcile']), 0)
        self.assertEqual(json.loads(out.getvalue())['mode'], 'write')


if __name__ == '__main__':
    unittest.main()
