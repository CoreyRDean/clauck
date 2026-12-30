"""Exercise the installed CLI layout against synthetic histories only."""
import importlib.util
from importlib.machinery import SourceFileLoader
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
LIB = REPO / 'lib'
SPEC = importlib.util.spec_from_file_location('dag_runner', LIB / 'dag-runner.py')
dag = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dag)
history = dag.log_history
STAMP = '20260522T170000Z'


class LogLayout(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='mixed history ')
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / '.clauck'
        self.logs = self.root / 'logs'
        self.cli = self.home / '.local/bin/clauck'
        self.cli.parent.mkdir(parents=True)
        self.logs.mkdir(parents=True)
        for module in ('log_history.py', 'sizing.py'):
            shutil.copyfile(LIB / module, self.root / module)
        shutil.copyfile(LIB / 'clauck', self.cli)

    def run_cli(self, *args, status=0):
        p = subprocess.run(['/usr/bin/python3', '-I', '-B', str(self.cli), *args],
                           cwd=self.home, env={'HOME': str(self.home), 'PATH': '/usr/bin:/bin'},
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
        self.assertEqual(p.returncode, status, p.stderr)
        return p.stderr if status else p.stdout

    def seed(self, folder, job, pid, mtime, body='--- exit_code=0 ===\n'):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f'{job}-{STAMP}-{pid}.log'
        path.write_text(body)
        os.utime(path, (mtime, mtime))
        return path

    def test_combined_mtime_order_exact_names_cost_and_trace(self):
        job = 'batch [a]*'
        body = '{"total_cost_usd":0.25,"terminal_reason":"completed"}\n--- exit_code=0 ===\n'
        old = self.seed(self.root, job, 9, 20, 'old\n' + body)
        new = self.seed(self.logs, job, 10, 30, 'new\n' + body)
        first = self.seed(self.logs, job, 11, 10, 'first\n' + body)
        self.seed(self.logs, 'batch a', 12, 40, body)
        self.seed(self.root, job + '-2', 13, 50, body)
        before = {p: p.read_bytes() for p in self.root.rglob('*.log')}
        self.assertEqual(history.list_logs(self.root, job), [new, old, first])
        self.assertEqual(self.run_cli('logs', job, '--show', '2'), 'old\n' + body)
        self.assertEqual(self.run_cli('trace', STAMP + '-10'), 'new\n' + body)
        out = self.run_cli('history', job, '--all')
        self.assertEqual([line.split()[0] for line in out.splitlines() if STAMP in line],
                         [STAMP + '-' + str(i) for i in (10, 9, 11)])
        self.assertIn('0.7500', self.run_cli('cost', job, '--all'))
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob('*.log')}, before)

    def test_all_dag_layouts_with_same_named_real_job(self):
        header = f'=== dag-runner start: pair @ {STAMP} ===\ninvocation_id=old\npid={os.getpid()}\n'
        flat = self.seed(self.root, 'pair-dag', 1, 30, header + '{"total_cost_usd":4.0}\n')
        job = self.seed(self.root, 'pair-dag', 2, 10)
        earlier = self.seed(self.root / '.dag-logs', 'pair', 3, 20)
        stale = self.seed(self.logs / 'dag', 'pair', 4, 40, 'pid=99999999\n')
        self.assertEqual(history.list_logs(self.root, 'pair', dag=True), [stale, flat, earlier])
        self.assertEqual(history.list_logs(self.root, dag=True), [stale, flat, earlier])
        self.assertEqual(history.list_logs(self.root, 'pair-dag'), [job])
        self.assertEqual(history.list_logs(self.root), [job])
        self.assertIn('no log data', self.run_cli('cost', '--all'))
        loader = SourceFileLoader('logs_cli', str(self.cli))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader('logs_cli', loader))
        with patch.dict(os.environ, HOME=str(self.home)):
            loader.exec_module(module)
        self.assertEqual(module._active_dag_log('pair'), flat)
        self.assertIsNone(module._active_log('../pair'))

    def test_dead_dag_follow_prints_once_and_active_job_takes_priority(self):
        self.seed(self.root / '.dag-logs', 'pair', 3, 20, 'pid=99999999\nstale\n')
        self.assertIn('stale', self.run_cli('logs', 'pair', '--follow'))
        self.seed(self.root, 'pair', 1, 40, 'abandoned\n')
        active = self.seed(self.logs, 'pair', os.getpid(), 30, 'live\n')
        lock = self.root / '.state/pair.lock.d'
        lock.mkdir(parents=True)
        (lock / 'pid').write_text(str(os.getpid()))
        out = self.run_cli('logs', 'pair')
        self.assertIn(str(active), next(line for line in out.splitlines() if '[active]' in line))

    def test_path_aliases_and_ambiguous_trace(self):
        old = self.seed(self.root, 'task', 3, 10)
        self.seed(self.logs, 'task', 3, 20)
        self.assertIn('ambiguous', self.run_cli('trace', STAMP + '-3', status=1))
        self.assertIn('no log found', self.run_cli('trace', '*', status=1))
        (self.logs / f'task-{STAMP}-4.log').symlink_to(old)
        self.assertEqual(len(history.list_logs(self.root)), 2)
        self.logs.rename(self.root / 'other')
        self.logs.symlink_to(self.root / 'other')
        self.assertEqual(history.list_logs(self.root), [old])
        for job in ('../task', '.', '..', 'a/b', 'bad\nname'):
            self.assertEqual(history.list_logs(self.root, job), [])
            with self.assertRaises(ValueError):
                history.create(self.logs, job, STAMP, 1)

    def test_dag_retention_preserves_live_legacy_and_unrelated_files(self):
        folder = self.logs / 'dag'
        live = self.seed(folder, 'a', os.getpid(), 1)
        old = self.seed(self.root / '.dag-logs', 'a', 4, 1)
        other = self.seed(folder, 'a-2', 2, 1)
        decoy = self.seed(folder, 'a', 3, 0)
        decoy.unlink()
        decoy.symlink_to(old)
        expired = self.seed(folder, 'a', 99999999, 2)
        with patch.object(history, '_KEEP', 2):
            self.seed(folder, 'a', 99999998, 3)
            history.create(folder, 'a', STAMP, 99999997, dag=True)
        self.assertFalse(expired.exists())
        self.assertTrue(decoy.is_symlink())
        self.assertTrue(all(p.exists() for p in (old, live, other)))

    def test_terminal_markers_and_help(self):
        self.seed(self.root, 'sample', 4, 10, '--- preflight_fail: prompt missing ===\n')
        self.seed(self.logs, 'sample', 5, 11, '--- noop_skip: already running ===\n')
        for command in ('history', 'logs'):
            out = self.run_cli(command, 'sample')
            self.assertIn('preflight_fail', out)
            self.assertIn('noop_skip', out)
            self.assertNotIn('[active]', out)
        self.assertIn('~/.clauck/logs/', self.run_cli('--help'))

    def test_dag_writer_and_receipt_are_scoped_to_new_folder(self):
        with patch.object(dag, 'DAG_LOGS_DIR', self.logs / 'dag'), patch.object(dag, 'JOBS_DIR', self.root):
            logger = dag.DagLogger('pair', 'invocation')
            logger.finalize(0)
            self.assertEqual(history.list_logs(self.root, 'pair', dag=True), [logger.log_path])
            self.assertIn('--- exit_code=0 ===', logger.log_path.read_text())
            body = (f'=== scheduled-job start: pair @ {STAMP} ===\nstage=init\nattempt=match\n'
                    '--- prompt body (claude -p stdout follows) ---\n'
                    '{"result":"right","total_cost_usd":0.5}\n--- exit_code=0 ===\n')
            stale = self.seed(self.root, 'pair', 7, 20, body.replace('right', 'wrong'))
            receipt = f'clauck-log:match:{stale.name}\n'.encode()
            with self.assertRaises(FileNotFoundError):
                dag._extract_job_result('pair', 'match', receipt, 0)
            new = self.seed(self.logs, 'pair', 7, 10, body)
            self.assertEqual(dag._extract_job_result('pair', 'match', receipt, 0),
                             (str(new), 'right', 0.5))
            with self.assertRaises(ValueError):
                dag._extract_job_result('pair', 'match', receipt * 2, 0)
            logger.log_path.unlink()
            logger.log_path.symlink_to(stale)
            with self.assertRaises(OSError):
                logger.log('replacement')
            self.assertEqual(stale.read_text(), body.replace('right', 'wrong'))

    def test_peek_and_scheduler_paths_across_upgrade(self):
        old = self.root / '.scheduler-dispatch.log'
        old.write_text('old')
        paths = [old, self.seed(self.root, 'job', 1, 1),
                 self.seed(self.root / '.dag-logs', 'job', 2, 2)]
        cursors = {}
        self.assertEqual(list(history.updates(self.root, cursors, initial=True)), [])
        for path in paths:
            with path.open('a') as f:
                f.write('next')
        with history.service(self.root) as f:
            f.write(b'next')
        paths.append(self.logs / 'scheduler/dispatch.log')
        paths.append(self.seed(self.logs, 'job', 3, 3, 'next'))
        paths.append(self.seed(self.logs / 'dag', 'job', 4, 4, 'next'))
        self.assertEqual(dict(history.updates(self.root, cursors)), dict.fromkeys(paths, 'next'))
        self.assertEqual(list(history.updates(self.root, cursors)), [])
        with history.service(self.root, rotate=1) as f:
            f.write(b'rotated')
        self.assertEqual(dict(history.updates(self.root, cursors)), {paths[3]: 'rotated'})
        template = REPO / 'templates/com.USERNAME.claude-scheduler.plist'
        plist = plistlib.loads(template.read_bytes())
        for key, name in [('StandardOutPath', 'stdout'), ('StandardErrorPath', 'stderr')]:
            with history.service(self.root, name):
                pass
            self.assertEqual(Path(plist[key].replace('__HOME__', str(self.home))),
                             self.logs / 'scheduler' / (name + '.log'))
        self.assertEqual(old.read_text(), 'oldnext')
