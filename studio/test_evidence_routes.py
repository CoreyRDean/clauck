"""Synthetic graphs and answers only. No runs, models, network, grants or home access."""
import copy
import itertools
import unittest
from unittest.mock import patch

from examples import cycle, node
import engine
import evidence_routes
import graph
import rehearsal


def steps(result):
    return {s['id']: s for s in result['steps']}


def field(key, options=()):
    choices = [dict(value=v, label=v.title(), detail='', source='') for v in options]
    return dict(id=key, label=key.title(), kind='choice' if choices else 'toggle',
                required=True, help='', source='', options=choices)


def owner(mode='manual'):
    fields = [field('effort', ['brief', 'focused', 'deep']), field('public'), field('build')]
    form = dict(version=1, mode=mode, instructions='', fields=[] if mode == 'adaptive' else fields)
    return cycle('Owner choices', [
        node('brief', 'Brief', 'input', 0),
        node('choose', 'Choose', 'human', 1, out='object', prompt='Choose a route.', form=form),
        node('effort', 'Effort', 'script', 2, op='field', arg='effort'),
        node('public', 'Public?', 'script', 2, 360, 'boolean', op='field', arg='public'),
        node('build', 'Build?', 'script', 2, 560, 'boolean', op='field', arg='build'),
        node('deep', 'Deep?', 'script', 3, out='boolean', op='equals', arg='deep'),
        node('lookup', 'Look up', 'agent', 4, out='object', prompt='Summarize.', fields=['result']),
        node('construct', 'Build', 'agent', 4, 400, 'object', prompt='Make.', fields=['result']),
        node('join', 'Recommendation', 'script', 5, out='object', op='collect', arg=''),
    ], [('brief', 'choose'), ('choose', 'effort'), ('choose', 'public'), ('choose', 'build'),
        ('effort', 'deep'), ('deep', 'lookup', 'detail', 'only-true'),
        ('public', 'lookup', 'allowed', 'only-true'), ('build', 'construct', 'yes', 'only-true'),
        ('brief', 'construct'), ('lookup', 'join'), ('construct', 'join'), ('brief', 'join')])


def build(when='always'):
    return cycle('Optional work', [
        node('build', 'Build?', 'input', 0, out='boolean'),
        node('brief', 'Brief', 'input', 0, 400),
        node('draft', 'Create draft', 'agent', 1, out='object', prompt='Write draft.', fields=['title']),
        node('review', 'Check draft', 'review', 2, out='object', target='draft', criteria=['Specific', 'Evidence']),
        node('accept', 'Accept', 'human', 3, out='object', prompt='Accept exact draft?'),
        node('title', 'Read title', 'script', 4, op='field', arg='title'),
        node('match', 'Verify', 'check', 5, op='equals', arg='expected'),
    ], [('build', 'draft', 'only-true', when), ('brief', 'draft'), ('draft', 'review'),
        ('review', 'accept'), ('accept', 'title'), ('title', 'match')])


class Routes(unittest.TestCase):
    def test_port_never_gates_step(self):
        for condition, expected in [('always', 'run'), ('true', 'run'), ('false', 'run'),
                                    ('only-true', 'skip'), ('only-false', 'run')]:
            graph_data = build(condition)
            result = evidence_routes.request(dict(graph=graph_data, rawInputs=dict(build='false', brief='test')))
            self.assertEqual(steps(result)['draft']['status'], expected)
            self.assertEqual(bool(result['warnings']), condition != 'only-true')
            # Cross-check the actual Studio rehearsal branch, without invoking an agent.
            replay = rehearsal.preview(graph_data, dict(build=False, brief='test'))
            self.assertEqual(steps(replay)['draft']['status'] == 'skipped', expected == 'skip')

    def test_forms_and_join(self):
        for mode in ['manual', 'guided', 'adaptive']:
            g = owner(mode)
            for effort, public, build_it in itertools.product(['brief','focused','deep'], [True,False], [True,False]):
                trial = dict(graph=g, inputs={'brief':'private input'}, answers={
                    'choose':dict(effort=effort, public=public, build=build_it)})
                before = copy.deepcopy(trial)
                result = evidence_routes.request(trial)
                rows = steps(result)
                self.assertEqual(before, trial)
                self.assertNotIn('private input', str(result))
                self.assertEqual(rows['choose']['status'], 'resume')
                lookup = public and effort == 'deep'
                self.assertEqual(rows['lookup']['status'], 'run' if lookup else 'skip')
                self.assertEqual(rows['construct']['status'], 'run' if build_it else 'skip')
                self.assertEqual(result['attempts']['base'], lookup + build_it + (mode != 'manual'))
                self.assertEqual(rows['join']['status'], 'run')
                self.assertIn('brief', rows['join']['ports'])
                self.assertEqual('lookup' in rows['join']['ports'], lookup)
                self.assertEqual('construct' in rows['join']['ports'], build_it)

    def test_form_hold_and_invalid_answer(self):
        req = dict(graph=owner(), inputs={'brief':'example'})
        rows = steps(evidence_routes.request(req))
        self.assertEqual(rows['choose']['status'], 'hold')
        self.assertEqual(rows['lookup']['status'], 'unknown')
        with self.assertRaises(ValueError):
            evidence_routes.request(dict(req, answers={'choose':dict(public=True, effort='invalid', build=False)}))

    def test_absent_boolean_is_unknown(self):
        result = evidence_routes.request(dict(graph=build('only-false')))
        self.assertEqual(steps(result)['draft']['status'], 'unknown')
        self.assertEqual(result['attempts']['base'], 0)

    def test_revision_and_approval(self):
        req = dict(graph=build('only-true'), inputs=dict(brief='test', build=True),
                   samples=dict(draft=dict(title='expected')), limit=2)
        result = evidence_routes.request(req)
        self.assertEqual(steps(result)['accept']['status'], 'hold')
        self.assertEqual(result['attempts'], dict(base=3, criteria=2, revision=3, limit=2,
                         headroom=-1, retryLimit=engine.MAX_RETRIES, revisionLimit=engine.MAX_REVISIONS))
        rows = steps(evidence_routes.request(dict(req, reviews=dict(review=False))))
        self.assertEqual(rows['review']['status'], 'failed')
        self.assertEqual(rows['accept']['status'], 'unknown')
        rows = steps(evidence_routes.request(dict(req, answers=dict(accept=False))))
        self.assertEqual(rows['accept']['status'], 'halt')
        self.assertEqual(rows['match']['status'], 'stopped')
        rows = steps(evidence_routes.request(dict(req, answers=dict(accept=True))))
        self.assertEqual(rows['match']['status'], 'run')
        rows = steps(evidence_routes.request(dict(req, answers=dict(accept=True), samples=dict(draft=dict(title='old')))))
        self.assertEqual(rows['match']['status'], 'failed')

    def test_repeat_and_controls(self):
        child = cycle('Child', [node('text','Text','input',0),
                                node('gate','Pass','human',1,prompt='Accept?')], [('text','gate')])
        g = cycle('Parent', [node('a','A','input',0),
                             node('passes','Repeat','repeat',1,pin=graph.digest(child), limit=2)],
                  [('a','passes')], [child])
        result = evidence_routes.request(dict(graph=g, inputs=dict(a='test'), answers={'passes:1/gate':True}))
        self.assertEqual(steps(result)['passes:1/gate']['status'], 'resume')
        self.assertEqual(steps(result)['passes:2/gate']['status'], 'hold')
        self.assertEqual(steps(result)['passes']['status'], 'unknown')

    def test_no_script_or_engine_dispatch(self):
        g = cycle('No dispatch', [node('a','Text','input',0),
                                  node('code','Script','program',1,language='bash',source='exit 1',
                                       stdin='a',argv=[],timeout=2,maxBytes=200)], [('a','code')])
        with patch('subprocess.Popen', side_effect=AssertionError), patch.object(engine.Engine, '__init__', side_effect=AssertionError):
            result = evidence_routes.request(dict(graph=g, inputs=dict(a='text')))
        self.assertEqual(steps(result)['code']['status'], 'hold')
        self.assertNotIn('exit 1', str(result))

    def test_known_condition_and_ineffective_false_choice(self):
        inactive = evidence_routes.request(dict(graph=build('only-true'), inputs=dict(build=False)))
        self.assertIn('build was false on only-true', steps(inactive)['draft']['reason'])
        always = evidence_routes.request(dict(graph=build(), inputs=dict(build=False)))
        self.assertTrue(any(w['id']=='build' and 'No downstream' in w['message'] for w in always['warnings']))
        unknown = evidence_routes.request(dict(graph=build('only-true')))
        self.assertIn('Waiting for build', steps(unknown)['draft']['reason'])

    def test_bounded_expansion(self):
        child = cycle('Child', [node('text', 'Text', 'input', 0)], [])
        g = cycle('Parent', [node('text', 'Input', 'input', 0),
                  node('passes', 'Passes', 'repeat', 1, pin=graph.digest(child), limit=2)],
                  [('text', 'passes')], [child])
        g['nodes'][1]['config']['limit'] = 256
        with self.assertRaises(ValueError):
            evidence_routes.request(dict(graph=g))

    def test_bad_request(self):
        for changes in [dict(limit=True), dict(limit=-1), dict(samples={'draft':{'missing':1}}),
                        dict(answers={'accept':1}), dict(reviews={'draft':True}), dict(approved=True),
                        dict(inputs={'build':'false'}), dict(inputs=dict(brief='x'*2_000_000))]:
            with self.assertRaises(ValueError):
                evidence_routes.request(dict(graph=build(), **changes))


class EvidenceOnRoute(unittest.TestCase):
    @staticmethod
    def example(tools=('read_source', 'list_sources'), *, direct=False):
        # One downstream port stays active even after the only reader drops out.
        return cycle('Two routes', [
            node('choose', 'Use originals?', 'input', 0, out='boolean'),
            node('brief', 'Question', 'input', 0),
            node('docs', 'Selected files', 'input', 0, out='object'),
            node('library', 'Inventory', 'check', 1, out='object', op='sources', arg=''),
            node('inspect', 'Find evidence', 'agent', 2, out='object', fields=['passage'],
                 access=dict(tools=list(tools), instructions=[]), prompt='Inspect the selected files.'),
            node('bundle', 'Possible material', 'script', 3, out='object', op='collect', arg=''),
            node('write', 'Answer', 'agent', 4, out='object', fields=['text'],
                 prompt='Use read_source on every file.' if direct else 'Answer with support from originals.',
                 access=dict(tools=[], instructions=[])),
            node('review', 'Check answer', 'review', 5, out='object', target='write',
                 criteria=['Support claims with originals.', 'Address the brief.'])
        ], [('choose','inspect','gate','only-true'),('docs','library'),('library','inspect'),
            ('brief','bundle'),('inspect','bundle'),('bundle','write','basis'),('write','review')])

    def run_sample(self, g, enabled):
        initial = copy.deepcopy(g)
        sample = dict(brief='hidden input')
        if enabled is not None:
            sample['choose'] = enabled
        result = evidence_routes.request(dict(graph=g, inputs=sample, limit=5))
        self.assertEqual(g, initial)
        self.assertNotIn('hidden input', str(result))
        self.assertNotIn('Support claims with originals.', str(result))
        return result

    def test_same_downstream_port_distinct_evidence_path(self):
        g = self.example()
        yes, no, unknown = [self.run_sample(g, enabled) for enabled in [True, False, None]]
        a, b = [steps(x)['write'] for x in [yes, no]]
        self.assertEqual(a['ports'], b['ports'])
        self.assertEqual([x['attempts']['base'] for x in (yes, no)], [4, 3])
        self.assertEqual(a['resources']['passage'], dict(source='inspect', port='basis', mode='read', relay=False))
        self.assertFalse(a['resources']['web'])
        self.assertFalse(a['resources']['issues'])
        self.assertIsNone(b['resources']['passage'])
        self.assertIn('originals', b['resources']['issues'])
        self.assertNotIn('resources', steps(no)['inspect'])
        self.assertNotIn('resources', steps(unknown)['write'])
        self.assertEqual(steps(unknown)['write']['status'], 'unknown')

    def test_listing_cannot_supply_text_and_search_is_an_excerpt(self):
        for tools,expected,issue in [(['list_sources'], None, 'originals'),
                                     (['search_sources'], 'search', 'excerpts'),
                                     (['read_source'], 'id', 'lookup')]:
            s = steps(self.run_sample(self.example(tools), True))
            via = s['write']['resources']['passage']
            self.assertEqual(via and via['mode'], expected)
            self.assertIn(issue, s['write']['resources']['issues'])
        direct = steps(self.run_sample(self.example(direct=True), True))['write']
        self.assertIn('read_here', direct['resources']['issues'])

    def test_direct_web_and_private_paths_never_imply_approval(self):
        g = self.example()
        writer = g['nodes'][-2]['config']
        writer['prompt'] = 'Search the web for current studies.'
        g['nodes'][-1]['config']['criteria'] = ['Include links.']
        g['nodes'][4]['config'].pop('access')
        r = steps(self.run_sample(g, True))['write']['resources']
        self.assertIn('web_here', r['issues'])
        self.assertEqual(r['lead']['source'], 'inspect')
        writer['prompt'] = 'Summarize only the supplied material. No public search.'
        r = steps(self.run_sample(g, True))['write']['resources']
        self.assertFalse(r['issues'])
        del writer['access']
        r = steps(self.run_sample(g, True))['write']['resources']
        self.assertIn('private', r['issues'])
        self.assertTrue(r['web'])

    def test_no_opening_when_there_is_no_linkable_inventory(self):
        g = build('only-true')
        g['nodes'][2]['config'].update(prompt='Read the original files.',
            access=dict(tools=['list_sources','read_source'], instructions=[]))
        result = evidence_routes.request(dict(graph=g, inputs=dict(brief='x', build=True)))
        r = steps(result)['draft']['resources']
        self.assertEqual(r['originals'], 'unlinked')
        self.assertIn('inventory', r['issues'])
        self.assertNotIn('resources', steps(result)['accept'])

    def test_join_projection_cannot_credit_discarded_text(self):
        g = self.example()
        g['nodes'].insert(6, node('keep', 'Keep brief', 'script', 4, op='field', arg='brief'))
        next(e for e in g['edges'] if e['to']=='write').update(to='keep')
        g['edges'].append({'from':'keep','port':'brief','to':'write','type':'text','when':'always'})
        write = steps(self.run_sample(g, True))['write']
        self.assertIsNone(write['resources']['passage'])
        self.assertIn('originals', write['resources']['issues'])

    def test_offline_upstream_cannot_be_counted_as_a_public_searcher(self):
        g = self.example()
        source = g['nodes'][4]['config']
        del source['access']
        source['prompt'] = 'Inspect the original files offline. No public research.'
        g['nodes'][-2]['config']['prompt'] = 'Use web research for this answer.'
        g['nodes'][-1]['config']['criteria'] = ['Source attribution.']
        result = steps(self.run_sample(g, True))
        self.assertIn('private', result['inspect']['resources']['issues'])
        resources = result['write']['resources']
        self.assertIsNone(resources['lead'])
        self.assertIn('web', resources['issues'])

    def test_private_local_task_can_still_require_a_direct_read(self):
        g = self.example()
        g['nodes'][-2]['config']['prompt'] = 'Read the original files yourself. No public research.'
        row = steps(self.run_sample(g, True))['write']['resources']
        self.assertIn('read_here', row['issues'])
        self.assertNotIn('web', row['issues'])
        g['nodes'][-2]['config']['prompt'] = 'Rely only on the supplied notes. Do not read the originals.'
        g['nodes'][-1]['config']['criteria'] = ['Cite the notes.']
        self.assertFalse(steps(self.run_sample(g, False))['write']['resources']['issues'])

    def test_no_execution_or_approval_from_graph_configuration(self):
        g = self.example()
        a = g['nodes'][-2]['config']['access']
        a['instructions'] = [{'id':'user/AGENTS.md', 'digest':'7'*64}]
        a['mcp'] = [dict(server='Sample service', registration='8'*64,
                         tools=[dict(name='lookup', digest='9'*64)])]
        r = self.run_sample(g, True)
        self.assertNotIn('user/AGENTS.md', str(r))
        self.assertNotIn('Sample service', str(r))
        self.assertEqual(steps(r)['write']['resources']['connected'], 1)
        self.assertNotIn('7'*64, str(r))
        self.assertEqual(steps(r)['write']['resources']['guidance'], 1)
