"""Synthetic histories and captured dispatch requests. Never run a job or installer."""
from contextlib import redirect_stderr, redirect_stdout
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from io import BytesIO, StringIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
STAMP = '20260701T120000Z'


def load(name):
    loader = SourceFileLoader('sample_' + name, str(ROOT / 'lib' / name))
    module = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class RuntimeHistory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        with patch.dict(os.environ, HOME=str(self.home)):
            self.cli = load('clauck')
            self.mcp = load('clauck-mcp')
            self.scheduler = load('scheduler.py')
        self.logs = self.scheduler.log_history
        self.root = self.home / '.clauck'
        self.root.mkdir()

    def test_prepare_preserves_both_dispatch_files(self):
        self.logs.prepare(self.root)
        service = self.root / 'logs' / 'scheduler'
        dispatch = service / 'dispatch.log'
        old = service / 'dispatch.log.1'
        old.write_bytes(b'previous')
        dispatch.write_bytes(b'current')
        with patch.object(self.logs, 'service', wraps=self.logs.service) as calls:
            self.logs.prepare(self.root)
            self.assertEqual([c.kwargs for c in calls.call_args_list], [{'rotate': None}] * 3)
        self.assertEqual((dispatch.read_bytes(), old.read_bytes()), (b'current', b'previous'))
        with self.logs.service(self.root, rotate=7) as file:
            file.write(b'+')
        with self.logs.service(self.root, rotate=7) as file:
            file.write(b'next')
        self.assertEqual((dispatch.read_bytes(), old.read_bytes()), (b'next', b'current+'))
        self.assertEqual(dispatch.stat().st_mode & 0o777, 0o600)

    def test_job_and_dag_placement_flat_history_and_exact_names(self):
        flat = self.root / f'notes-{STAMP}-11.log'
        flat.write_text('{"total_cost_usd": 1.25e-2}\n--- exit_code=0 ---\n')
        os.utime(flat, (10, 10))
        old = self.root / f'notes-dag-{STAMP}-13.log'
        old.write_text(f'=== dag-runner start: notes @ {STAMP} ===\n')
        os.utime(old, (12, 12))
        job, _ = self.logs.create(self.root / 'logs', 'notes', STAMP, 14)
        dag, _ = self.logs.create(self.root / 'logs' / 'dag', 'notes', STAMP, 15, dag=True)
        self.logs.append(job, '{"cost_usd": 0.50}')
        self.assertEqual(self.logs.list_logs(self.root, 'notes'), [job, flat])
        self.assertEqual(self.logs.list_logs(self.root, 'notes', dag=True), [dag, old])
        self.assertEqual(self.logs.list_logs(self.root, 'note'), [])
        self.assertEqual(self.cli._parse_log_summary(flat)['cost_usd'], .0125)
        with redirect_stdout(StringIO()) as output:
            self.cli.cmd_logs('notes')
            self.cli.cmd_history('notes')
            self.cli.cmd_cost('notes', all_time=True)
        for word in ('[incomplete]', '0.0125', '0.5000', '0.5125'):
            self.assertIn(word, output.getvalue())
        self.assertNotIn('[active]', output.getvalue())
        self.assertTrue(flat.exists() and old.exists())

    def test_malformed_cost_never_becomes_spend(self):
        self.assertEqual(self.cli._log_amount('{"total_cost_usd":0,"cost_usd":5}'), 0)
        for text in ('{"nested":{"cost_usd":1}}', '{"total_cost_usd":1.2.3}',
                     '{"cost_usd":true}', '{"cost_usd":1e999}', '{"cost_usd":-1}'):
            self.assertIsNone(self.cli._log_amount(text))

    def test_linked_cleanup_does_not_select_a_target(self):
        outside = self.home / 'other'
        outside.mkdir()
        stale = outside / 'other.json'
        stale.write_text('{}')
        os.utime(stale, (1, 1))
        (self.root / '.broken').symlink_to(outside)
        state = self.root / '.state/.dag-invocations'
        state.mkdir(parents=True)
        (state / 'alias.json').symlink_to(stale)
        os.link(stale, state / 'copy.json')
        with patch.object(os, 'unlink') as unlink:
            self.scheduler._cleanup_stale_tombstones()
            unlink.assert_not_called()
        self.assertEqual(stale.read_text(), '{}')

    def test_no_background_apply_or_malformed_opt_in(self):
        scheduler = self.scheduler
        with patch.object(scheduler, 'UPDATE_CHECK', self.home), patch.object(
                scheduler.subprocess, 'Popen') as launch:
            for setting in ('false', True, {'enabled': 'false'}, {'enabled': 1},
                            {'enabled': True, 'channel': 'local'},
                            {'enabled': True, 'check_interval_seconds': False}):
                with patch.object(scheduler, 'load_config', return_value={'auto_update': setting}):
                    scheduler.maybe_check_for_updates()
            scheduler.maybe_check_for_updates()
            launch.assert_not_called()
            with patch.object(scheduler, 'load_config', return_value={
                    'auto_update': {'enabled': True, 'auto_apply': True}}):
                scheduler.maybe_check_for_updates()
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[0], [str(self.home), '--quiet'])
            self.assertTrue(launch.call_args.kwargs['stderr'].closed)

    def test_dispatch_failure_is_not_a_cron_error(self):
        scheduler = self.scheduler
        jobs = [dict(name=name, cron='* * * * *', run_once=True, path='', cwd='',
                     max_turns=1, max_budget_usd=0, effort='low') for name in ('first','second')]
        log = BytesIO()
        disable = Mock()
        with patch.multiple(scheduler, discover_jobs=lambda: jobs, write_manifest=Mock(),
                            is_auto_disabled=lambda _: False, last_run=lambda _: 0,
                            set_last_run=Mock(), auto_disable=disable,
                            evaluate_external_triggers=lambda _: False,
                            _open_dispatch_log=Mock(side_effect=[ValueError('invalid log'), log])), \
                patch.object(scheduler.subprocess, 'Popen') as launch, \
                redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            scheduler.tick()
        self.assertIn('dispatch failed for first', err.getvalue())
        self.assertNotIn('bad cron', err.getvalue())
        self.assertIn('dispatched second', out.getvalue())
        self.assertNotIn('first', out.getvalue())
        launch.assert_called_once()
        self.assertTrue(log.closed)
        self.assertEqual(disable.call_args.args[0], 'second')

    def test_mcp_log_bounds(self):
        with patch.object(self.mcp, '_run', return_value='ok') as run:
            for key, value in [('last', 21), ('last', -1), ('last', 0), ('show', -1),
                               ('show', 0), ('show', True), ('show', 1.2)]:
                result = self.mcp._dispatch('get_logs', {'name': 'sample', key: value})
                self.assertTrue(result.startswith('error:'))
            run.assert_not_called()
            self.mcp._dispatch('get_logs', {'name': 'sample', 'last': 20, 'show': 1})
            run.assert_called_once_with('logs', 'sample', '--last', '20', '--show', '1')

    def test_background_hooks_and_preservation_boundaries(self):
        # Static guards only. Never execute the hook, installer or uninstaller.
        hook = (ROOT / 'plugins/clauck/hooks/sessionstart.sh').read_text()
        for text in ('nohup ', 'curl ', 'run_install_in_background', 'INSTALL_LOG='):
            self.assertNotIn(text, hook)
        updater = (ROOT / 'lib/update-check.sh').read_text()
        self.assertLess(updater.index('Quiet update checks cannot install'), updater.index('mkdir -p'))
        uninstall = (ROOT / 'uninstall.sh').read_text()
        self.assertLess(uninstall.index('Unsafe home directory'), uninstall.index('launchctl unload'))
        files = uninstall.split('FILES=(', 1)[1].split('\n)', 1)[0]
        for item in ('/logs', '.log"', 'clauck-mcp', '.dag-logs'):
            self.assertNotIn(item, files)
        self.assertIn('if [ "$WIPE" -eq 1 ]; then', uninstall)

    def test_rollover_keeps_exact_legacy_job_and_live_owner(self):
        log_dir = self.root / 'logs'
        first, _ = self.logs.create(log_dir, 'sample', STAMP, 3)
        second, _ = self.logs.create(log_dir, 'sample', STAMP, 4)
        old = self.root / f'sample-{STAMP}-5.log'
        old.write_bytes(b'old')
        os.utime(first, (1, 1))
        os.utime(second, (2, 2))
        self.assertEqual(self.logs._KEEP, 100)
        with patch.object(self.logs, '_KEEP', 1), patch.object(
                self.logs, '_alive', side_effect=lambda pid: pid == 3), patch.object(os, 'unlink') as remove:
            self.logs.create(log_dir, 'sample', STAMP, 6)
            remove.assert_called_once()
            self.assertEqual(remove.call_args.args, (second.name,))
            self.assertIn('dir_fd', remove.call_args.kwargs)
        self.assertEqual(old.read_bytes(), b'old')

    def test_dispatch_rotation_preserves_linked_archive(self):
        self.logs.prepare(self.root)
        service = self.root / 'logs' / 'scheduler'
        primary = service / 'dispatch.log'
        primary.write_bytes(b'old')
        linked = service / 'dispatch.log.1'
        linked.symlink_to(self.home / 'other')
        with self.assertRaisesRegex(ValueError, 'archive'):
            self.logs.service(self.root, rotate=1)
        self.assertTrue(linked.is_symlink())
        self.assertEqual(primary.read_bytes(), b'old')
