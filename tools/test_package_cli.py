"""Run actual standalone packages in a fresh directory with synthetic files only."""
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import package_cli


ROOT = package_cli.ROOT
TITLE = ROOT / 'examples/portable/title.json'
INPUT = ROOT / 'examples/portable/inputs.json'
GATE = ROOT / 'examples/studio/library-welcome.json'
GATE_INPUT = ROOT / 'examples/studio/inputs/library-welcome.json'


class Packages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.artifacts = package_cli.build()

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='standalone tools ')
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name).resolve()
        self.runner = self.tmp / 'clauck-run.pyz'
        self.runner.write_bytes(self.artifacts[self.runner.name])
        self.home = self.tmp / 'home'
        self.home.mkdir(mode=0o700)
        self.arg = ['--graph', str(TITLE), '--input', str(INPUT)]
        with zipfile.ZipFile(io.BytesIO(self.artifacts['clauck-cli.zip'])) as z:
            z.extractall(self.tmp)
        self.cli = self.tmp / 'clauck-cli/clauck'
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                        PYTHONPATH=str(self.tmp), TMPDIR=str(self.tmp))
        for name in list(self.env):
            if name.startswith(('OPENAI_', 'CODEX_', 'GITHUB_', 'GH_', 'CLAUCK_')):
                del self.env[name]
        # Verify the documented isolated invocation avoids site and project imports.
        for name in ('sitecustomize', 'graph', 'app', 'cli'):
            (self.tmp / (name + '.py')).write_text('raise RuntimeError("unexpected project import")')

    def call(self, *args, data=b'', code=0, executable=None):
        result = subprocess.run([sys.executable, '-I', '-S', '-B', executable or self.runner, *args],
                                env=self.env, cwd=self.tmp, input=data, capture_output=True, timeout=25)
        self.assertEqual(result.returncode, code, result.stderr[:300])
        self.assertFalse(result.stdout if code == 1 else result.stderr)
        return result.stderr if code == 1 else result.stdout

    def test_manifest_rebuild_and_boundaries(self):
        self.assertEqual(self.artifacts, package_cli.build())
        for name, data in self.artifacts.items():
            runner = name == self.runner.name
            prefix = '' if runner else 'clauck-cli/'
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                self.assertIsNone(archive.testzip())
                names = archive.namelist()
                self.assertEqual(len(names), len({n.lower() for n in names}))
                self.assertTrue(all(n.startswith(prefix) and '..' not in n.split('/') for n in names))
                files = {n[len(prefix):]: archive.read(n) for n in names}
                sums = files.pop('SHA256SUMS').decode('ascii').splitlines()
                self.assertEqual(sums, [hashlib.sha256(content).hexdigest() + '  ' + key
                                        for key, content in sorted(files.items())])
                self.assertEqual(files['LICENSE'], (ROOT / 'LICENSE').read_bytes())
                if runner:
                    self.assertTrue({'__main__.py', 'plan_inspection.py', 'result_routes.py', 'engine.py', 'graph.py', 'service_messages.py', 'script_readiness.py'} <= files.keys())
                    self.assertTrue(set(files).isdisjoint({
                        'inspection.py', 'service_diagnostics.py', 'cli_help.py', 'plan_session.py', 'review_recheck.py', 'provider.py', 'app.py', 'bridge.py', 'mcp.py', 'codex_adapter.py',
                        'schedules.py', 'registry.py', 'update_mac.py', 'trial_state.py', 'evidence_requests.py'}))
                else:
                    self.assertFalse({'runtime/run_repair.py', 'runtime/cog_builder.py', 'runtime/smith.py', 'runtime/window_routes.py', 'runtime/comments.py', 'runtime/activity.py', 'runtime/package_store.py', 'runtime/mcp_sets.py', 'runtime/clauck_release.py'} & files.keys())
                    self.assertTrue({'clauck', 'README.md', 'runtime/inspection.py', 'runtime/plan_inspection.py', 'runtime/bridge.py', 'runtime/mcp.py',
                                     'runtime/evidence_requests.py', 'runtime/builder_task.py', 'runtime/service_diagnostics.py', 'runtime/script_readiness.py',
                                     'runtime/review_recheck.py', 'runtime/cli_help.py', 'runtime/plan_session.py'} <= files.keys())
                self.assertFalse(any('test_' in n or n.endswith(('.json', '.swift', '.js', '.css', '.html'))
                                     for n in files))
                # Compressed distribution sizes, independent of all input limits.
                self.assertLess(len(data), 150000 if runner else 512 * 1024)

    def test_local_import_coverage(self):
        local = {f.stem for f in (ROOT / 'studio').glob('*.py')}
        for group in (package_cli.RUNNER, package_cli.CLI):
            omitted = set()
            for name in group:
                source = (ROOT / 'studio' / (name + '.py')).read_bytes()
                for node in ast.walk(ast.parse(source)):
                    imports = ([a.name for a in node.names] if isinstance(node, ast.Import) else
                               [node.module] if isinstance(node, ast.ImportFrom) else [])
                    omitted.update((name, key) for key in imports if key in local and key not in group)
            # These lazy imports are reachable only in the full product, behind dispatch,
            # reference, or saved-journal checks that the offline runner cannot request.
            allowed = {('engine', 'dynamic_runtime'), ('cli', 'cli_help'), ('cli', 'plan_session'), ('engine', 'review_recheck'), ('audit', 'review_recheck'),
                       ('cli', 'mcp'), ('cli', 'bridge'), ('cli', 'suggestions'),
                       ('engine', 'evidence_requests'), ('engine', 'ref_tools'), ('engine', 'foreground_store'),
                       ('api_call', 'https_broker'), ('initial_evidence', 'ref_grants'), ('initial_evidence', 'source_checks')}
            window_only = {('agent_mcp', 'mcp_sets'), ('app', 'run_repair'), ('app', 'cog_builder'), ('app', 'smith'), ('app', 'window_routes'), ('app', 'package_store'), ('app', 'comments'), ('app', 'activity'), ('app', 'update_mac'), ('app', 'unknown_native'),
                           ('app', 'approved_inputs'), ('app', 'run_lookup'), ('app', 'collected_results'), ('app', 'rerun_node'), ('agent_access', 'attempt_history')}
            self.assertEqual(omitted, allowed if group == package_cli.RUNNER else window_only)

    def test_native_modules_are_imported_only_at_window_startup(self):
        tree = ast.parse((ROOT / 'studio' / 'app.py').read_bytes())
        def native(node):
            return {n.lineno for n in ast.walk(node) if isinstance(n, ast.Import)
                    and any(a.name in ('update_mac', 'unknown_native') for a in n.names)}
        startup = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main'
                   or isinstance(n, ast.If) and ast.unparse(n.test) == "__name__ == '__main__'"]
        self.assertEqual(len(startup), 2)
        self.assertEqual(native(tree), native(startup[0]) | native(startup[1]))

    @unittest.skipUnless(os.name == 'posix', 'The full CLI requires POSIX file locks')
    def test_window_only_handlers_are_not_cli_dependencies(self):
        runtime = self.cli.parent / 'runtime'
        for name in ('dynamic_preview.py', 'run_repair.py', 'cog_builder.py', 'smith.py', 'cycle_review.py', 'resource_plan.py', 'evidence_routes.py', 'graph_trash.py', 'cogs.py', 'approved_inputs.py', 'run_lookup.py', 'collected_results.py', 'rerun_node.py', 'attempt_history.py', 'update_mac.py', 'unknown_native.py'):
            self.assertFalse((runtime / name).exists())
        check = self.tmp / 'window_boundary.py'
        check.write_text("""
import sys
sys.path.insert(0, sys.argv[1])
import app, bridge
studio = object.__new__(app.Studio)
for operation in ('review-cycle', 'graph-delete-preview', 'graph-delete', 'graph-deleted', 'graph-restore', 'inbox-stop-preview', 'build-connect',
                  'repair-preview', 'repair-sources', 'repair-measure', 'repair-apply', 'dynamic-preview', 'dynamic-repair',
                  'resource-plan', 'route-preview', 'reference-refresh', 'resource-inventory',
                  'cog-list', 'cog-read', 'cog-check', 'cog-review', 'cog-save', 'cog-favorite',
                  'approved-text', 'find-input', 'fork-preview', 'fork-stage', 'attempt-history', 'attempt-guidance',
                  'comments-load', 'comments-change', 'store-list', 'store-keep', 'store-skill', 'store-inspect', 'store-save-file', 'resource-check-save', 'mcp-sets'):
    assert operation not in bridge._OPERATIONS
    try:
        studio.request(operation, {'local_log':True})
    except ValueError as error:
        assert 'Studio' in str(error) or 'inspector' in str(error)
    else:
        raise AssertionError(operation)
import tempfile
from pathlib import Path
def deny(*args, **kwargs):
    raise AssertionError('No model call from this CLI test')
with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as root:
    studio = app.Studio(Path(root)/'profile', deny)
    try:
        for operation in ('build-preview', 'build-check', 'build'):
            for kind, reason in [('cogDraft', 'Cog Builder in Studio'), ('smith', 'Ask Smith in Studio')]:
                try:
                    studio.request(operation, {'mode': 'codex', kind: {}, 'local_log': True})
                except ValueError as error:
                    assert reason in str(error)
                else:
                    raise AssertionError((operation, kind))
    finally:
        studio.stop()
assert not {'dynamic_preview', 'run_repair', 'cog_builder', 'smith', 'cycle_review', 'approved_inputs', 'rerun_node', 'run_lookup', 'collected_results', 'attempt_history', 'update_mac', 'unknown_native',
            'resource_plan', 'evidence_routes', 'window_routes', 'cogs', 'graph_trash', 'activity', 'comments', 'package_store', 'mcp_sets', 'clauck_release'} & sys.modules.keys()
print('ok')
""")
        self.assertEqual(self.call(runtime, executable=check), b'ok\n')

    def test_controlled_build(self):
        destination = self.tmp / 'files'
        package_cli.write(destination)
        self.assertEqual((destination / 'SHA256SUMS').read_bytes(), package_cli.hashes(self.artifacts))
        with self.assertRaises(FileExistsError):
            package_cli.write(destination)
        if os.name == 'posix':
            (self.tmp / 'pointer').symlink_to(TITLE)
            with self.assertRaises(ValueError):
                package_cli.source(self.tmp, 'pointer')

    def test_success_failure_gate_and_unsupported_commands(self):
        ok = self.call('run', *self.arg, '--stable', '--json')
        report = json.loads(ok)
        self.assertEqual(report['outputs'], {'card': 'FIELD NOTES · Source length 11'})
        self.assertEqual(report['expanded'], 8)
        self.assertEqual(report['callLimit'], 0)
        self.assertNotIn('id', report)
        self.assertEqual(self.call('run', '--graph', TITLE, '--input', '-', '--stable', '--json',
                                   data=INPUT.read_bytes()), ok)
        wait = json.loads(self.call('run', '--graph', GATE, '--input', GATE_INPUT, '--json', code=2))
        self.assertEqual((wait['status'], wait['outputs'], wait['retained']), ('waiting', {}, False))
        failed = json.loads(self.call('run', '--graph', TITLE, '--input', '-', '--json',
                                      data=b'{"title":" "}', code=3))
        self.assertEqual((failed['status'], failed['outputs']), ('failed', {}))
        for flags in (['mcp'], ['ask', '--send-codex'], ['status'], ['run', *self.arg, '--home', 'wrong'],
                      ['run', *self.arg, '--call-limit', '1'], ['run', *self.arg, '--max-nodes', '7'],
                      ['run', *self.arg, '--input', '-'], ['schedule-tick'], ['start'], ['session']):
            error = self.call(*flags, '--json-errors', code=1)
            self.assertEqual(json.loads(error)['exitCode'], 1)
            self.assertNotIn(b'Traceback', error)
        self.assertFalse((self.tmp / 'wrong').exists())
        self.assertFalse((self.home / 'Library').exists())

    def test_runner_can_inspect_but_never_run_generated_plans(self):
        with zipfile.ZipFile(self.runner) as archive:
            self.assertNotIn('dynamic_runtime.py', archive.namelist())
        for item in ('checklist', 'folders', 'agent'):
            base = ROOT / 'examples/portable' / ('folders' if item == 'agent' else item)
            path = base / 'cycle.json'
            if item == 'agent':
                cycle = json.loads(path.read_bytes())
                cycle['nodes'][1]['config']['generator'] = 'agent'
                path = self.tmp / 'agent.json'
                path.write_text(json.dumps(cycle))
            flags = ['--graph', path, '--input', base / 'inputs.json']
            result = json.loads(self.call('validate', '--graph', path, '--json'))
            self.assertEqual(result, json.loads(self.call('pin', '--graph', path, '--json')))
            self.assertEqual(result['effects'], ['inference'] if item == 'agent' else [])
            sim = json.loads(self.call('rehearse', *flags, '--json'))
            self.assertEqual(sim['status'], 'blocked')
            if item == 'checklist':
                self.assertIn('2 questions', sim['steps'][-1]['reason'])
            self.assertIn(b'Review generated', self.call('run', *flags, code=1))
            self.assertNotIn(b'Traceback', self.call('run', *flags, '--review-plans', code=1))
        self.assertFalse((self.home / 'plan-runs').exists())

    def test_recognize_unavailable_destination_across_packages(self):
        g = dict(name='Offline writer',version='1.0.0',format=1,packages={},edges=[],nodes=[])
        code = 'from pathlib import Path\np = Path.home() / "PreviouslyCreated"\nif not p.is_dir(): raise ValueError()'
        for key, kind, config in [('seed','input', {}), ('note','check',dict(op='nonempty',arg='')),
                                  ('save','program',dict(language='python',source=code,stdin='note',
                                                        argv=[],timeout=10,maxBytes=1024))]:
            if g['nodes']:
                prev=g['nodes'][-1]['id']
                g['edges'].append({'from':prev,'to':key,'type':'text','when':'always','port':prev})
            g['nodes'].append(dict(id=key,label=key,kind=kind,out='text',config=config,x=len(g['nodes'])*250,y=120))
        path = self.tmp/'plan.json'
        path.write_text(json.dumps(g))
        results=[]
        for executable in (self.runner, self.cli):
            data=self.call('validate','--graph',path,'--json',executable=executable)
            results.append(json.loads(data))
            item, = results[-1]['plan']['destinations']
            self.assertEqual((item['node'],item['line'],item['source'],item['blocked']),('save',3,'note',True))
            summary=self.call('validate','--graph',path,'--summary',executable=executable)
            self.assertIn(b'Cannot start  save  line 3',summary)
            self.assertNotIn(b'PreviouslyCreated',summary)
            segment=json.loads(self.call('run-to-plan','--graph',path,'--target','note','--json',executable=executable))
            self.assertNotIn('destinations',segment['plan'])
            self.assertEqual(segment['plan']['expanded'],2)
        self.assertEqual(*results)

    def test_required_route_is_visible_in_both_distributions(self):
        g = dict(name='Brief', version='1.0.0', format=1, packages={}, edges=[], nodes=[])
        for key, kind, config in [('flag','input',{}), ('join','agent',dict(prompt='Private plan',fields=['report'])),
                                  ('ready','check',dict(op='result',arg=''))]:
            g['nodes'].append(dict(id=key, label=key, kind=kind, config=config, x=250*len(g['nodes']), y=120,
                                   out='boolean' if key == 'flag' else 'object'))
        g['edges'] = [{'from':'flag','to':'join','type':'boolean','when':'only-'+choice,'port':'if'+choice}
                      for choice in ('true','false')]
        g['edges'].append({'from':'join','to':'ready','type':'object','when':'always','port':'result'})
        path = self.tmp/'needs-result.json'
        path.write_text(json.dumps(g))
        results = []
        for exe in (self.runner, self.cli):
            results.append(json.loads(self.call('validate','--graph',path,'--json',executable=exe)))
            item, = results[-1]['plan']['resultRoutes']
            self.assertEqual((item['node'], item['conflict'], item['flag'], item['blocked']),
                             ('ready','join','flag',True))
            message = self.call('validate','--graph',path,'--summary',executable=exe)
            self.assertIn(b'Cannot start  ready  join requires flag',message)
            self.assertNotIn(b'Cycle passed',message)
            self.assertNotIn(b'Private plan',message)
        self.assertEqual(*results)

    def test_validate_rehearse_pin_and_run_to_here(self):
        v = json.loads(self.call('validate', '--graph', TITLE, '--json'))
        self.assertEqual(v, json.loads(self.call('pin', '--graph', TITLE, '--json')))
        self.assertEqual(v['plan']['expanded'], 8)
        self.assertEqual(v['effects'], [])
        sim = json.loads(self.call('rehearse', *self.arg, '--json'))
        self.assertEqual(sim['status'], 'completed')
        self.assertFalse(sim['simulated'])
        scoped = json.loads(self.call('run-to-plan', '--graph', TITLE, '--target', 'headline', '--json'))
        self.assertLess(scoped['plan']['expanded'], 8)
        self.assertEqual(scoped['originalDigest'], v['digest'])
        self.assertIn(b'clauck-run', self.call('--help'))
        self.assertNotIn(b'--send-codex', self.call('--help'))
        self.assertNotIn(b'--task-only', self.call('--help'))

    def test_named_graph_does_not_wait_for_inherited_stdin(self):
        tools = [(self.runner, [])]
        if os.name == 'posix':
            tools.append((self.cli, ['--home', self.tmp / 'private']))
        for tool, options in tools:
            for op in ('validate', 'pin'):
                with self.subTest(tool=tool.name, op=op):
                    cmd = [sys.executable, '-I', '-S', '-B', tool, op, '--graph', TITLE, '--json', *options]
                    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, cwd=self.tmp, env=self.env) as p:
                        try:
                            p.wait(timeout=10)  # Keep the parent end open until the command finishes.
                        except subprocess.TimeoutExpired:
                            p.kill()
                            self.fail('The named graph command waited for stdin.')
                        out, err = p.communicate(timeout=5)
                        self.assertEqual((p.returncode, err), (0, b''))
                        self.assertEqual(json.loads(out)['plan']['expanded'], 8)
                    rejected = self.call(op, '--graph', TITLE, '--input', '-', *options, '--json-errors',
                                         code=1, executable=tool)
                    self.assertIn(b'--graph', rejected)
                    request = json.dumps({'graph': json.loads(TITLE.read_bytes())}).encode()
                    piped = self.call(op, '--json', *options, data=request, executable=tool)
                    self.assertEqual(json.loads(piped), json.loads(out))

    @unittest.skipUnless(os.name == 'posix', 'Use the interpreter on Windows')
    def test_executable_launchers(self):
        # Also exercise the documented Python launcher above on every platform.
        env = dict(self.env, PATH=str(Path(sys.executable).parent) + os.pathsep + os.defpath)
        if subprocess.run(['/usr/bin/env', '-S', 'python3 -V'], capture_output=True,
                          env=env, timeout=10).returncode:
            self.skipTest('Use python3 -I -S -B on systems without env -S')
        for tool, label in ((self.runner, b'Clauck Runner'), (self.cli, b'Clauck CLI')):
            tool.chmod(0o700)
            result = subprocess.run([tool, '--version'], capture_output=True,
                                    env=env, cwd=self.tmp, timeout=10)
            self.assertEqual((result.returncode, result.stderr), (0, b''))
            self.assertTrue(result.stdout.startswith(label))

    def test_no_workspace_network_process_or_posix_lock_needed(self):
        # Exercise the actual ZIP importer while blocking POSIX locking and any side effects.
        script = r'''
import os, runpy, sys
sys.modules['fcntl'] = None
def trap(kind, args):
    if kind.startswith(('socket.', 'subprocess.', 'os.system', 'os.mkdir', 'os.exec', 'os.spawn')):
        raise AssertionError(kind)
    if kind == 'open' and (args[2] or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
        raise AssertionError('write')
sys.addaudithook(trap)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
'''
        data = self.call(script, self.runner, 'run', *self.arg, '--json', executable='-c')
        self.assertEqual(json.loads(data)['status'], 'completed')

    @unittest.skipUnless(os.name == 'posix', 'The full CLI requires POSIX file locks')
    def test_full_cli_matches_and_mcp_lists_only_eligible_tools(self):
        self.assertIn(b'Clauck CLI', self.call('--version', executable=self.cli))
        self.assertEqual(self.call('run', *self.arg, '--stable', '--json', executable=self.cli),
                         self.call('run', *self.arg, '--stable', '--json'))
        home = self.tmp / 'private'
        full = ['--home', home, '--json']
        self.assertEqual(json.loads(self.call('validate', '--graph', TITLE, *full, executable=self.cli)),
                         json.loads(self.call('validate', '--graph', TITLE, '--json')))
        self.assertIn(b'decision-brief', self.call('catalog-search', *full, data=b'{}', executable=self.cli))
        self.assertEqual(json.loads(self.call('logs', *full, executable=self.cli))['batches'], [])
        missing = self.call('logs', 'missing', '--home', home, '--json-errors', executable=self.cli, code=1)
        self.assertIn(b'Choose one import', missing)
        retained = json.loads(self.call('run', *self.arg, *full, executable=self.cli))
        self.assertTrue((home / 'runs' / (retained['id'] + '.json')).is_file())
        requests = [
            dict(jsonrpc='2.0', id=1, method='initialize',
                 params=dict(protocolVersion='2025-11-25', capabilities={}, clientInfo=dict(name='test', version='1'))),
            dict(jsonrpc='2.0', method='notifications/initialized', params={}),
            dict(jsonrpc='2.0', id=2, method='tools/list', params={}),
            dict(jsonrpc='2.0', id=3, method='tools/call',
                 params=dict(name='studio_validate', arguments=dict(graph=json.loads(TITLE.read_bytes()))))]
        raw = b''.join(json.dumps(r).encode() + b'\n' for r in requests)
        frames = {r['id']: r['result'] for r in map(json.loads, self.call(
            'mcp', '--home', home, data=raw, executable=self.cli).splitlines())}
        names = {tool['name'] for tool in frames[2]['tools']}
        self.assertTrue({'studio_validate', 'studio_transfer-verify', 'studio_run-to-plan'} <= names)
        self.assertTrue({'studio_status', 'studio_transfer-preview', 'studio_schedule-enroll',
                         'studio_approved-text', 'studio_find-input', 'studio_fork-preview', 'studio_fork-stage'}.isdisjoint(names))
        self.assertEqual(frames[3]['structuredContent']['digest'], retained['digest'])


if __name__ == '__main__':
    unittest.main()
