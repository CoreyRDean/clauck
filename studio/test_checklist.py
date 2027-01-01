"""Test local reviews with no provider, external input or live workspace."""
from copy import deepcopy
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

import builder
import dynamic_cycle
import engine
import examples
import graph
import inspection
import plan_session as plans


def brief():
    return dict(draft='  Friday · Room 7\n', questions='Reservation confirmed?\r\n  \r\nDay correct?')


class Checklist(unittest.TestCase):
    def setUp(self):
        self.g = examples.checklist_planner()
        self.node = self.g['nodes'][-1]
        self.child = dynamic_cycle.generate_checklist(self.node, brief())

    def test_bundled_example_and_sample_match_the_terminal_files(self):
        root = Path(__file__).resolve().parents[1] / 'examples/portable/checklist'
        pair, = [(g, meta) for g, meta in examples.entries() if g['name'] == 'Review a draft']
        self.assertEqual(pair[0], graph.loads((root / 'cycle.json').read_bytes()))
        self.assertEqual(pair[1]['inputs'], graph.loads((root / 'inputs.json').read_bytes()))


    def test_pure_plan_is_free_of_project_values(self):
        fresh = dynamic_cycle.generate_checklist(self.node, dict(draft='Other', questions='A?\nB?'))
        self.assertEqual(fresh, self.child)
        self.assertEqual(graph.interface(fresh), ({'source': 'object'}, {'result': 'text'}))
        for field in ('Friday', 'confirmed', 'correct?', 'Other', 'A?', 'B?'):
            self.assertNotIn(field, graph.encode(fresh).decode())
        info = dynamic_cycle.admit(self.node, 'object', fresh, value=brief())
        self.assertEqual((info['steps'], info['effects'], info['turns']), (5, [], 0))
        self.assertEqual([n['kind'] for n in fresh['nodes']], ['input', 'check', 'human', 'human', 'script'])

    def test_no_effect_request_wrong_type_or_iteration(self):
        for field in ('allowScripts', 'allowInference', 'allowHalt', 'maxIterations', 'maxSteps'):
            g = deepcopy(self.g)
            g['nodes'][-1]['config'][field] = 1 if field.startswith('max') else True
            with self.assertRaises(ValueError):
                graph.validate(g)
        for kind, out in [('text', 'text'), ('object', 'array')]:
            with self.assertRaises(ValueError):
                dynamic_cycle.validate(dict(self.node, out=out), kind)
        self.assertEqual(graph.effects(self.g), [])

    def test_bad_input_and_stale_shape_fail_before_answer(self):
        check = self.child['nodes'][1]
        for bad in (None, {}, dict(brief(), extra='secret'), dict(brief(), draft='   '),
                    dict(brief(), questions=[]), dict(brief(), questions='\n \t\n')):
            with self.assertRaises(ValueError):
                dynamic_cycle.generate_checklist(self.node, bad)
            with self.assertRaises(ValueError):
                graph.compute(check, {'value': bad})
        self.assertEqual(graph.compute(check, {'value': brief()}), brief())
        for questions in ('Only one?', 'A\nB\nC'):
            with self.assertRaisesRegex(ValueError, 'Expected 2'):
                graph.compute(check, {'value': dict(brief(), questions=questions)})
        for bad in ('0', '-1', 'a', '02', '2.0'):
            child = deepcopy(self.child)
            child['nodes'][1]['config']['arg'] = bad
            with self.assertRaises(ValueError):
                graph.validate(child)

    def test_shortened_or_altered_child_is_never_admitted(self):
        changed = deepcopy(self.child)
        changed['nodes'][2]['config']['prompt'] = 'Already accepted'
        shorter = dynamic_cycle.generate_checklist(self.node, dict(brief(), questions='Only one?'))
        for child in (changed, shorter):
            graph.validate(child)
            with self.assertRaisesRegex(ValueError, 'every review question'):
                dynamic_cycle.admit(self.node, 'object', child, value=brief())

    def test_actual_ceiling_and_first_excess(self):
        node = examples.checklist_planner(252)['nodes'][-1]
        questions = 'Is the room right?\n' * 249
        g = dynamic_cycle.generate_checklist(node, dict(brief(), questions=questions))
        self.assertEqual(len(g['nodes']), 252)
        with self.assertRaisesRegex(ValueError, '253 steps'):
            dynamic_cycle.generate_checklist(node, dict(brief(), questions=questions + 'Another?'))
        with self.assertRaisesRegex(ValueError, 'reservations'):
            examples.checklist_planner(253)

    def test_builder_retains_prior_grammar_and_never_requests_calls_for_the_child(self):
        g = examples.folder_planner()
        request = 'Add a review checklist'
        self.assertNotIn('dynamic', builder._node_guide(request, [], version=13))
        self.assertNotIn('checklist', builder._node_guide('Add Dynamic Cycle', [])['dynamic'])
        self.assertIn('one human approval per question', builder._node_guide(request, [])['dynamic'])
        saved = []
        def answer(prompt, schema):
            self.assertIn('one human approval per question', prompt)
            return dict(graph=graph.encode(g).decode(), summary='', question='Which draft?'), {}
        builder.propose(g, request, answer, keep=saved.append, share=True)
        record, = saved
        self.assertEqual(record['format'], builder.CHECKLIST_FORMAT)
        self.assertTrue(builder.reopen(record)['sameInstructions'])
        old = builder._preview_input(g, request, share=True, attachments=12)[0]
        self.assertNotIn('one human approval per question', old)
        legacy = dict(record, format=12, request=graph.digest([old, builder.SCHEMA]))
        self.assertFalse(builder.reopen(legacy)['sameInstructions'])


@unittest.skipUnless(os.name == 'posix', 'Private CLI journals need POSIX locks.')
class PrivateChecklist(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.g = examples.checklist_planner()

    def begin(self, data=None, g=None, maximum=256, want=2):
        status, report = plans.start(g or self.g, data or brief(), home=self.home, max_nodes=maximum,
                                     call_limit=0, ephemeral=False)
        self.assertEqual(status, want, report)
        self.assertFalse(report['outputs'])
        return report['id']

    def call(self, rid, verb='show', want=2):
        status, report = plans.open_saved(self.home, 'plan-' + verb, rid, None)
        self.assertEqual(status, want)
        if want:
            self.assertFalse(report['outputs'])
        return report

    def decide(self, rid, action='approve', want=2):
        with patch.object(plans, '_ask', return_value=action) as prompt:
            result = self.call(rid, 'review', want)
        return prompt.call_args.args[0], result

    def test_approvals_bound_to_exact_input_and_reopened_offline(self):
        rid = self.begin()
        with patch.object(dynamic_cycle, 'generate_checklist', side_effect=AssertionError('regenerated')):
            first = self.call(rid)
            self.assertNotIn('planner', first)
            self.assertFalse(first['plans']['build']['approved'])
            self.assertFalse(any('/' in k for k in first['steps']))
            self.decide(rid, None)
            self.assertEqual(first, self.call(rid))
            preview, state = self.decide(rid)
            self.assertEqual((preview['draft'], preview['questions']),
                             (brief()['draft'], ['Reservation confirmed?', 'Day correct?']))
            self.assertTrue(state['plans']['build']['approved'])
            self.assertNotIn('planner', self.call(rid))
            for i, question in enumerate(preview['questions'], 1):
                snapshot = plans._load(plans._open(self.home), rid)
                target = f'build/review{i}'
                token = snapshot['states'][target]['token']
                view = inspection.decision(snapshot, target, token)
                record, result = self.decide(rid, want=0 if i == 2 else 2)
                self.assertEqual(record['reviewQuestion'], dict(number=i, total=2, text=question))
                self.assertEqual(record['reviewQuestion'], view['reviewQuestion'])
                self.assertEqual(view['candidate'], brief())
                with self.assertRaises(ValueError):
                    inspection.decision(plans._load(plans._open(self.home), rid), target, token)
            self.assertEqual(result['outputs'], {'build': brief()['draft']})
            done = self.call(rid, want=0)
            self.assertEqual(done['planner']['sourcePin'], first['plans']['build']['pin'])
            self.assertEqual(self.call(rid, 'copy', 0), self.g)
            self.assertEqual(self.call(rid, 'resume', 0), result)
            self.assertEqual(self.call(rid, want=0), done)

    def test_decline_does_not_release_a_value_or_a_reusable_planner(self):
        for step in range(3):
            rid = self.begin()
            for _ in range(step):
                self.decide(rid)
            _, final = self.decide(rid, 'reject', 3)
            self.assertEqual(final['status'], 'rejected' if step else 'failed')
            self.assertNotIn('planner', self.call(rid, want=3))
            with self.assertRaises(ValueError):
                self.call(rid, 'copy')
            self.assertEqual(self.call(rid, 'resume', 3), final)

    def test_new_plan_and_decisions_even_when_the_child_shape_matches(self):
        a = self.begin()
        before = self.call(a)
        for n in (2, 2, 0):
            self.decide(a, want=n)
        template = self.call(a, 'copy', 0)
        b = self.begin(dict(draft='Saturday · Room 4', questions='Reserved?\nSaturday?'), template)
        x, y = (report['plans']['build'] for report in (before, self.call(b)))
        self.assertEqual(x['pin'], y['pin'])
        self.assertNotEqual(x['candidate'], y['candidate'])
        self.assertNotEqual(x['inputDigest'], y['inputDigest'])
        self.assertFalse(y['approved'])
        current = plans._load(plans._open(self.home), b)
        with self.assertRaises(ValueError):
            plans._open(self.home).action(b, 'dynamic-approve', 'build', current['states']['build']['token'],
                                          candidate=x['candidate'], expected=len(current['events']))
        self.assertEqual(y, self.call(b)['plans']['build'])
        c = self.begin(dict(draft='3D walkthrough', questions='Camera?\nCollision?\nPerformance?'), template)
        self.assertNotEqual(self.call(c)['plans']['build']['pin'], x['pin'])
        self.assertEqual(self.call(a, want=0)['plans']['build']['pin'], x['pin'])

    def test_reserved_and_actual_steps(self):
        with self.assertRaisesRegex(ValueError, 'max-nodes'):
            self.begin(maximum=21)
        self.assertFalse((self.home / 'plan-runs').exists())
        rid = self.begin(g=examples.checklist_planner(4), want=3)
        failed = self.call(rid, want=3)
        self.assertEqual(failed['steps']['build']['attempts'], 1)
        self.assertIn('needs 5 steps', failed['issues'][0]['error'])
        self.assertEqual(failed['plans'], {})

    def test_saved_child_rejects_new_shape_and_updates_only_one_instance(self):
        rid = self.begin()
        for n in (2, 2, 0):
            self.decide(rid, want=n)
        record = self.call(rid, want=0)
        first = record['plans']['build']
        original = first['graph']
        pinned = first['pin']
        self.assertEqual(graph.digest(original), pinned)
        engine_home = self.home / 'separate'
        service = engine.Engine(engine_home, invoke=None)
        mismatch = service.create(original, {'source': dict(brief(), questions='A?\nB?\nC?')}, [])
        failed = service.advance(mismatch)
        self.assertEqual(failed['states']['count']['status'], 'failed')
        self.assertFalse(any(s.get('token') for s in failed['states'].values()))
        changed = deepcopy(original)
        changed['name'] = 'Second review'
        changed['nodes'][2]['config']['prompt'] = 'Check the doors and the roof.'
        updated = examples.cycle('Two reviews', [
            examples.node('a', 'A', 'input', 0, out='object'),
            examples.node('b', 'B', 'input', 0, 360, out='object'),
            examples.node('one', 'First', 'cycle', 1, pin=pinned),
            examples.node('two', 'Second', 'cycle', 1, 360, pin=graph.digest(changed))],
            [('a', 'one'), ('b', 'two')], [original, changed])
        values = dict(a=brief(), b=dict(draft='Hall opens at two.', questions='Safe?\nReady?'))
        both = service.create(updated, values, [])
        run = service.advance(both)
        for target in ('two/review1', 'one/review1', 'two/review2', 'one/review2'):
            token = run['states'][target]['token']
            view = inspection.decision(run, target, token)
            if target.startswith('one/'):
                self.assertEqual(view['reviewQuestion']['text'], graph.review_questions(brief())[int(target[-1])-1])
            else:
                self.assertNotIn('reviewQuestion', view)
                if target == 'two/review1':
                    self.assertEqual(view['prompt'], 'Check the doors and the roof.')
            service.action(both, 'approve', target, token, expected=len(run['events']))
            run = service.advance(both)
        self.assertEqual(run['status'], 'completed')
        self.assertEqual(run['states']['two']['output'], values['b']['draft'])
        self.assertEqual(run['states']['one']['output'], values['a']['draft'])
        self.assertEqual(run['graph']['packages'][pinned], original)
        self.assertEqual(self.call(rid, want=0), record)

    def test_never_copy_a_changed_recipe_or_discard_an_extra_approval(self):
        g = deepcopy(self.g)
        g['nodes'][-1]['config']['goal'] = 'Check with the project owner first'
        rid = self.begin(g=g)
        for n in (2, 2, 0):
            self.decide(rid, want=n)
        self.assertNotIn('planner', self.call(rid, want=0))
        graph2 = examples.cycle('Committee', self.g['nodes'] + [
            examples.node('sign', 'Owner', 'human', 3, prompt='Approve release?')],
            [(e['from'], e['to']) for e in self.g['edges']] + [('build', 'sign')])
        other = self.begin(g=graph2)
        for n in (2, 2, 2, 0):
            self.decide(other, want=n)
        self.assertNotIn('planner', self.call(other, want=0))
