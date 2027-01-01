"""Shared field checks on new work. Everything here is temporary and offline."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import bridge
import dynamic_cycle
import edits
import engine
from examples import cycle, node
import graph
import portable
import rehearsal
import run_to
import schedules
from test_dynamic_runtime import approve, generate, proposal, root


def booking(arg='notice', out='object'):
    return cycle('Booking', [
        node('topic', 'Booking', 'input', 0),
        node('draft', 'Draft', 'agent', 1, out='object', fields=['text'], prompt='Reserved wording.'),
        node('envelope', 'Collect', 'script', 2, out='object', op='collect', arg=''),
        node('read', 'Read', 'script', 3, out=out, op='field', arg=arg)],
        [('topic', 'draft'), ('draft', 'envelope', 'notice'), ('envelope', 'read')])


def local(arg):
    return cycle('Preview', [
        node('topic', 'Location', 'input', 0),
        node('group', 'Collect', 'script', 1, out='object', op='collect', arg=''),
        node('read', 'Read', 'script', 2, op='field', arg=arg)],
        [('topic', 'group', 'notice'), ('group', 'read')])


def earlier_reader():
    """Produce old-format snapshots using the old admission rules in this test only."""
    base = graph.validate

    def validate(g, **options):
        options.pop('check_fields', None)
        return base(g, **options)

    return patch.object(graph, 'validate', validate)


class FieldPreflight(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.data = dict(topic='Room 8')
        self.invoke = Mock(return_value=(dict(text='Room 8 booked'), dict(cost=0)))
        self.runtime = engine.Engine(self.home, self.invoke)

    def test_block_before_invocation_and_record_no_occurrence(self):
        for draft, expected in [(booking('private text'), None), (booking(out='text'), 'object')]:
            original = deepcopy(draft)
            with self.assertRaises(graph.FieldProblem) as error:
                self.runtime.create(draft, self.data, ['inference'])
            self.assertEqual(error.exception.detail,
                             dict(node='read', source='envelope', port='envelope', path=[],
                                  output=draft['nodes'][-1]['out'], expected=expected,
                                  fields=dict(notice='object')))
            for private in ('private text', 'Room 8', 'Reserved wording'):
                self.assertNotIn(private, str(error.exception) + json.dumps(error.exception.detail))
            self.assertEqual(draft, original)
            self.assertFalse(list(self.home.glob('*.json')))
            self.invoke.assert_not_called()
        run_id = self.runtime.create(booking(), self.data, ['inference'])
        done = self.runtime.advance(run_id)
        self.assertEqual(done['status'], 'completed')
        self.invoke.assert_called_once()

    def test_run_validation_precedes_route_grants_and_provider_use(self):
        studio = app.Studio(self.home, self.invoke)
        self.addCleanup(studio.stop)
        with patch.object(studio, 'inference_route', side_effect=AssertionError), \
             patch.object(studio, 'provider_info', side_effect=AssertionError):
            with self.assertRaises(graph.FieldProblem):
                studio.request('start', dict(graph=booking('notices'), inputs=self.data,
                                             grants=['inference'], occurrence='1'*32))
        self.assertFalse(list(studio.runs.glob('*.json')))
        self.invoke.assert_not_called()

    def test_builder_manual_rehearsal_edits_and_mcp_agree(self):
        old = booking()
        commands = bridge.Session(self.home, actor='mcp')
        self.addCleanup(commands.close)
        for draft in (booking('notices'), booking(out='text')):
            item = draft['nodes'][-1]
            edits_request = dict(graph=old, expected=graph.digest(old), changes=[
                dict(op='update', id='read', fields=dict(config=item['config'], out=item['out']))])
            material = dict(graph=draft)
            with self.assertRaises(ValueError):
                graph.validate(draft, proposal=True)
            with self.assertRaises(graph.FieldProblem):
                edits.edit(edits_request)
            for op, data in [('validate', material), ('graph-edit', edits_request),
                             ('rehearse', dict(material, inputs=self.data))]:
                with self.subTest(op=op), self.assertRaisesRegex(ValueError, 'read:'):
                    commands.call(op, data)
            self.assertEqual(commands.call('pin', material)['digest'], graph.digest(draft))
        self.assertEqual(old, booking())

    def test_can_fix_earlier_draft_but_never_overwrite_a_changed_version(self):
        wrong = local('wrong')
        args = dict(graph=wrong, expected=graph.digest(wrong), changes=[
            dict(op='update', id='read', fields=dict(config=dict(op='field', arg='notice')))])
        self.assertEqual(edits.edit(args)['graph'], local('notice'))
        with self.assertRaises(ValueError):
            edits.edit(dict(args, expected='0'*64))
        self.assertEqual(wrong, local('wrong'))

    def test_schedule_or_portable_start_uses_same_rules(self):
        wrong = local('wrong')
        with self.assertRaises(graph.FieldProblem):
            portable.run(wrong, self.data, home=self.home)
        with self.assertRaises(graph.FieldProblem):
            schedules._configuration(dict(id='booking', revision=1, graph=wrong, inputs=self.data,
                                          grants=[], step=False, rule=dict(type='manual'), confirmed=True), 1)
        self.assertFalse(list(self.home.rglob('*.json')))
        self.assertEqual(portable.run(local('notice'), self.data, ephemeral=True)[0], 0)

    def test_targeted_paths_skip_unrelated_invalid_work(self):
        draft = local('wrong')
        self.assertEqual(rehearsal.preview(draft, self.data, target='group')['status'], 'completed')
        self.assertEqual(len(run_to.plan(dict(graph=draft, target='group'))['graph']['nodes']), 2)
        with self.assertRaises(graph.FieldProblem):
            run_to.plan(dict(graph=draft, target='read'))
        for target in (None, 'read'):
            with self.assertRaises(graph.FieldProblem):
                rehearsal.preview(draft, self.data, target=target)

    def test_named_exit_is_not_the_whole_child(self):
        child = local('wrong')
        child['nodes'].append(node('letter', 'Letter', 'script', 2, op='identity', arg=''))
        child['edges'].append({'from':'topic', 'to':'letter', 'type':'text', 'port':'value', 'when':'always'})
        draft = cycle('Caller', [
            node('topic', 'Location', 'input', 0),
            node('review', 'Review', 'cycle', 1, out='object', pin=graph.digest(child)),
            node('copy', 'Copy', 'script', 2, out='object', op='identity', arg='')],
            [('topic', 'review'), ('review', 'copy')], [child])
        draft['edges'][-1].update(outlet='letter', type='text')
        draft['nodes'][-1]['out'] = 'text'
        self.assertEqual(rehearsal.preview(draft, self.data, target='copy')['status'], 'completed')
        with self.assertRaises(graph.FieldProblem) as issue:
            rehearsal.preview(draft, self.data)
        self.assertEqual(issue.exception.detail['path'], ['review'])
        self.assertEqual(issue.exception.detail['node'], 'read')

    def test_infer_shape_per_pinned_call_and_do_not_edit_the_child(self):
        child = cycle('Read', [node('input', 'Data', 'input', 0, out='object'),
                               node('read', 'Field', 'script', 1, op='field', arg='notice')],
                      [('input','read')])
        pin = graph.digest(child)
        draft = cycle('Caller', [node('topic','Room','input',0),
            node('one','One','script',1,out='object',op='collect',arg=''),
            node('two','Two','script',1,out='object',op='collect',arg=''),
            node('ok','First','cycle',2,pin=pin), node('bad','Second','cycle',2,pin=pin)],
            [('topic','one','notice'), ('topic','two','letter'), ('one','ok'), ('two','bad')], [child])
        for target in (None, 'bad'):
            with self.assertRaisesRegex(graph.FieldProblem, 'bad/read:'):
                rehearsal.preview(draft, self.data, target=target)
        self.assertEqual(rehearsal.preview(draft, self.data, target='ok')['status'], 'completed')
        self.assertEqual(graph.digest(draft['packages'][pin]), pin)
        self.assertEqual(rehearsal.preview(child, {'input':dict(notice='Room 8')})['status'], 'completed')
        self.assertEqual(rehearsal.preview(child, {'input':dict()})['status'], 'failed')

    def test_check_optional_group_members_at_runtime(self):
        contract = dict(version=1, schema=dict(type='object', required=['main'],
                        properties=dict(main=dict(type='string')), additionalProperties=False))
        draft = cycle('Optional', [
            node('flag', 'Flag', 'input', 0, out='boolean'),
            node('text', 'Main', 'input', 0),
            node('branch', 'Sometimes', 'script', 1, out='boolean', op='identity', arg=''),
            node('group', 'Group', 'script', 2, out='object', op='collect', arg=''),
            node('check', 'Check', 'check', 3, out='object', op='schema', arg=graph.encode(contract).decode())],
            [('flag', 'branch', 'flag', 'true'), ('branch', 'group', 'extra'),
             ('text', 'group', 'main'), ('group', 'check')])
        for value, expected in [(False, 'completed'), (True, 'failed')]:
            report = rehearsal.preview(draft, dict(flag=value, text='Value'))
            self.assertEqual(report['status'], expected)
        draft['edges'][0]['when'] = 'always'
        with self.assertRaisesRegex(ValueError, 'schema conflicts'):
            graph.validate(draft, check_fields=True)

    def test_repeated_definition_is_checked_on_active_passes(self):
        child = local('wrong')
        def repeat(count):
            return cycle('Again', [node('topic', 'Room', 'input', 0),
                        node('again', 'Keep', 'repeat', 1, pin=graph.digest(child), limit=count)],
                         [('topic', 'again')], [child])
        self.assertEqual(rehearsal.preview(repeat(0), self.data, target='again')['status'], 'completed')
        with self.assertRaisesRegex(graph.FieldProblem, 'again/read:'):
            rehearsal.preview(repeat(2), self.data, target='again')

    def test_declared_form_and_adaptive_answer(self):
        form = dict(version=1, mode='manual', instructions='', fields=[
            dict(id='confirmed', label='Confirmed', kind='toggle', required=True, help='', source='', options=[])])
        draft = cycle('Booking', [node('topic', 'Room', 'input', 0),
            node('ask', 'Check', 'human', 1, out='object', prompt='Confirmed?', form=form),
            node('read', 'Read', 'script', 2, op='field', arg='confirmed')],
            [('topic', 'ask'), ('ask', 'read')])
        with self.assertRaises(graph.FieldProblem) as problem:
            graph.validate(draft, check_fields=True)
        self.assertEqual(problem.exception.detail['expected'], 'boolean')
        form.update(mode='adaptive', fields=[], instructions='Ask a relevant question.')
        graph.validate(draft, check_fields=True)

    def test_can_inspect_an_older_approved_dynamic_plan(self):
        outer = root(generate())
        self.invoke.return_value = proposal(local('wrong'))
        with earlier_reader():
            key = self.runtime.create(outer, dict(seed='Room 8'), graph.effects(outer), call_limit=1)
            ready = self.runtime.advance(key)
            approve(self.runtime, ready)
            prior = self.runtime.advance(key)
        self.assertEqual(prior['status'], 'failed')
        self.assertTrue(prior['dynamic']['build']['approved'])
        self.assertEqual(self.runtime.peek(key), prior)
        self.invoke.assert_called_once()

    def test_duplicate_start_can_recover_an_exact_older_occurrence(self):
        draft = booking('wrong')
        args = draft, self.data, ['inference'], 'a'*32
        with earlier_reader():
            key, created = self.runtime.create_once(*args)
            self.assertTrue(created)
            run = self.runtime.advance(key)
            self.assertEqual(run['status'], 'failed')
        before = (self.home / (key + '.json')).read_bytes()
        self.assertEqual(self.runtime.peek(key), run)
        self.assertEqual(self.runtime.create_once(*args), (key, False))
        with self.assertRaisesRegex(ValueError, 'conflict'):
            self.runtime.create_once(draft, dict(topic='new'), ['inference'], key)
        with self.assertRaises(graph.FieldProblem):
            self.runtime.create_once(draft, self.data, ['inference'], 'b'*32)
        self.assertEqual((self.home / (key + '.json')).read_bytes(), before)
        self.invoke.assert_called_once()

    def test_fresh_dynamic_failure_and_rejection_of_previous_pending_plan(self):
        outer = root(generate())
        bad = local('wrong')
        self.invoke.return_value = proposal(bad)
        with self.assertRaises(graph.FieldProblem):
            dynamic_cycle.admit(outer['nodes'][-1], 'text', bad, value='Room 8')
        def start():
            key = self.runtime.create(outer, dict(seed='Room 8'), graph.effects(outer), call_limit=1)
            return self.runtime.advance(key)
        bad_reply = start()
        self.assertEqual(bad_reply['status'], 'failed')
        self.assertEqual(self.runtime.peek(bad_reply['id']), bad_reply)
        self.assertEqual(bad_reply['states']['build']['rejectedPlan']['graph'], bad)
        self.assertFalse(any('/' in k for k in bad_reply['states']))
        with earlier_reader():
            waiting = start()
        key = waiting['id']
        before = (self.home / (key + '.json')).read_bytes()
        self.assertEqual(waiting['status'], 'waiting')
        self.assertEqual(self.runtime.peek(key), waiting)
        with self.assertRaises(graph.FieldProblem):
            approve(self.runtime, waiting)
        self.assertEqual((self.home / (key + '.json')).read_bytes(), before)
        self.assertEqual(approve(self.runtime, waiting, command='dynamic-reject')['states']['build']['status'],
                         'failed')
        self.assertEqual(self.invoke.call_count, 2)
