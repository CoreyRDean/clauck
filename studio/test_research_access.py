"""Offline checks for Builder advice, usable access and journal evidence."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import agent_files
import agent_search
import audit
import builder_resources
import engine
import evidence_report
import graph
import inspection
import resource_plan
from examples import cycle, node


POLICY = dict(files=True, web=True, calls=12, kib=32)


def scout(prompt='Find peer-reviewed studies on urban shade.', *, criterion=None, empty=False):
    config = dict(prompt=prompt, fields=['report'])
    if empty:
        config['access'] = dict(tools=[], instructions=[])
    nodes = [node('idea', 'Idea', 'input', 0),
             node('scout', 'Survey', 'agent', 1, out='object', **config)]
    edges = [('idea', 'scout')]
    if criterion:
        nodes.append(node('judge', 'Evidence check', 'review', 2, out='object',
                          target='scout', criteria=[criterion]))
        edges.append(('scout', 'judge'))
    return graph.validate(cycle('Shade study', nodes, edges))


def readiness(g, terms=0, policy=POLICY, inputs=None):
    return evidence_report.preflight(dict(verb='preflight', graph=g, inputs=inputs or {},
        grants=['inference'], policy=policy, reference=False, budget=None, terms=terms))['readiness']


class ResearchAccess(unittest.TestCase):
    def test_proposal_points_to_launch_without_setting_access(self):
        g = scout()
        prior = deepcopy(g)
        findings = resource_plan.inventory(dict(graph=g))['findings']
        self.assertTrue(any(f['code']=='research_setup' and f['node']=='scout' for f in findings))
        self.assertNotIn('urban shade', str(findings))
        self.assertEqual(prior, g)
        self.assertEqual('default', builder_resources.context(g, 'research', False)['configuredAgents']['scout'])
        # No dynamic setting or query in a stored Builder request.
        self.assertNotIn('urban shade', str(builder_resources.context(g, 'research', False)))

    def test_zero_approved_terms_is_no_route(self):
        for prompt in ['Find peer-reviewed studies.', 'Investigate external evidence.',
                       'Find peer-reviewed articles.', 'Locate peer reviewed sources.',
                       'Find published research.', 'Find public evidence. Do not include private information.',
                       'Locate original publications.', 'Search the web for findings.']:
            g = scout(prompt)
            for policy in (POLICY, dict(POLICY, web=False), None):
                with self.subTest(prompt=prompt, policy=policy):
                    result = readiness(g, policy=policy)
                    self.assertEqual(['scout'], result['missingResearch'])
                    self.assertTrue(any(f['node']=='scout' and f['code'] in ('research_path','web_path')
                                        for f in result['findings']))
            self.assertEqual([], readiness(g, terms=1)['missingResearch'])
        self.assertEqual(['scout'], readiness(scout(empty=True), terms=1)['missingResearch'])

    def test_criteria_and_private_tasks(self):
        g = scout('Prepare the table.', criterion='Cite independent academic sources.')
        self.assertEqual(['scout'], readiness(g)['missingResearch'])
        findings = resource_plan.inventory(dict(graph=g))['findings']
        row = next(f for f in findings if f['code']=='research_setup')
        self.assertEqual((row['review'], row['criterion']), ('judge',0))
        for prompt in ['Summarize the research notes.', 'Plan a research project.',
                       'Use only supplied passages to find academic sources.',
                       'Research the private collection. No outside research.',
                       'Do not search the web. Use supplied material only.',
                       'Review the supplied peer-reviewed studies.', 'Organize the bibliography.',
                       'Find peer-reviewed studies. Only use the supplied documents.',
                       'Do not find public evidence.', 'Gather studies from the provided files only.']:
            with self.subTest(prompt=prompt):
                g = scout(prompt)
                self.assertEqual([], readiness(g)['missingResearch'])
                self.assertFalse(any(f['code']=='research_setup' for f in
                                     resource_plan.inventory(dict(graph=g))['findings']))

    def test_conditional_and_indirect(self):
        from test_evidence_readiness import branches
        g = branches('only-true')
        active = readiness(g, inputs=dict(enabled=True))
        self.assertIn('lookup', active['missingResearch'])
        self.assertNotIn('lookup', readiness(g, inputs=dict(enabled=False))['missingResearch'])
        with_web = readiness(g, terms=1, inputs=dict(enabled=True))
        self.assertFalse(any(f['code']=='web_path' for f in with_web['findings']))
        self.assertFalse(with_web['missingResearch'])

    def test_built_in_routes_do_not_substitute_for_each_other(self):
        from test_evidence_readiness import documents
        g = documents()
        g['nodes'][-1]['config']['prompt'] = 'Search the web and inspect original papers.'
        self.assertEqual('both', readiness(g)['researchNeeds']['author'])
        self.assertEqual('original', readiness(g, terms=1)['researchNeeds']['author'])
        data = dict(verb='preflight', graph=g, inputs={}, grants=['inference'],
                    policy=POLICY, reference=True, budget=None)
        self.assertEqual('web', evidence_report.preflight(dict(data, terms=0))['readiness']['researchNeeds']['author'])
        self.assertFalse(evidence_report.preflight(dict(data, terms=1))['readiness']['missingResearch'])

        g = scout('Find published studies.', empty=True)
        g['nodes'][1]['config']['access']['mcp'] = [dict(server='Clock', registration='d'*64,
                                                      tools=[dict(name='localTime', digest='e'*64)])]
        self.assertEqual(['scout'], readiness(g, terms=1)['missingResearch'])
        self.assertTrue(any(f['code']=='research_setup' for f in resource_plan.inventory(dict(graph=g))['findings']))

    def test_explicit_search_must_reach_the_named_step(self):
        g = scout()
        g['nodes'].append(node('again','Second survey','agent',2,out='object',fields=['data'],
                              prompt='Search the web for independent evidence.',
                              access=dict(tools=[],instructions=[])))
        g['edges'].append(dict(g['edges'][0], **{'from':'scout','to':'again','type':'object'}))
        self.assertEqual(['again'],readiness(g, terms=1)['missingResearch'])
        g['nodes'][-1]['config']['prompt']='Summarize the supplied excerpts.'
        self.assertFalse(readiness(g, terms=1)['missingResearch'])

    def test_empty_selection_requires_operator_in_proposal(self):
        host = SimpleNamespace(home=None)
        g = scout(empty=True)
        edit = dict(path=[], node='scout', useDefaults=True)
        data = dict(graph=g, base=graph.digest(g), mode='proposal', changes=[edit], selection=None, confirm=None)
        r = resource_plan.request(host, data)
        self.assertNotIn('access', r['graph']['nodes'][1]['config'])
        self.assertIn('access', g['nodes'][1]['config'])
        self.assertIsNone(r['changes'][0]['after'])
        self.assertTrue(resource_plan.request(host, dict(data,confirm=r['comparison']))['applied'])
        for bad in [dict(data,mode='run'), dict(data,mode='save'), dict(data,graph=scout(),base=graph.digest(scout())),
                    dict(data,changes=[dict(edit,tools=[])]),dict(data,changes=[dict(edit,useDefaults=1)])]:
            with self.assertRaises(ValueError):
                resource_plan.request(host, bad)
        g['nodes'][1]['config']['access']['tools'] = ['list_sources']
        with self.assertRaises(ValueError):
            resource_plan.request(host, dict(data,base=graph.digest(g)))

    def test_historical_count_survives_lost_grant_and_rejects_tampering(self):
        for approved in ((), ('garden shade',)):
            with self.subTest(approved=len(approved)), tempfile.TemporaryDirectory() as root:
                def invoke(prompt, schema, cancel, reader):
                    reader.call('list_files', {})
                    if approved:
                        reader.call('search_web', dict(query=approved[0]))
                    return dict(report='Only a lead.'), dict(synthetic=True, tools=True)
                service = engine.Engine(Path(root).resolve(), invoke)
                key, _ = service.create_once(scout(), dict(idea='Street trees'), ['inference'], 'c'*32, call_limit=1)
                service.work_grant = agent_files.Grant(Path(root).resolve(), service.peek(key), POLICY, terms=approved)
                with patch.object(agent_search, 'search', return_value=dict(text='A synthetic excerpt.')) as send:
                    run = service.advance(key)
                self.assertEqual(send.call_count, len(approved))
                self.assertEqual(run['status'], 'completed')
                plan = engine._Plan.for_run(run)
                audit.trace(run, plan)
                self.assertNotIn('garden shade', json.dumps(run))
                index = next(i for i, e in enumerate(run['events']) if 'workTools' in e)
                start = run['events'][index]
                self.assertEqual(start['publicSearchCount'], len(approved))
                timeline = inspection.timeline(run['events'])
                self.assertEqual(timeline[index]['publicSearchCount'], len(approved))
                self.assertNotIn('publicSearchBinding', timeline[index])
                self.assertNotIn('folderEnabled', timeline[index])
                local = inspection.timeline(run['events'], local_tools=True)
                self.assertEqual(local[index], dict(timeline[index], folderEnabled=True))
                self.assertNotIn('garden shade', json.dumps(local))
                for changed in (True, -1, 'unchecked', 3):
                    bad = deepcopy(run)
                    bad['events'][index]['publicSearchCount'] = changed
                    with self.assertRaises(ValueError):
                        audit.trace(bad, plan)
                # Older starts with no count stay readable and unknown.
                del start['publicSearchCount'], start['publicSearchBinding']
                audit.trace(run, plan)
                self.assertNotIn('publicSearchCount', inspection.timeline(run['events'])[index])
