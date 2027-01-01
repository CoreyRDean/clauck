"""Synthetic proposals and static graph checks. Never request a live provider or run."""
from copy import deepcopy
import unittest

import builder
import builder_resources
import engine
from examples import cycle, node
import graph


def brief():
    return cycle('Idea workshop', [
        node('brief', 'Brief', 'input', 0),
        node('docs', 'Documents', 'input', 0, out='object'),
        node('build', 'Build?', 'input', 0, out='boolean'),
        node('inventory', 'Confirm inventory', 'check', 1, out='object', op='sources', arg=''),
        node('decide', 'Compare fairly, recommend or stop', 'agent', 2, out='object',
             prompt='Compare the hidden draft.', fields=['result'], access=dict(instructions=[],tools=[])),
        node('review', 'Verify claims', 'review', 3, out='object', target='decide',
             criteria=['Preserve options.', 'Require support from originals.']),
        node('optional', 'Build if asked', 'agent', 4, out='object',
             prompt='Summarize the approved outcome.', fields=['plan'])
    ], [('brief','decide'), ('inventory','decide'), ('docs','inventory'), ('decide','review'),
        ('review','optional'), ('build','optional','decision','only-true')])


def suggestion(**changes):
    row = dict(node='decide', kind='tool', name='read_source', reason='Verify decisive evidence.',
               data='Selected passages from operator-approved originals.')
    return dict(row, **changes)


def editable(g):
    draft = deepcopy(g)
    draft['packages'] = {}
    for n in draft['nodes']:
        n['config'].pop('access', None)
    return draft


def rename(draft, old, new):
    for n in draft['nodes']:
        if n['id'] == old:
            n['id'] = new
        if n['config'].get('target') == old:
            n['config']['target'] = new
    for edge in draft['edges']:
        for key in ('from','to'):
            if edge[key] == old:
                edge[key] = new


class Resources(unittest.TestCase):
    def test_planning_prohibition_is_not_a_retrieval_request(self):
        def codes(prompt):
            g = cycle('Planning', [node('brief', 'Brief', 'input', 0),
                node('plan', 'Research planner', 'agent', 1, out='object',
                     prompt=prompt, fields=['terms'], access=dict(instructions=[], tools=[]))],
                [('brief', 'plan')])
            saved = deepcopy(g)
            result = dict(graph=g)
            builder_resources.report(result, g, g, [])
            self.assertEqual(saved, g)
            return {r['code'] for r in result.get('resourceFindings', [])}

        self.assertEqual({'supplied_only'}, codes('Propose search terms. Plan only. Do not search the web.'))
        self.assertIn('research_path', codes('Search the web for public studies.'))
        self.assertIn('research_path', codes('Search the web. Do not send private data.'))
        self.assertIn('original_input', codes('Inspect the original documents. Do not search the web.'))
        self.assertIn('original_input', codes('Read the original.'))
        self.assertNotIn('original_input', codes('Create an original visual design.'))
        self.assertNotIn('original_input', codes('Review the original idea using only the supplied text.'))

    def setUp(self):
        self.g = brief()
        self.intent = 'Evaluate the brief, compare originals and build only when approved.'
        self.calls, self.saved = [], []

    def turn(self, draft, **options):
        reply = dict(graph=graph.encode(draft).decode(), question='', summary='Proposal')
        def invoke(prompt, schema):
            self.calls.append((prompt, schema))
            return reply, dict(adapter='codex', outputDigest=graph.digest(reply))
        return builder.propose(self.g, self.intent, invoke, self.saved.append, share=True, **options)

    def test_safe_context_hidden_shared_and_local_unverified_guidance(self):
        access = self.g['nodes'][4]['config']['access']
        access.update(tools=['list_sources'], instructions=[dict(id='studio/local-hidden', digest='b'*64),
                      dict(id='user/AGENTS.md', digest='c'*64)],
                      mcp=[dict(server='Private server', registration='d'*64,
                                tools=[dict(name='private-tool',digest='e'*64)])])
        for share in (False, True):
            view = builder.preview(self.g, self.intent, share, True)
            self.assertTrue(view['capabilityContext'])
            body = graph.loads(view['prompt'][len(builder.RULES):])
            context = body['capabilities']
            self.assertEqual(context['configuredAgents']['optional'], 'default')
            self.assertEqual(context['configuredAgents']['decide'],
                dict(mode='explicit', tools=['list_sources'], skills=1, instructions=1, connectedTools=1))
            self.assertEqual(context['possibleDocumentInputs'], ['docs'])
            self.assertEqual(context['reviews']['review'], dict(target='decide',criteria=2))
            for hidden in ('local-hidden', 'AGENTS.md', 'Private server', 'private-tool', 'b'*64, 'd'*64):
                self.assertNotIn(hidden, view['prompt'])
            self.assertEqual('Require support from originals.' in view['prompt'], share)
            self.assertEqual('Compare the hidden draft.' in view['prompt'], share)
        result = self.turn(editable(self.g))
        self.assertEqual(self.g, result['graph'])
        self.assertIn('unverified_guidance', {r['code'] for r in result['resourceFindings']})

    def test_intent_factory_style_route_repair_then_review_without_automatic_grants(self):
        original = deepcopy(self.g)
        draft = editable(self.g)
        draft['edges'][-1].update(port='only-true', when='always')
        draft['nodes'][4]['config']['prompt'] = 'Call read_source to verify decisive passages.'
        with self.assertRaises(builder.InvalidProposal) as rejection:
            self.turn(draft)
        self.assertEqual(rejection.exception.repair, 'connections')
        self.assertIn('when', str(rejection.exception))
        self.assertFalse(self.saved)
        draft['edges'][-1]['when'] = 'only-true'
        with self.assertRaises(builder.InvalidProposal) as rejection:
            self.turn(draft, repair='connections')
        self.assertEqual(rejection.exception.repair, 'evidence')
        self.assertFalse(self.saved)
        draft['resourceSuggestions'] = [suggestion(), suggestion(kind='skill', name='Review sources')]
        result = self.turn(draft, repair=['connections','evidence'])
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(len(self.saved), 1)
        self.assertIn(builder_resources.BRANCH, self.calls[1][0])
        self.assertNotIn('Call read_source to verify decisive passages.', self.calls[2][0])
        self.assertEqual(self.g, original)
        self.assertEqual(result['resourceSuggestions'], draft['resourceSuggestions'])
        self.assertNotIn('resourceSuggestions', result['graph'])
        self.assertEqual(result['graph']['nodes'][4]['config']['access'], dict(instructions=[],tools=[]))
        findings = {i['code']:i for i in result['resourceFindings']}
        self.assertTrue({'reader','changed_task','proposed_tool'} <= findings.keys())
        self.assertEqual((findings['reader']['review'], findings['reader']['criterion']), ('review',1))
        self.assertEqual(self.saved[0]['format'], 12)
        restored = builder.reopen(self.saved[0])
        for key in ('graph','resourceSuggestions','resourceFindings'):
            self.assertEqual(restored[key], result[key])
        self.assertTrue(restored['sameInstructions'])
        # Engine routing only. No model call or run creation.
        plan = engine._Plan(result['graph'])
        for choice in (False, True):
            states = dict(review=dict(status='completed',output={'result':'draft'},version=1),
                          build=dict(status='completed',output=choice,version=1))
            self.assertEqual(plan.inputs(states,'optional') is not False, choice)

    def test_conditional_port_is_not_a_destination_gate(self):
        for when in ('always', 'true', 'false', 'only-false'):
            draft = editable(self.g)
            draft['edges'][-1].update(port='only-true', when=when)
            with self.assertRaises(builder.InvalidProposal) as caught:
                self.turn(draft)
            self.assertEqual(caught.exception.repair, 'connections')
        self.assertFalse(self.saved)
        draft['edges'][-1]['when'] = 'only-true'
        result = self.turn(draft)
        self.assertEqual(builder.reopen(self.saved[0])['graph'], result['graph'])

    def test_no_reassignment_or_reserving_live_privileges(self):
        self.g['nodes'][4]['config'].pop('access')
        draft = editable(self.g)
        rename(draft, 'decide', 'replacement')
        draft['nodes'][4]['config']['access'] = dict(tools=['read_source'], instructions=[])
        result = self.turn(draft)
        self.assertEqual(result['graph']['nodes'][4]['config']['access'],dict(instructions=[],tools=[]))
        self.assertTrue({'new_agent','removed_agent'} <= {i['code'] for i in result['resourceFindings']})
        self.assertEqual(builder.reopen(self.saved[0])['graph'], result['graph'])

    def test_invalid_suggestions_are_not_assignments(self):
        for rows in ([suggestion(node='brief')], [suggestion(kind='grant')], [suggestion(name='../path')],
                     [suggestion(data='')], [suggestion(access={})], [suggestion()]*2, 'invalid'):
            with self.assertRaises(builder.InvalidProposal):
                self.turn(dict(editable(self.g), resourceSuggestions=rows))
        self.assertFalse(self.saved)

    def test_reserved_alias_and_nested_target(self):
        draft = editable(self.g)
        rename(draft, 'decide', 'prototype')
        draft['resourceSuggestions'] = [suggestion(node='prototype')]
        result = self.turn(draft)
        self.assertEqual(result['resourceSuggestions'][0]['node'], 'prototype_step')
        child = self.g
        self.g = cycle('Parent', [node('brief', 'Input', 'input', 0),
            node('docs', 'Docs', 'input', 0, out='object'), node('build', 'Build', 'input', 0, out='boolean'),
            node('body', 'Child', 'cycle', 1, out='object', pin=graph.digest(child))],
            [('brief','body'), ('docs','body'), ('build','body')], [child])
        result = self.turn(dict(editable(child), resourceSuggestions=[suggestion()]),path=['body'])
        self.assertEqual(result['resourceSuggestions'][0]['node'], 'body/decide')
        self.assertTrue(all(i['node'].startswith('body/') for i in result['resourceFindings']))
        self.assertEqual(builder.reopen(self.saved[-1])['resourceSuggestions'], result['resourceSuggestions'])

    def test_research_focus_uses_the_same_limits_as_setup(self):
        import evidence_readiness as hints
        from pathlib import Path
        js = (Path(__file__).parent/'web/agent-tools.js').read_text()
        pattern = hints._SUPPLIED.pattern.replace(r'\w', r'\p{L}\p{N}_')
        self.assertIn('const limitedTask=/'+pattern+'/iu;', js)
        self.assertTrue(hints.supplied_only('Use only supplied papers.'))
        self.assertFalse(hints.supplied_only('Search the web. TeamMemo remains private.'))
        self.assertTrue(hints.supplied_only('TeamMemo remains private.'))
        self.assertTrue(hints.supplied_only('Search the web. This remains private.'))
        self.assertTrue(hints.supplied_only('No web search. My notes stay private.'))
        self.assertTrue(hints.supplied_only('Search the web. Notes stay private. Local only.'))
        self.assertFalse(hints.supplied_only('Do not use private information in web searches.'))
        self.assertTrue(hints.supplied_only('Keep this private. Do not use private data in web searches.'))

    def test_public_research_that_omits_private_details_does_not_flag_an_inherited_private_task(self):
        draft = editable(self.g)
        draft['nodes'][6]['config']['prompt'] = 'Do not send private data. Search the web.'
        codes = {r['code'] for r in self.turn(draft)['resourceFindings'] if r['node'] == 'optional'}
        self.assertNotIn('private_default', codes)
        self.assertIn('research_setup', codes)

    def test_no_reader_false_positive_is_advisory_and_private_mode_visible(self):
        draft = editable(self.g)
        draft['nodes'][4]['config']['prompt'] = 'Use only verified upstream excerpts.'
        draft['nodes'][6]['config']['prompt'] = 'Keep this private.'
        result = self.turn(draft)
        findings = {r['code']:r for r in result['resourceFindings']}
        self.assertEqual(findings['reader']['level'], 'warning')
        self.assertEqual(findings['private_default']['node'], 'optional')
        self.assertNotIn('resourceSuggestions', result)

    def test_large_review_is_specific_and_does_not_mutate_other_steps(self):
        # Synthetic 58-step topology. The brief flows through an existing chain.
        prior = 'brief'
        for i in range(51):
            name = 'stage' + str(i)
            self.g['nodes'].append(node(name, 'Stage', 'script', i % 10, op='identity', arg=''))
            self.g['edges'].append({'from':prior, 'to':name, 'type':'text', 'port':'text', 'when':'always'})
            prior = name
        self.g['edges'][0]['from'] = prior
        graph.validate(self.g)
        view = builder.preview(self.g, self.intent, False, True)
        self.assertTrue(view['capabilityContext'])
        self.assertLess(view['bytes'], builder.PROMPT_BYTES)
        draft = editable(self.g)
        draft['nodes'][4]['config']['prompt'] = 'Use supplied excerpts.'
        result = self.turn(draft)
        self.assertEqual(result['graph']['nodes'][7:], self.g['nodes'][7:])
        self.assertEqual(result['graph']['edges'], self.g['edges'])
        readers = [row for row in result['resourceFindings'] if row['code']=='reader']
        self.assertEqual([r['node'] for r in readers], ['decide'])
        self.assertEqual(readers[0]['criterion'],1)
        self.assertNotIn('resourceSuggestions', result)
        draft['nodes'][5]['config']['criteria'] = ['Preserve options.']
        draft['nodes'][4]['config']['prompt'] = 'Do independent research.'
        result = self.turn(draft)
        self.assertTrue(any(r['code']=='research_path' for r in result['resourceFindings']))

    def test_format_ten_replay_does_not_change_prior_defaults_or_prompt(self):
        self.g['nodes'][4]['config'].pop('access')
        draft = editable(self.g)
        rename(draft, 'decide', 'old')
        legacy = builder._preview_input(self.g,self.intent,True,repair='connections',attachments=10)[0]
        self.assertNotIn('resourceSuggestions', legacy)
        self.assertNotIn(builder_resources.BRANCH, legacy)
        reply = dict(graph=graph.encode(draft).decode(), summary='', question='')
        record = dict(format=10, base=graph.digest(self.g), source=self.g, intent=self.intent,
                      share=True, repair='connections', request=graph.digest([legacy,builder.SCHEMA]),
                      requestBinding=graph.digest([self.intent, True, 'connections', None, None, None, False]),
                      reply=reply, response=graph.digest(reply), provenance={}, result=graph.digest(draft))
        restored = builder.reopen(record)
        self.assertFalse(restored['sameInstructions'])
        self.assertEqual(restored['graph'], draft)
        self.assertNotIn('resourceFindings', restored)


if __name__ == '__main__':
    unittest.main()
