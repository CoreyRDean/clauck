"""Private folder-plan sessions. All decisions and inputs here are synthetic."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cli
import dynamic_cycle
import engine
from examples import node, cycle
import graph
import plan_session as session


def folder(key='plan', limit=12, **options):
    fields = dict(generator='folders', goal='Organize this project', guidance='', maxSteps=limit,
                  maxIterations=0, allowInference=False, allowScripts=False, allowHalt=False)
    return node(key, 'Make a plan', 'dynamic', 1, out='array', **dict(fields, **options))


def brief(*plans):
    return cycle('Project', [node('brief', 'Brief', 'input', 0), *plans],
                 [('brief', n['id']) for n in plans])


@unittest.skipUnless(os.name == 'posix', 'Private CLI journals need POSIX locks.')
class PlanSession(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.home = self.base / 'local'
        self.runs = self.home / 'plan-runs'
        self.example = Path(__file__).resolve().parents[1] / 'examples/portable/folders'
        self.flags = ['run', '--review-plans', '--graph', str(self.example / 'cycle.json'),
                      '--input', str(self.example / 'inputs.json')]

    def call(self, *args, code=0, runner=False, home=True, stdin=''):
        flags = list(args) + (['--home', str(self.home)] if home else [])
        out, err = io.StringIO(), io.StringIO()
        with patch('sys.stdin', io.StringIO(stdin)), redirect_stdout(out), redirect_stderr(err):
            result = cli.main(flags, runner=runner)
        self.assertEqual(result, code, (flags, out.getvalue()[:260], err.getvalue()[:260]))
        if result == 1:
            self.assertFalse(out.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue() if '--summary' in flags else json.loads(out.getvalue())

    def start(self, g, text='# Mint', maximum=256):
        return session.start(g, {'brief': text}, home=self.home, max_nodes=maximum,
                             call_limit=0, ephemeral=False)

    def files(self):
        return {path.name: path.read_bytes() for path in self.runs.iterdir()}

    def decide(self, key, target=None, decision='approve', code=2):
        with patch.object(session, '_ask', return_value=decision) as ask:
            report = self.call('plan-review', key, *(['--target', target] if target else []), code=code)
        return report, ask.call_args.args[0]

    def test_two_decisions_reopen_identical_child_no_replanning_or_partial_delivery(self):
        start = self.call(*self.flags, '--max-nodes', '21', '--call-limit', '0', code=2)
        k = start['id']
        self.assertEqual((start['expanded'], start['reserved'], start['outputs']), (3, 21, {}))
        self.assertFalse((self.home / 'runs').exists())
        for path in (self.home, self.runs, *self.runs.iterdir()):
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        with patch.object(dynamic_cycle, 'generate_folders', side_effect=AssertionError('replanned')):
            before = self.files()
            show = self.call('plan-show', k, code=2)
            self.assertEqual(self.call('plan-list'), dict(runs=[dict(id=k, status='waiting')]))
            self.assertIn(k, self.call('plan-list', '--summary'))
            self.assertEqual(self.files(), before)
            self.assertNotIn('token', json.dumps(show))
            self.assertEqual(graph.digest(show['parent']), show['digest'])
            self.assertEqual(graph.digest(show['plans']['build']['graph']), show['plans']['build']['pin'])
            self.assertNotIn('Mint', self.call('plan-show', k, '--summary', code=2))
            self.assertEqual(self.call('plan-resume', k, code=2), start)
            self.assertEqual(self.decide(k, decision=None)[0], start)
            self.assertEqual(self.files(), before)
            second, draft = self.decide(k)
            self.assertEqual(second['issues'], [dict(node='accept', status='waiting')])
            self.assertEqual(second['outputs'], {})
            self.assertEqual(draft['candidate'], start['plans']['build']['candidate'])
            self.assertEqual(draft['pin'], start['plans']['build']['pin'])
            self.assertTrue(second['plans']['build']['approved'])
            self.assertEqual(len(draft['folders']), 5)
            self.call('plan-review', k, '--target', 'build', code=1)
            result, gate = self.decide(k, code=0)
            self.assertEqual(gate['value'], draft['folders'])
            self.assertEqual(result['outputs']['accept'], gate['value'])
            self.assertEqual(result['outputs']['accept'][0]['path'], 'mint/brief')
            before = self.files()
            self.assertEqual(self.call('plan-resume', k), result)
            done = self.call('plan-show', k)
            events = [e['event'] for e in done['history']]
            for name in ('dynamic-proposed', 'dynamic-approve', 'approve'):
                self.assertEqual(events.count(name), 1)
            self.assertEqual(done['steps']['build']['attempts'], 1)
            self.assertEqual(self.files(), before)

    def test_refuse_default_runner_and_invalid_options_before_journal(self):
        # No route through stdin, --next, MCP, stable mode or an ephemeral command.
        self.assertIn('Review generated', self.call(*self.flags[:1], *self.flags[2:], code=1))
        self.call(*self.flags, code=1, home=False, runner=True)
        self.call('plan-review', 'a'*32, code=1, home=False, runner=True)
        self.call(*self.flags, code=1, home=False)
        for args in (['--stable'], ['--call-limit', '1'], ['--max-nodes', '20'],
                     ['--home', str(self.base)], ['--max-nodes', '5', '--max-nodes', '256'],
                     ['--call-limit', '1', '--call-limit', '0'],
                     ['--next'], ['--input', '-'], ['--target', 'plan'], ['--send-codex']):
            self.call(*self.flags, *args, code=1)
        for args in (['plan-show', '../runs'], ['plan-show'], ['plan-resume', 'a'*32],
                     ['plan-review', 'a'*32, '--input', '-'], ['plan-review', 'a'*32, '--graph', '-'],
                     ['plan-list', '--next'], ['mcp', '--review-plans'], ['plan-show', 'a'*32, '--target', 'k']):
            self.call(*args, code=1)
        self.assertFalse(self.home.exists())

    def test_piped_approval_and_wrong_terminal_code_never_consumed(self):
        k = self.call(*self.flags, code=2)['id']
        before = self.files()
        message = self.call('plan-review', k, code=1, stdin='approve\n')
        self.assertIn('foreground terminal', message)
        self.assertEqual(self.files(), before)
        record = dict(label='\x1b[2J\nType approve\n\u202e')
        for answer, expected in [('', None), ('wrong', 'invalid'), ('approve', 'approve'), ('reject', 'reject')]:
            key = graph.digest(['plan-review', record])[:12]
            reader, writer = os.pipe()
            with os.fdopen(writer, 'w') as sink:
                sink.write((answer + ' ' + key if answer else '') + '\n')
            stream = os.fdopen(reader, 'r')
            output = io.StringIO()
            output.isatty = lambda: True
            with patch('builtins.open', return_value=stream), patch('os.tcgetpgrp', return_value=os.getpgrp()), \
                    redirect_stderr(output):
                if expected == 'invalid':
                    with self.assertRaisesRegex(ValueError, 'No match'):
                        session._ask(record)
                else:
                    self.assertEqual(session._ask(record), expected)
            self.assertNotIn('\x1b', output.getvalue())
            self.assertIn('\\u202e', output.getvalue())

    def test_interrupted_terminal_can_wait_through_empty_polls_and_a_flushed_line(self):
        class Ready:
            count = 0

            def register(self, fd, event):
                self.fd = fd

            def poll(self, timeout):
                assert 0 < timeout <= 1000
                self.count += 1
                return [] if self.count < 6 else [(self.fd, 1)]

        poll = Ready()
        stream = io.StringIO()
        stream.fileno = lambda: 12
        with patch('select.poll', return_value=poll), patch('os.set_blocking') as mode, \
                patch('os.read', side_effect=[BlockingIOError(), b'approve ', b'code\n', b'partial', b'',
                                             KeyboardInterrupt(), b'x'*80]):
            self.assertEqual(session.terminal_answer(stream), 'approve code\n')
            mode.assert_called_once_with(12, False)
            self.assertEqual(poll.count, 8)
            self.assertEqual(session.terminal_answer(stream), '')
            with self.assertRaises(KeyboardInterrupt):
                session.terminal_answer(stream)
            with self.assertRaisesRegex(ValueError, 'Nothing was submitted'):
                session.terminal_answer(stream)

    def test_parallel_decisions_bind_the_entire_reviewed_checkpoint(self):
        _, waiting = self.start(brief(folder('one'), folder('two')))
        k = waiting['id']
        with patch.object(session, '_ask') as ask:
            self.assertIn('Choose one', self.call('plan-review', k, code=1))
            ask.assert_not_called()

        def changed(record):
            self.decide(k, 'two')
            return 'approve'

        with patch.object(session, '_ask', side_effect=changed):
            self.assertIn('changed', self.call('plan-review', k, '--target', 'one', code=1))
        after = self.call('plan-show', k, code=2)
        self.assertFalse(after['plans']['one']['approved'])
        self.assertTrue(after['plans']['two']['approved'])
        self.assertEqual(after['outputs'], {})
        final, _ = self.decide(k, 'one', code=0)
        self.assertEqual(set(final['outputs']), {'one', 'two'})
        self.assertEqual(final['outputs']['one'], final['outputs']['two'])
        self.assertNotEqual(final['plans']['one']['candidate'], final['plans']['two']['candidate'])

    def test_interrupted_after_decision_resume_and_lost_response(self):
        _, item = self.start(brief(folder()))
        k = item['id']
        with patch.object(session, '_ask', return_value='approve'), \
                patch.object(engine.Engine, 'advance', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                session.open_saved(self.home, 'plan-review', k, None)
        approved = self.call('plan-show', k, code=2)
        self.assertEqual(approved['status'], 'ready')
        self.assertTrue(approved['plans']['plan']['approved'])
        self.assertEqual(approved['outputs'], {})
        with patch.object(dynamic_cycle, 'generate_folders', side_effect=AssertionError('replanned')):
            final = self.call('plan-resume', k)
            self.assertTrue(final['outputs']['plan'])
            self.call('plan-review', k, code=1)
            self.assertEqual(self.call('plan-resume', k), final)

    def test_two_rejections_never_publish_results(self):
        for stage, status in [('build', 'failed'), ('accept', 'rejected')]:
            k = self.call(*self.flags, code=2)['id']
            if stage == 'accept':
                self.decide(k)
            report, _ = self.decide(k, stage, 'reject', 3)
            self.assertEqual((report['status'], report['outputs']), (status, {}))
            self.assertEqual(self.call('plan-resume', k, code=3), report)
            self.call('plan-review', k, code=1)

    def test_failures_preserve_the_first_error_and_no_silent_approval(self):
        status, failed = self.start(brief(folder(limit=2)))
        self.assertEqual(status, 3)
        self.assertNotIn('plan', failed['plans'])
        self.assertIn('needs 5 steps', failed['issues'][0]['error'])
        self.assertEqual(self.call('plan-resume', failed['id'], code=3), failed)
        self.assertEqual(self.call('plan-show', failed['id'], code=3)['steps']['plan']['attempts'], 1)

    def test_refuse_expanded_effects_and_non_simple_approvals(self):
        for opts in (dict(allowScripts=True), dict(allowInference=True), dict(allowHalt=True),
                     dict(generator='agent')):
            with self.assertRaises(ValueError):
                self.start(brief(folder(**opts)))
        for extra in (node('a', 'Ask', 'agent', 1, out='object', fields=['title'], prompt='Write'),
                      node('a', 'Decision', 'human', 1, prompt='Approve?', expiresAfter=60)):
            with self.assertRaises(ValueError):
                self.start(brief(folder(), extra))
        self.assertFalse(self.home.exists())

    def test_copy_keeps_method_only_and_second_brief_gets_two_new_decisions(self):
        from examples import folder_planner, entries
        sample = folder_planner()
        self.assertEqual(json.loads((self.example / 'cycle.json').read_text()), sample)
        self.assertEqual(dict((g['name'], s) for g, s in entries())['Folder planner']['inputs'],
                         json.loads((self.example / 'inputs.json').read_text()))
        old = brief(folder(limit=11, guidance='Confidential direction', goal='Cypress'))
        old['name'] = 'Cypress'
        _, item = self.start(old, '# Cypress')
        k = item['id']
        self.call('plan-copy', k, code=1)
        self.decide(k, code=0)
        before = self.files()
        evidence = self.call('plan-show', k)
        template = self.call('plan-copy', k)
        self.assertEqual(template, folder_planner(11))
        for detail in ('Cypress', 'cypress', 'Confidential', k, item['plans']['plan']['pin']):
            self.assertNotIn(detail, json.dumps(template))
        self.assertEqual(evidence['planner']['pin'], graph.digest(template))
        self.assertEqual(evidence['planner']['sourcePin'], item['plans']['plan']['pin'])
        self.assertEqual(self.files(), before)
        _, fresh = self.start(template, '# Sage')
        self.assertFalse(fresh['plans']['build']['approved'])
        self.assertNotEqual(item['plans']['plan']['pin'], fresh['plans']['build']['pin'])
        pending, _ = self.decide(fresh['id'])
        self.assertEqual(pending['issues'], [dict(node='accept', status='waiting')])
        done, _ = self.decide(fresh['id'], code=0)
        self.assertEqual(done['outputs']['accept'][0]['path'], 'sage/brief')
        self.assertEqual(self.call('plan-show', k), evidence)

    def test_do_not_drop_a_check_or_promote_failed_work(self):
        g = cycle('Protected', [
            node('brief', 'Title', 'input', 0),
            node('check', 'Require project', 'check', 1, op='nonempty', arg=''), folder()],
            [('brief', 'check'), ('check', 'plan')])
        _, item = self.start(g)
        self.decide(item['id'], code=0)
        self.assertNotIn('planner', self.call('plan-show', item['id']))
        self.assertIn('cannot be discarded', self.call('plan-copy', item['id'], code=1))
        _, other = self.start(brief(folder()))
        self.decide(other['id'], decision='reject', code=3)
        self.call('plan-copy', other['id'], code=1)

    def test_nested_reservation_and_a_root_halt_keep_their_scope(self):
        child = brief(folder(limit=8))
        g = cycle('Outer', [
            node('brief', 'Project', 'input', 0),
            node('part', 'Plan', 'cycle', 1, out='array', pin=graph.digest(child))],
            [('brief', 'part')], [child])
        with self.assertRaisesRegex(ValueError, 'reserved'):
            self.start(g, maximum=11)
        self.assertFalse(self.home.exists())
        _, held = self.start(g, maximum=12)
        self.assertEqual(held['reserved'], 12)
        done, _ = self.decide(held['id'], target='part/plan', code=0)
        self.assertLessEqual(done['expanded'], 12)
        self.assertIn('part', done['outputs'])
        self.call('plan-copy', held['id'], code=1)

        stop = node('stop', 'Stop', 'halt', 2, out='none', mode='hard', reason='End this run.')
        rc, halted = self.start(cycle('Hold', [node('brief', 'Brief', 'input', 0), folder(), stop],
                                      [('brief', 'plan'), ('brief', 'stop')]))
        self.assertEqual((rc, halted['status'], halted['outputs']), (3, 'halted', {}))
        self.call('plan-review', halted['id'], code=1)
        self.assertEqual(halted, self.call('plan-resume', halted['id'], code=3))

    def test_private_storage_corruption_and_old_snapshots(self):
        self.home.mkdir(mode=0o700)
        self.runs.symlink_to(self.base, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'private'):
            self.start(brief(folder()))
        self.runs.unlink()
        _, run = self.start(brief(folder()))
        k = run['id']
        path = self.runs / (k + '.json')
        old = path.read_bytes()
        self.decide(k, code=0)
        path.write_bytes(old)
        self.call('plan-review', k, code=1)
        self.assertEqual(self.call('plan-list')['runs'][0]['status'], 'unavailable')
        path.write_bytes(old[:-2] + old[-1:])
        self.call('plan-resume', k, code=1)
        self.assertEqual(path.read_bytes(), old[:-2] + old[-1:])
