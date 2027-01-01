"""Script execution boundaries. Temporary journals, synthetic code, no provider."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import app
import audit
import bridge
import engine
import examples
import graph
import inspection
import local_script
import packet
import portable
import rehearsal
import schedules


def flow(language='bash', source='printf "%s:" "$1"; /bin/cat', **extra):
    config = dict(language=language, source=source, stdin='seed', argv=['seed'],
                  timeout=5, maxBytes=2048)
    config.update(extra)
    return examples.cycle('Local test', [
        examples.node('seed', 'Input', 'input', 0),
        examples.node('work', 'Run code', 'program', 1, **config),
        examples.node('trim', 'Trim', 'script', 2, op='trim', arg=''),
    ], [('seed','work'), ('work','trim')])


def repeated():
    child = flow('python', 'import sys\nprint(sys.stdin.read()+"!")')
    return examples.cycle('Repeat', [
        examples.node('seed', 'Input', 'input', 0),
        examples.node('again', 'Twice', 'repeat', 1, pin=graph.digest(child), limit=2)
    ], [('seed','again')], [child])


class Consent(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.studio = app.Studio(self.home, self.fail)
        self.addCleanup(self.studio.stop)
        self.service = self.studio.engine
        self.inputs = {'seed':'x $HOME * 🐈'}

    def window(self, op, **data):
        return self.studio.request(op, data, local_log=True)

    def read(self):
        self.studio.wait_for_work()
        return self.service.peek(self.rid, activity=True)

    def start(self, source, step=False):
        self.rid = self.window('start', graph=source, grants=[], inputs=self.inputs, step=step)['id']
        return self.read()

    def preview(self, key='work'):
        run = self.read()
        return self.window('program-preview', id=self.rid, node=key, expected=len(run['events']),
                           token=run['states'][key]['token'])

    @staticmethod
    def consent(preview):
        return dict({k:preview[k] for k in ('id','node','token','ticket','expected','material')},
                    confirmed=True)

    def execute(self, preview):
        self.window('program-run', **self.consent(preview))
        return self.read()

    def verify(self, run):
        self.assertEqual(run['status'], 'completed', self.studio.errors)
        with patch.object(local_script, 'invoke', side_effect=AssertionError('No historical execution')):
            audit.trace(run, engine._Plan(run['graph']))
            raw = packet.evidence(run)
            self.assertEqual(packet.verify(raw, packet.sha(raw))['journal.json'], graph.encode(run))

    def test_bash_stdin_argv_exact_consent_and_history(self):
        g = flow()
        with patch.object(local_script, 'invoke', side_effect=AssertionError('No implicit execution')):
            run = self.start(g)
            self.assertEqual(run['status'], 'waiting')
            self.assertEqual(run['states']['work']['attempts'], 0)
            self.assertEqual(inspection.summary(g)['programs'], ['work'])
            self.assertEqual(self.window('inbox')['items'][0]['mode'], 'program')
            p = self.preview()
            self.assertEqual((p['stdin'], p['argv']), (self.inputs['seed'], [self.inputs['seed']]))
            self.assertEqual(p['source'], g['nodes'][1]['config']['source'])
            self.assertEqual(p['versions'], {'seed':run['states']['seed']['version']})
            self.assertEqual(self.service.advance(self.rid), run)
            self.assertEqual(self.read(), run)
        done = self.execute(p)
        self.verify(done)
        self.assertEqual(done['states']['trim']['output'], self.inputs['seed']+':'+self.inputs['seed'])
        self.assertNotIn(p['ticket'], str(done))
        with self.assertRaises(ValueError):
            self.execute(p)
        for name, field in [('started','approval'), ('started','actor'), ('started','expected'),
                            ('waiting','candidate'), ('completed','scriptResult')]:
            modified = deepcopy(done)
            next(e for e in modified['events'] if e['node']=='work' and e['event']==name)[field] = 'bad'
            with self.assertRaises(ValueError):
                packet.evidence(modified)

        for field in ('attempt', 'expected'):
            modified = deepcopy(done)
            record = next(e for e in modified['events'] if e['node']=='work' and e['event']=='started')
            record[field] = True if field == 'attempt' else float(record[field])
            with self.assertRaises(ValueError):
                packet.evidence(modified)

    def test_named_arguments_and_stdin_follow_their_branches(self):
        for use, skipped_source in [('argv', False), ('stdin', False), ('argv', True), ('stdin', True),
                                    ('all', False), ('all', True)]:
            task = flow()
            task['nodes'][1]['config'].update(argv=['gate'] if use=='argv' else [], stdin='gate' if use=='stdin' else '@all')
            nodes = task['nodes'] + [examples.node('flag', 'Choice', 'input', 0, 300, 'boolean')]
            wires = [('seed','work'), ('work','trim')]
            if skipped_source:
                nodes.append(examples.node('passflag', 'Branch', 'script', 1, 300, 'boolean', op='identity', arg=''))
                wires += [('flag','passflag','branch','true'), ('passflag','work','gate')]
            else:
                wires += [('flag','work','gate','true')]
            g = examples.cycle('Conditional input', nodes, wires)
            self.inputs.update(flag=False)
            run = self.start(g)
            if use == 'all':
                self.assertEqual(graph.loads(self.preview()['stdin']), dict(seed=self.inputs['seed']))
            else:
                self.assertEqual(run['states']['work']['status'], 'skipped')
                self.assertEqual(run['states']['trim']['status'], 'skipped')
                self.verify(run)
            self.inputs.update(flag=True)
            self.start(g)
            peek = self.preview()
            self.assertEqual(peek['argv'], ['true'] if use=='argv' else [])
            if use=='stdin':
                self.assertEqual(peek['stdin'], 'true')
            self.verify(self.execute(peek))

    def test_invalid_arguments_never_generate_an_unusable_approval(self):
        config = flow()['nodes'][1]
        with patch.object(local_script, 'invoke', side_effect=AssertionError('No execution')):
            self.assertEqual(self.window('program-config', node=config, ports={'seed':'text'}), dict(ok=True))
            with self.assertRaises(ValueError):
                self.window('program-config', node=config, ports={})
            for text, why in [('bad\x00arg','null byte'), ('longer than 5 bytes', 'system limit')]:
                self.inputs['seed'] = text
                with patch.object(local_script, 'argument_limit', return_value=5):
                    run = self.start(flow())
                self.assertEqual(run['status'], 'failed')
                self.assertEqual(run['states']['work']['attempts'], 0)
                self.assertTrue(run['states']['work']['inputIssue'])
                self.assertIn(why, run['states']['work']['error'])
                self.assertEqual(self.window('inbox')['items'], [])
                with self.assertRaisesRegex(ValueError,'starting inputs'):
                    self.service._retry(run['states']['work'], '', '')

    def test_imported_repeat_requests_each_expanded_occurrence(self):
        g = graph.loads(graph.encode(repeated()))
        first, second = 'again:1/work', 'again:2/work'
        self.assertEqual(inspection.summary(g)['programs'], [first, second])
        self.start(g)
        p = self.preview(first)
        waiting = self.execute(p)
        self.assertEqual(waiting['status'], 'waiting')
        self.assertEqual(waiting['states'][second]['attempts'], 0)
        q = self.preview(second)
        self.assertNotEqual(p['material'], q['material'])
        self.assertEqual(q['stdin'], self.inputs['seed']+'!')
        with self.assertRaises(ValueError):
            self.execute(dict(q, ticket=p['ticket']))
        done = self.execute(q)
        self.verify(done)
        self.assertEqual(done['states']['again']['output'], self.inputs['seed']+'!!')

    def test_no_execution_by_offline_tools_grants_or_generic_human_actions(self):
        g = repeated()
        args = dict(graph=g, inputs=self.inputs, grants=[], occurrence='d'*32)
        with patch.object(local_script, 'invoke', side_effect=AssertionError('No execution')):
            self.assertEqual(rehearsal.preview(g, self.inputs)['status'], 'blocked')
            with self.assertRaisesRegex(ValueError, 'Script'):
                portable.run(g, self.inputs)
            for actor in ('cli','mcp'):
                session = bridge.Session(self.home, actor=actor)
                with self.assertRaisesRegex(ValueError, 'Script'):
                    session.call('start', args)
                self.assertIsNone(session.studio)
                for name in ('program-preview','program-run'):
                    self.assertNotIn(name, {i['name'] for i in session.capabilities()})
                session.close()
            with self.assertRaisesRegex(ValueError, 'Script'):
                schedules._configuration(dict(id='later', revision=1, rule={'type':'manual'},
                    graph=g, inputs=self.inputs, step=False, grants=[], confirmed=True), 0)
            with self.assertRaises(ValueError):
                self.studio.request('start', args)
            with self.assertRaises(ValueError):
                self.window('start', **dict(args, grants=['program']))
            forged = flow()
            forged['nodes'][1]['config']['approved'] = True
            with self.assertRaises(ValueError):
                graph.validate(forged)
            initial = self.start(g)
            p = self.preview('again:1/work')
            base = {k:p[k] for k in ('id','node','token','expected')}
            with self.assertRaises(ValueError):
                self.studio.request('program-preview', base)
            with self.assertRaises(ValueError):
                self.studio.request('program-run', self.consent(p))
            for command in ('approve', 'respond', 'revise', 'retry', 'program-run'):
                with self.assertRaises(ValueError):
                    self.window('action', command=command, **base)
            self.assertEqual(self.read(), initial)

    def test_ticket_rejects_stale_version_wrong_target_and_false_confirmation(self):
        self.start(flow())
        p = self.preview()
        for changes in [dict(confirmed=1),dict(confirmed=False),dict(confirmed='true'),
                        dict(token='bad'),dict(ticket='invented'),dict(node='trim'),
                        dict(expected=p['expected']-1),dict(source='/bin/cat'),dict(material='bad')]:
            with self.assertRaises(ValueError):
                self.window('program-run', **dict(self.consent(p), **changes))
        expired = self.preview()
        with patch('script_consent.time.monotonic', return_value=float('inf')):
            with self.assertRaises(ValueError):
                self.execute(expired)
        fresh = self.preview()
        self.window('action', id=self.rid, command='pause')
        self.window('action', id=self.rid, command='resume', expected=len(self.read()['events']))
        self.read()
        with self.assertRaises(ValueError):
            self.execute(fresh)
        current = self.preview()
        with self.assertRaises(ValueError):
            self.execute(dict(current, ticket=fresh['ticket']))
        self.assertEqual(self.read()['states']['work']['attempts'], 0)

    def test_one_step_and_resume_do_not_inherit_permission(self):
        first = self.start(flow(), step=True)
        self.assertEqual(first['status'], 'paused')
        self.window('action', id=self.rid, command='step', expected=len(first['events']))
        self.assertEqual(self.read()['status'], 'waiting')
        paused = self.execute(self.preview())
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['states']['trim']['status'], 'ready')
        self.window('action', id=self.rid, command='resume', expected=len(paused['events']))
        self.verify(self.read())

    def test_two_windows_only_one_worker_and_cancel(self):
        self.start(flow())
        a, b = self.preview(), self.preview()
        entered, finish = threading.Event(), threading.Event()
        def simulate(node, values, cancelled):
            entered.set()
            self.assertTrue(finish.wait(3))
            self.assertTrue(cancelled())
            return 'discard'
        def submit(preview):
            try:
                self.window('program-run', **self.consent(preview))
                return True
            except ValueError:
                return False
        with patch.object(local_script, 'invoke', side_effect=simulate) as call:
            with ThreadPoolExecutor(2) as pool:
                self.assertEqual(sum(pool.map(submit, (a,b))), 1)
            self.assertTrue(entered.wait(3))
            self.window('action', id=self.rid, command='cancel')
            finish.set()
            run = self.read()
            self.assertEqual(call.call_count, 1)
            self.assertEqual(run['status'], 'cancelled')
            self.assertNotIn('output', run['states']['work'])

    def test_crash_after_claim_requires_reconciliation_and_another_preview(self):
        self.start(flow())
        p = self.preview()
        with patch.object(local_script, 'invoke', side_effect=RuntimeError('interrupted')):
            interrupted = self.execute(p)
        self.assertIn('needsRecovery', interrupted)
        self.service.recover(self.rid, interrupted['needsRecovery'])
        uncertain = self.read()
        self.assertEqual(uncertain['states']['work']['status'], 'uncertain')
        self.window('action', id=self.rid, command='retry', node='work',
                    token=uncertain['states']['work']['token'], note='Checked the earlier result.')
        waiting = self.read()
        self.assertEqual(waiting['status'], 'waiting')
        with self.assertRaises(ValueError):
            self.execute(p)
        q = self.preview()
        self.assertEqual(q['attempt'], 2)
        self.verify(self.execute(q))

    def test_checkpoint_failure_and_changed_queued_input_never_spawn(self):
        initial = self.start(flow())
        p = self.preview()
        with patch.object(local_script, 'invoke') as invoke:
            with patch.object(engine, '_checkpoint', side_effect=OSError('full')):
                self.assertEqual(self.execute(p), initial)
            p = self.preview()
            with patch.object(self.studio.pool, 'submit') as submit:
                self.window('program-run', **self.consent(p))
            callback, studio, data, ticket = submit.call_args.args
            self.service.action(self.rid, 'pause')
            callback(studio, data, ticket)
            invoke.assert_not_called()
        self.assertEqual(self.read()['states']['work']['attempts'], 0)

    def test_different_run_and_untrusted_output_cannot_reuse_approval(self):
        self.start(flow())
        p = self.preview()
        self.start(flow())
        q = self.preview()
        with self.assertRaises(ValueError):
            self.execute(dict(q, ticket=p['ticket']))
        with patch.object(local_script, 'invoke', return_value='password=private'):
            failed = self.execute(q)
        self.assertEqual(failed['status'], 'failed')
        self.assertNotIn('password=private', str(failed))

    def test_failed_attempt_retry_cannot_spawn_until_reapproved(self):
        self.start(flow())
        with patch.object(local_script, 'invoke', side_effect=ValueError('Script · Exit · stderr · details')):
            failed = self.execute(self.preview())
        self.assertEqual(failed['status'], 'failed')
        self.assertIn('details', failed['states']['work']['error'])
        self.window('action', id=self.rid, command='retry', node='work', expected=len(failed['events']))
        self.assertEqual(self.read()['status'], 'waiting')
        self.verify(self.execute(self.preview()))
