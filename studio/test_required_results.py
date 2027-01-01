"""Result checks distinguish a skipped producer from an inactive enclosing Cycle."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import engine
from examples import cycle, node
import graph
import packet
import portable
import rehearsal
import run_outputs
import run_lookup
import inspection
import schedules


def required(key='ready', out='text'):
    return node(key, 'Required notice', 'check', 2, out=out, op='result', arg='')


def notice(*, guard=True, spare=False):
    nodes = [node('make', 'Write the notice', 'input', 0, out='boolean'),
             node('notice', 'Draft', 'script', 1, op='template', arg='Doors open at ten.')]
    wires = [('make', 'notice', 'branch', 'only-true')]
    if guard:
        nodes.append(required())
        wires.append(('notice', 'ready'))
    if spare:
        nodes.append(node('internal', 'Internal note', 'input', 0, 380))
    return cycle('Notice', nodes, wires)


class RequiredResult(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.model = Mock(side_effect=AssertionError('No provider'))
        self.addCleanup(self.model.assert_not_called)
        self.host = engine.Engine(self.home / 'runs', self.model)

    def execute(self, g, **inputs):
        key = self.host.create(g, inputs, [], call_limit=0)
        run = self.host.advance(key)
        self.assertEqual(self.host.read(key), run)
        return run

    def test_optional_route_and_unselected_inputs(self):
        for enabled in (True, False):
            inputs = dict(make=enabled, internal='Omit from the notice')
            g = notice(guard=False, spare=True)
            code, report = portable.run(g, inputs, ephemeral=True)
            expected = {'notice': 'Doors open at ten.'} if enabled else {}
            self.assertEqual((code, report['outputs']), (0, expected))
            run = self.execute(g, **inputs)
            self.assertEqual(run['inputs'], inputs)
            self.assertEqual([item['node'] for item in run_outputs.index(run)], list(expected))
            if enabled:
                self.assertEqual(run_outputs._files(run), {'notice.txt': b'Doors open at ten.'})

    def test_rehearsal_cli_and_persisted_run_agree(self):
        g = notice(spare=True)
        for enabled in (False, True):
            inputs = dict(make=enabled, internal='Omit this')
            preview = rehearsal.preview(g, inputs)
            code, report = portable.run(g, inputs, home=self.home)
            run = self.host.read(report['id'])
            expected = 'completed' if enabled else 'failed'
            self.assertEqual((code, report['status']), (0 if enabled else 3, expected))
            self.assertEqual((preview['status'], run['status']), (expected, expected))
            self.assertEqual(report['outputs'], {'ready': 'Doors open at ten.'} if enabled else {})
            self.assertNotIn('Omit this', str(report))
            if enabled:
                self.assertEqual(run_outputs._files(run), {'ready.txt': b'Doors open at ten.'})
                packet.evidence(run)
            else:
                self.assertEqual(run['states']['notice']['status'], 'skipped')
                self.assertEqual(run['states']['ready']['status'], 'failed')
                trace = inspection.trace(run, engine._Plan.for_run(run))
                self.assertEqual(trace['ready']['missingResult'], 'skipped')
                self.assertEqual(trace['ready']['ports'][0]['source'], 'notice')
                self.assertIn('skipped', report['issues'][0]['error'])
                self.assertIn('skipped', next(s['reason'] for s in preview['steps'] if s['id'] == 'ready'))
                self.assertEqual(run_outputs.index(run), [])
                with self.assertRaises(ValueError):
                    packet.evidence(run)

    def test_no_implicit_value_or_truthiness_test(self):
        for out, value, ok in [('text', '', False), ('text', '\t\u2003', False), ('text', '  kept  ', True),
                               ('number', 0, True), ('boolean', False, True), ('object', {}, False),
                               ('array', [], False), ('array', [False], True), ('object', {'v': 0}, True)]:
            with self.subTest(out=out, value=value):
                g = cycle('One', [node('item', 'Value', 'input', 0, out=out), required(out=out)],
                          [('item', 'ready')])
                code, report = portable.run(g, {'item': value}, ephemeral=True)
                self.assertEqual(code, 0 if ok else 3)
                if ok:
                    self.assertEqual(graph.encode(report['outputs']), graph.encode({'ready': value}))
                else:
                    self.assertIn('empty', report['issues'][0]['error'])

    def test_inspect_only_identifies_the_observed_source(self):
        g = notice()
        for value in (' ', 'Open'):
            g['nodes'][1]['config']['arg'] = value
            run = self.execute(g, make=True)
            trace = inspection.trace(run, engine._Plan.for_run(run))
            if value.strip():
                self.assertNotIn('missingResult', trace['ready'])
            else:
                self.assertEqual(trace['ready']['missingResult'], 'empty')
                run['states']['notice']['output'] = 'different'
                self.assertNotIn('missingResult', inspection.trace(run, engine._Plan.for_run(run))['ready'])

    def test_named_files_and_exact_approval_survive_required_checks(self):
        config = graph.encode(dict(version=1, documents={'Prompt.txt': '/prompt'})).decode()
        for approval in (False, True):
            nodes = [node('prompt', 'Text', 'input', 0),
                     node('package', 'Files', 'script', 1, out='object', op='documents', arg=config),
                     required(out='object')]
            wires = [('prompt', 'package'), ('package', 'ready')]
            if approval:
                nodes.extend([node('accept', 'Read all files', 'human', 3, out='object', prompt='Approve?'),
                              required('last', 'object')])
                wires.extend([('ready', 'accept'), ('accept', 'last')])
            g = cycle('Prompt', nodes, wires)
            content = 'Write a seed swap notice.\n'
            run = self.execute(g, prompt=content)
            if not approval:
                self.assertEqual(run_outputs._files(run), {'Prompt.txt': content.encode()})
                continue
            self.assertEqual(run['status'], 'waiting')
            self.host.action(run['id'], 'approve', 'accept', run['states']['accept']['token'])
            run = self.host.advance(run['id'])
            archive, = inspection.bundles(run)
            verified, = run_outputs.reviewed(run, engine._Plan.for_run(run), [archive])
            self.assertEqual(verified['names'], ['Prompt.txt'])
            self.assertEqual(run_outputs._reviewed_files(run, archive)[1], {'Prompt.txt': content.encode()})
            run['states']['last']['versions'] = {}
            self.assertFalse(run_outputs.reviewed(run, engine._Plan.for_run(run), [archive]))

    def test_verbatim_approval_keeps_the_link_to_the_exact_input(self):
        g = cycle('Approval', [node('text', 'Title', 'input', 0),
                              node('ask', 'Confirm', 'human', 1, prompt='Approve?'), required()],
                  [('text', 'ask'), ('ask', 'ready')])
        run = self.execute(g, text='A private draft')
        self.host.action(run['id'], 'approve', 'ask', run['states']['ask']['token'])
        run = self.host.advance(run['id'])
        self.assertEqual(run_lookup._approval(run, {'text'})['text'], 'A private draft')
        run['states']['ready']['output'] = 'Another draft'
        with self.assertRaises(ValueError):
            run_lookup._approval(run, {'text'})

    def test_rule_is_unconditional_and_typed(self):
        for change in ('argument', 'extra', 'wrong', 'conditional'):
            with self.subTest(change=change), self.assertRaises(ValueError):
                nodes = [node('flag', 'Flag', 'input', 0, out='boolean'), required(out='boolean')]
                edges = [('flag', 'ready')]
                if change == 'argument':
                    nodes[1]['config']['arg'] = 'ignored'
                elif change == 'extra':
                    nodes.append(node('other', 'Other', 'input', 0, out='boolean'))
                    edges.append(('other', 'ready'))
                elif change == 'conditional':
                    edges = [('flag', 'ready', 'flag', 'only-true')]
                else:
                    nodes[1]['out'] = 'text'
                cycle('Bad', nodes, edges)

    def test_failure_holds_a_consumer_and_allows_independent_work(self):
        g = notice()
        g['nodes'].extend([node('permit', 'Approve this', 'human', 3, prompt='Approve?'),
                           node('audit', 'Summary', 'script', 1, 450, op='template', arg='Checked.')])
        g['edges'].extend([{'from': 'ready', 'port': 'text', 'type': 'text', 'when': 'always', 'to': 'permit'},
                           {'from': 'make', 'port': 'flag', 'type': 'boolean', 'when': 'always', 'to': 'audit'}])
        run = self.execute(g, make=False)
        self.assertEqual(run['status'], 'failed')
        self.assertEqual(run['states']['permit']['attempts'], 0)
        self.assertEqual(run['states']['audit']['output'], 'Checked.')
        self.assertEqual(self.execute(g, make=True)['status'], 'waiting')

    def test_optional_child_can_skip_but_an_active_child_must_produce(self):
        child = notice()
        for route, expected in [('true', 'completed'), ('always', 'failed')]:
            parent = cycle('Parent', [node('flag', 'Flag', 'input', 0, out='boolean'),
                                      node('part', 'Make', 'cycle', 1, pin=graph.digest(child))],
                           [('flag', 'part', 'make', route)], [child])
            run = self.execute(parent, flag=False)
            self.assertEqual(rehearsal.preview(parent, {'flag': False})['status'], expected)
            self.assertEqual(run['status'], expected)
            self.assertEqual(run['states']['part/ready']['status'],
                             'skipped' if expected == 'completed' else 'failed')

    def test_only_an_active_multi_input_cycle_owes_a_result(self):
        child = cycle('Child', [node('a', 'First', 'input', 0, out='boolean'),
                                node('b', 'Second', 'input', 0, 400, out='boolean'),
                                node('sum', 'Any', 'script', 1, out='object', op='collect', arg=''),
                                required(out='object')],
                      [('a', 'sum', 'a', 'true'), ('b', 'sum', 'b', 'true'), ('sum', 'ready')])
        for when, expected in [('true', 'completed'), ('always', 'failed')]:
            parent = cycle('Parent', [node('x', 'X', 'input', 0, out='boolean'),
                                      node('y', 'Y', 'input', 0, 400, out='boolean'),
                                      node('part', 'Child', 'cycle', 1, out='object', pin=graph.digest(child))],
                           [('x', 'part', 'a', when), ('y', 'part', 'b', 'true')], [child])
            run = self.execute(parent, x=False, y=False)
            self.assertEqual(run['status'], expected)
            self.assertEqual(rehearsal.preview(parent, dict(x=False, y=False))['status'], expected)
            self.assertEqual(self.execute(parent, x=False, y=True)['status'], 'completed')

    def test_upstream_success_requires_a_result_only_if_requested(self):
        now = [60]
        service = schedules.Schedules(self.home, self.host, clock=lambda: now[0], processes=lambda: [])

        def call(op, **params):
            return service.request('schedule' + op, params)

        def enroll(key, g, enabled, rule):
            call('Enroll', id=key, revision=1, graph=g, inputs={'make': enabled}, rule=rule,
                 grants=[], step=False, callLimit=None, confirmed=True)

        for key, guard, enabled, count in [('required', True, False, 0), ('present', True, True, 1),
                                           ('optional', False, False, 1)]:
            enroll(key, notice(guard=guard), enabled, {'type': 'manual'})
            enroll('next_' + key, notice(), True, dict(type='upstream', id=key))
            current = next(r for r in call('List')['schedules'] if r['id'] == key)
            call('Fire', id=key, confirmed=True, expected=current['checkpoint'])
            now[0] += 1
            self.assertEqual(len(call('Tick', confirmed=True)['admitted']), count)
            now[0] += 1
            self.assertFalse(call('Tick', confirmed=True)['admitted'])


if __name__ == '__main__':
    unittest.main()
