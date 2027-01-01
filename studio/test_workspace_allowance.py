"""Offline consistency tests only. Every reply and measurement is invented."""
from copy import deepcopy
import tempfile
import unittest

import audit
import engine
import examples
import graph


class WorkspaceAllowance(unittest.TestCase):
    def setUp(self):
        g = examples.cycle('Synthetic form', [
            examples.node('seed', 'Seed', 'input', 0),
            examples.node('draft', 'Label', 'agent', 1, out='object', fields=['word'], prompt='Copy')
        ], [('seed', 'draft')])
        self.plan = engine._Plan(g)
        def reply(prompt, schema, cancel):
            output = {'word': 'Mint'}
            return output, dict(
                adapter='codex', provider='openai', auth='chatgpt', available=True,
                attempted=True, outcome='completed', structured=True, tools=False,
                ephemeral=True, guardedTrial=False, creditsAllowed=False, includedCheck=True,
                callDigest=graph.digest('fixture'), outputDigest=graph.digest(output),
                reservePercent=0, allowanceUsedPercent=100, allowanceAudit=dict(version=1,
                    pre=dict(ordinaryUsageAllowed=True, usedPercent=99),
                    post=dict(ordinaryUsageAllowed=True, usedPercent=100)))
        with tempfile.TemporaryDirectory() as home:
            e = engine.Engine(home, reply)
            self.run_data = e.advance(e.create(g, {'seed': 'Mint'}, ['inference'], call_limit=1))
        self.assertEqual(self.run_data['status'], 'completed')

    def test_policy_requires_explicit_zero_included_workspace(self):
        audit.trace(self.run_data, self.plan, workspace_reserve=0)
        for field, value in (('guardedTrial', None), ('guardedTrial', True), ('reservePercent', 1),
                             ('creditsAllowed', None), ('available', False), ('available', None)):
            with self.subTest(field=field, value=value):
                run = deepcopy(self.run_data)
                p = run['events'][4]['provenance']
                if value is None:
                    del p[field]
                else:
                    p[field] = value
                audit.trace(run, self.plan, require_allowance=True)
                with self.assertRaises(ValueError):
                    audit.trace(run, self.plan, workspace_reserve=0)
        for flag in ('mock', 'synthetic', 'simulated'):
            for target in ('event', 'run', 'provenance'):
                run = deepcopy(self.run_data)
                event = run['events'][4]
                {'run': run, 'event': event, 'provenance': event['provenance']}[target][flag] = True
                with self.assertRaises(ValueError):
                    audit.trace(run, self.plan, workspace_reserve=0)
        for reserve in (False, -1, 100, 0.0, '0'):
            with self.assertRaises(ValueError):
                audit.trace(self.run_data, self.plan, workspace_reserve=reserve)

    def test_attempt_grant_and_observations_are_independent(self):
        run = deepcopy(self.run_data)
        run['grants'].append('usageCredits')
        run['events'][0]['request'] = graph.digest([run['graph'], run['inputs'], run['grants'],
                                                    False, dict(callLimit=1)])
        audit.trace(run, self.plan)
        with self.assertRaises(ValueError):
            audit.trace(run, self.plan, workspace_reserve=0)
        for scenario in ('pre', 'post', 'inactive', 'credits', 'absent', 'skipped', 'last'):
            with self.subTest(scenario=scenario):
                run = deepcopy(self.run_data)
                event = run['events'][4]
                p = event['provenance']
                pair = p['allowanceAudit']
                if scenario in ('pre', 'post'):
                    del pair[scenario]
                if scenario == 'inactive':
                    pair['pre']['ordinaryUsageAllowed'] = False
                if scenario == 'credits':
                    p['creditsAllowed'] = True
                if scenario == 'skipped':
                    pair['post']['usedPercent'] = None
                if scenario == 'last':
                    pair['pre']['usedPercent'] = 100
                if scenario == 'absent':
                    del p['allowanceAudit']
                    del event['allowanceAuditDigest']
                    audit.trace(run, self.plan)
                else:
                    event['allowanceAuditDigest'] = engine._allowance_digest(run['id'], event)
                with self.assertRaises(ValueError):
                    audit.trace(run, self.plan, workspace_reserve=0)
