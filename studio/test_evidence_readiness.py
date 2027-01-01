"""In-memory graph and setting fixtures only. No Studio home or provider."""
from copy import deepcopy
import json
import unittest

from examples import node, cycle
from graph import digest
from evidence_readiness import inspect


WEB = dict(files=False, web=True, calls=12, kib=32)
FILES = dict(WEB, files=True, web=False)
RUN = ['inference']


def request(kind='file', depth='light'):
    return dict(kind=kind, target='secret-target', depth=depth)


def agent(name='author', prompt='Summarize the notes.', tools=None):
    extra = {} if tools is None else dict(access=dict(instructions=[], tools=tools))
    return node(name, 'secret-label', 'agent', 2, out='object', fields=['notes'], prompt=prompt, **extra)


def simple(prompt='Summarize the notes.', tools=None):
    return cycle('Notes', [node('topic', 'Topic', 'input', 0), agent(prompt=prompt, tools=tools)],
                 [('topic', 'author')])


def documents(tools=None, pin=''):
    return cycle('Documents', [
        node('docs', 'Documents', 'input', 0, out='object'),
        node('check', 'Check', 'check', 1, out='object', op='sources', arg=pin),
        agent(prompt='Read the files.', tools=tools)
    ], [('docs', 'check'), ('check', 'author')])


def branches(when):
    return cycle('Conditional', [
        node('enabled', 'Enabled', 'input', 0, out='boolean'),
        node('topic', 'Topic', 'input', 0),
        agent('lookup', 'Search the web.'),
        agent('report', 'Verify claims with web research.', [])
    ], [('enabled', 'lookup', 'choice', when), ('topic', 'lookup'), ('topic', 'report'), ('lookup', 'report')])


def codes(result):
    return {item['code'] for item in result['findings']}


class Readiness(unittest.TestCase):
    def test_ordinary_and_light_controls(self):
        for g in (simple(), simple(tools=[]), simple('Summarize the research notes.')):
            self.assertFalse(inspect(g, grants=RUN, policy=FILES)['findings'])
        self.assertFalse(inspect(simple('Search the web.'), grants=RUN, policy=WEB,
                                 requests=[request('search')])['findings'])
        self.assertFalse(inspect(documents(), grants=RUN, policy=FILES, reference=True)['findings'])

    def test_interpret_supplied_research_without_discovery(self):
        for prompt in ('Review competitive research using provided passages only.',
                       'Use only the supplied research. Do not search the web.'):
            result = inspect(simple(prompt, []), grants=RUN, policy=FILES)
            self.assertNotIn('research_path', codes(result))
            self.assertNotIn('empty_access', codes(result))
            self.assertFalse(result['missingResearch'])
        for prompt, expected in [('Inspect the original files. Do not search the web.', 'reader_path'),
                                 ('Do independent research.', 'research_path'),
                                 ('Do not send private data. Search the web.', 'web_path')]:
            self.assertIn(expected, codes(inspect(simple(prompt, []), grants=RUN, policy=FILES)))

    def test_empty_access_and_qualified_path(self):
        child = simple('Do independent research.', [])
        g = cycle('Parent', [node('topic', 'Topic', 'input', 0),
                             node('inner', 'Child', 'cycle', 1, out='object', pin=digest(child))],
                  [('topic', 'inner')], [child])
        result = inspect(g, grants=RUN, policy=WEB)
        self.assertEqual(codes(result), {'research_path', 'empty_access'})
        self.assertEqual(result['readers'], [])
        self.assertEqual(result['workers'], [])
        self.assertTrue(all(i['node'] == 'inner/author' and i['level'] == 'warning' for i in result['findings']))

    def test_local_selection_and_scope(self):
        g = documents(['read_source'])
        design = inspect(g, requests=[request()])
        self.assertEqual(design['readers'], ['author'])
        self.assertEqual(design['selectable'], ['docs'])
        self.assertFalse(design['workers'] or design['findings'])
        self.assertIn('select_originals', codes(inspect(g, grants=RUN, policy=FILES)))
        self.assertIn('no_selection', codes(inspect(documents(pin='a'*64), requests=[request()])))
        self.assertIn('no_reader', codes(inspect(documents(['list_sources']), reference=True,
                                                 grants=RUN, requests=[request()])))
        self.assertIn('no_search', codes(inspect(g, grants=RUN, reference=True, policy=WEB,
                                                 requests=[request('search')])))

    def test_distinct_targets_and_limits(self):
        requests = [request(k, 'deep') for k in ('url','file','repo','folder','image','pdf','search')]
        result = inspect(documents(), grants=[], reference=True, requests=requests,
                         policy=dict(WEB, calls=1), budget=dict(maximum=2, used=2))
        self.assertTrue({'exact_url', 'repository', 'binary', 'tool_budget', 'exhausted',
                         'inference', 'verify_selection'} <= codes(result))
        self.assertNotIn('depth', codes(result))
        self.assertIn('depth', codes(inspect(documents(['search_sources']), grants=RUN,
                                             reference=True, requests=[request('file', 'deep')])))

    def test_review_of_original_idea_needs_no_reader(self):
        r = inspect(simple('Review the original idea. Use only the supplied text.', []), grants=RUN)
        self.assertFalse(codes(r))
        self.assertIn('reader_path', codes(inspect(simple('Review the original files.', []), grants=RUN)))

    def test_criteria_and_attempts(self):
        g = cycle('Research', [node('topic', 'Topic', 'input', 0), agent(prompt='No tools.'),
                               node('verify', 'Review', 'review', 3, out='object', target='author',
                                    criteria=['Require deeper research.', 'Include citations.'])],
                  [('topic', 'author'), ('author', 'verify')])
        result = inspect(g, grants=RUN, policy=FILES, budget=dict(maximum=2, used=0))
        self.assertTrue({'research_path', 'restricted', 'depth', 'attempts'} <= codes(result))

    def test_unknown_optional_required_and_conflicting_wires(self):
        def check(g, inputs):
            return inspect(g, inputs=inputs, policy=WEB, grants=RUN, requests=[request('search')])
        g = branches('only-true')
        result = check(g, {'enabled': False})
        self.assertEqual(result['blocked'], ['lookup'])
        self.assertTrue({'route_blocked','web_path'} <= codes(result))
        for inputs in (None, {'enabled':'false'}):
            result = check(g, inputs)
            self.assertEqual(result['blocked'], [])
            self.assertIn('route_conditional', codes(result))
        for result in (check(g, {'enabled':True}), check(branches('true'), {'enabled':False})):
            self.assertNotIn('route_blocked', codes(result))
            self.assertNotIn('web_path', codes(result))
        g['edges'].append(dict(g['edges'][0], port='second', when='only-false'))
        self.assertIn('route_blocked', codes(check(g, None)))

    def test_restrictions_and_constant_template(self):
        self.assertFalse(inspect(simple('No web search. Summarize the supplied notes.'), grants=RUN,
                                 policy=FILES)['findings'])
        self.assertIn('restricted', codes(inspect(simple('No web search.'), grants=RUN, policy=WEB,
                                                  requests=[request('search')])))
        g = cycle('Static', [
            node('topic', 'Topic', 'input', 0), agent('search', 'Search the web.'),
            node('preset', 'Template', 'script', 2, op='template', arg='secret-preset'),
            agent('report', 'Verify claims with web research.', [])
        ], [('topic','search'), ('search','preset'), ('preset','report','query')])
        result = inspect(g, grants=RUN, policy=WEB)
        self.assertTrue({'web_path', 'fixed_query'} <= codes(result))
        self.assertNotIn('secret-', json.dumps(result))
        g['nodes'][2]['config']['arg'] = '{search}'
        self.assertFalse(inspect(g, grants=RUN, policy=WEB)['findings'])

    def test_boolean_through_pin(self):
        child = cycle('Nested', [node('flag', 'Flag', 'input', 0, out='boolean'),
                                 node('pass', 'Preserve', 'script', 1, out='boolean', op='identity', arg=''),
                                 agent(prompt='Search the web.')],
                      [('flag', 'pass'), ('pass','author','ok','only-false')])
        g = cycle('Root', [node('yes', 'Yes', 'input', 0, out='boolean'),
                           node('nested', 'Child', 'cycle', 1, out='object', pin=digest(child))],
                  [('yes','nested')], [child])
        result = inspect(g, inputs={'yes':True}, grants=RUN, policy=WEB, requests=[request('search')])
        self.assertEqual(result['blocked'], ['nested/author'])
        self.assertIn('route_blocked', codes(result))
        self.assertFalse(inspect(g, inputs={'yes':False}, grants=RUN, policy=WEB,
                                 requests=[request('search')])['findings'])

    def test_passages_follow_real_review_output_not_reviewer_context(self):
        g = cycle('Reconcile', [
            node('brief', 'Brief', 'input', 0),
            agent('author', tools=[]), agent('backing'),
            node('judge', 'Verify', 'review', 3, out='object', target='author', criteria=['Compare.']),
            agent('writer', 'Read the original files.', [])],
            [('brief', 'author'), ('author', 'backing'), ('author', 'judge', 'artifact'),
             ('backing', 'judge', 'context'), ('judge', 'writer', 'reviewed')])
        row = inspect(g)['passages']['writer']
        self.assertFalse(row['routes'] or row['limited'])
        del g['nodes'][1]['config']['access']
        row = inspect(g)['passages']['writer']
        self.assertEqual(row['routes'], [dict(source='author', port='reviewed', mode='default',
                                             conditional=False, relay=False, target='writer', direct=False)])

    def test_passages_track_selected_fields_discarded_values_and_named_inputs(self):
        g = cycle('Select notes', [
            node('brief', 'Brief', 'input', 0), agent('reader'), agent('other', tools=[]),
            node('combined', 'Combine', 'script', 3, out='object', op='collect', arg=''),
            node('pick', 'Choose', 'script', 4, out='object', op='field', arg='second'),
            node('memo', 'Memo', 'script', 5, op='field', arg='notes'),
            agent('writer', 'Read the original files.', [])],
            [('brief', 'reader'), ('brief', 'other'), ('reader', 'combined', 'first'),
             ('other', 'combined', 'second'), ('combined', 'pick'), ('pick', 'memo'),
             ('memo', 'writer', 'reviewed')])
        self.assertFalse(inspect(g)['passages']['writer']['routes'])
        g['nodes'][4]['config']['arg'] = 'first'
        self.assertEqual(inspect(g)['passages']['writer']['routes'][0]['source'], 'reader')
        g['nodes'][5].update(config=dict(op='count', arg=''), out='number')
        g['edges'][-1]['type'] = 'number'
        self.assertFalse(inspect(g)['passages']['writer']['routes'])

    def test_only_possible_text_and_real_source_tools(self):
        g = cycle('Summarize', [
            node('brief', 'Brief', 'input', 0), agent('reader'), agent('writer', tools=[])],
            [('brief', 'reader'), ('reader', 'writer')])
        cfg = g['nodes'][1]['config']
        for tools, expected in (([], None), (['list_sources'], None), (['search_sources'], 'search'),
                                (['read_source'], 'id'), (['list_sources','read_source'], 'read')):
            cfg['access'] = dict(instructions=[], tools=tools)
            routes = inspect(g)['passages']['writer']['routes']
            self.assertEqual([r['mode'] for r in routes], [expected] if expected else [])
        for part in (dict(type='boolean'), dict(type='integer'), dict(type='string', enum=['yes','no']),
                     dict(type='array', items=dict(type='number'))):
            cfg['contract'] = dict(version=1, schema=dict(type='object', required=['notes'],
                                   additionalProperties=False, properties=dict(notes=part)))
            self.assertFalse(inspect(g)['passages']['writer']['routes'])

    def test_earlier_branch_can_skip_while_join_and_recipient_run(self):
        g = cycle('Optional reader', [
            node('flag', 'Use evidence', 'input', 0, out='boolean'),
            node('brief', 'Brief', 'input', 0), agent('reader'),
            node('combine', 'Combine', 'script', 3, out='object', op='collect', arg=''),
            agent('writer', 'Use supplied evidence.', [])],
            [('brief', 'reader'), ('flag', 'reader', 'allow', 'only-true'),
             ('brief', 'combine'), ('reader', 'combine'), ('combine', 'writer')])
        def view(inputs):
            row = inspect(g, inputs=inputs)['passages']['writer']
            self.assertFalse(row['skipped'])
            return row['routes']
        self.assertTrue(view({})[0]['conditional'])
        self.assertFalse(view({'flag':True})[0]['conditional'])
        self.assertFalse(view({'flag':False}))
        g['edges'][1]['when'] = 'true'
        self.assertFalse(view({'flag':False})[0]['conditional'])

    def test_only_compatible_routes_offer_a_reader(self):
        import evidence_report
        import engine
        from evidence_readiness import passage_routes
        g = branches('only-true')
        # A default reader is unusable when no local collection can be selected.
        self.assertEqual(passage_routes(engine._Plan(g)), {})
        result = evidence_report.preflight(dict(verb='preflight', graph=g, inputs={'enabled':' false\n'},
            grants=RUN, policy=WEB, budget=None, reference=False, terms=1))
        self.assertEqual(result['readiness']['blocked'], ['lookup'])
        g['edges'].append(dict(g['edges'][0], to='report', port='omit', when='only-false'))
        result = inspect(g)
        self.assertFalse(result['passages']['report']['routes'])
        self.assertIn('web_path', codes(result))

    def test_intermediate_format_restricts_the_available_text(self):
        schema = dict(version=1, schema=dict(type='object', required=['notes'], additionalProperties=False,
                      properties=dict(notes=dict(type='string', enum=['yes','no']))))
        g = cycle('Narrow', [node('topic', 'Brief', 'input', 0), agent('source'),
                             node('hold', 'Only yes or no', 'check', 2, op='schema', out='object',
                                  arg=json.dumps(schema)), agent('writer', tools=[])],
                  [('topic', 'source'), ('source', 'hold'), ('hold', 'writer')])
        self.assertFalse(inspect(g)['passages']['writer']['routes'])
        del schema['schema']['properties']['notes']['enum']
        g['nodes'][2]['config']['arg'] = json.dumps(schema)
        self.assertEqual(inspect(g)['passages']['writer']['routes'][0]['source'], 'source')

    def test_reader_in_one_pin_is_not_available_to_another_start(self):
        child = simple()
        g = cycle('Pins', [node('input', 'Brief', 'input', 0),
                          node('left', 'Left', 'cycle', 1, out='object', pin=digest(child)),
                          node('right', 'Right', 'cycle', 1, out='object', pin=digest(child)),
                          agent('writer', tools=[])],
                  [('input', 'left'), ('input', 'right'), ('left', 'writer')], [child])
        result = inspect(g)
        self.assertEqual(['left/author'], [r['source'] for r in result['passages']['writer']['routes']])
        self.assertNotIn('secret-', json.dumps(result))

    def test_private_content_and_bad_graph(self):
        g = simple('Search for "secret-prompt".')
        values = dict(inputs={'topic':'secret-value'}, grants=RUN, policy=WEB, requests=[request('search')])
        saved = deepcopy((g, values))
        result = inspect(g, **values)
        self.assertIn('fixed_query', codes(result))
        self.assertNotIn('secret-', json.dumps(result))
        self.assertEqual((g, values), saved)
        g['nodes'][0]['id'] = 'secret-?'
        result = inspect(g, **values)
        self.assertEqual(codes(result), {'graph'})
        self.assertNotIn('secret-', json.dumps(result))



class DestinationTests(unittest.TestCase):
    """All paths are synthetic. No Script, model, filesystem or source calls."""
    def draft(self, port='directory', extra=False, key='destination', stdin='@all', argv=()):
        nodes = [node(key, 'Repository to read', 'input', 0),
                 node('brief', 'Brief', 'input', 0), agent(tools=[]),
                 node('writer', 'Save', 'program', 3, source='print("fixture")',
                      language='python', stdin=stdin, argv=list(argv), timeout=5, maxBytes=2048)]
        return cycle('Notes', nodes, [('brief', 'author'), ('author', 'writer', 'note'),
                                     (key, 'writer', port)] + ([(key, 'author')] if extra else []))

    def report(self, data, **settings):
        import evidence_report
        return evidence_report.preflight(dict(verb='preflight', graph=self.draft(**settings), inputs=data,
                                              grants=RUN, policy=None, reference=False,
                                              budget=dict(maximum=5, used=0), terms=0))

    def test_directory_argument_is_output_for_both_names(self):
        for key in ('dest', 'destination'):
            with self.subTest(key=key):
                r = self.report({key:'/work/repos/export', 'brief':'Commit the player action'},
                                key=key, stdin='note', argv=['directory'])
                self.assertEqual([], r['suggestions'])
                self.assertEqual([key], r['readiness'].get('destinations'))

    def test_mixed_unknown_or_unused_directory_remains_reviewable(self):
        for key in ('dest', 'destination'):
            for settings in (dict(extra=True, argv=['directory']), dict(port='other', argv=['other']), dict(argv=[])):
                with self.subTest(key=key, settings=settings):
                    r = self.report({key:'/work/repos/export', 'brief':'Supplied note'},
                                    key=key, stdin='note', **settings)
                    self.assertFalse(r['readiness'].get('destinations'))
                    hint, = r['suggestions']
                    self.assertEqual(('repo', '/work/repos/export'), (hint['kind'], hint['locator']))

    def test_directory_argument_preserves_explicit_reads_and_branch_constraints(self):
        for key in ('dest', 'destination'):
            for brief, locator, ref, excluded in (
                    (f'Read README.md in {key}.', '/work/repos/export', '', []),
                    (f'Inspect {key}.', '/work/repos/export', '', []),
                    (f'Inspect the repository in {key} on branch dev, exclude main.',
                     '/work/repos/export', 'dev', ['main']),
                    ('Read repo /work/source on branch dev, exclude main.', '/work/source', 'dev', ['main'])):
                with self.subTest(key=key, brief=brief):
                    r = self.report({key:'/work/repos/export', 'brief':brief}, key=key,
                                    stdin='note', argv=['directory'])
                    self.assertEqual([('repo', locator, ref, excluded)],
                                     [(s['kind'], s['locator'], s['ref'], s['excluded']) for s in r['suggestions']])

        r = self.report(dict(dest='/work/repos/export', brief='Read README.md. Write to dest.'),
                        key='dest', stdin='note', argv=['directory'])
        self.assertEqual(['dest'], r['readiness'].get('destinations'))

    def test_gameplay_commit_is_not_a_read_or_git_selector(self):
        for key in ('dest', 'destination'):
            with self.subTest(key=key):
                brief = f'Write to the {key} and Commit the player action.'
                r = self.report({key:'/work/repos/export', 'brief':brief}, key=key,
                                stdin='note', argv=['directory'])
                self.assertEqual([], r['suggestions'])
        for brief, ref in (('Commit the player action', ''),
                           ('Commit the player action. Read repo /work/repos/source on branch dev.', 'dev')):
            with self.subTest(brief=brief):
                hint, = self.report(dict(brief=brief, references='/work/repos/source'),
                                    key='references', port='repository')['suggestions']
                self.assertEqual(('repo', '/work/repos/source', ref, []),
                                 (hint['kind'], hint['locator'], hint['ref'], hint['choices']))

    def test_destination_cannot_hide_listing_coordinated_read_or_unknown_name(self):
        for key, instruction in [('dest', 'Read src and dest.'),
                                 ('DEST', 'List files in DEST.'),
                                 ('destination', 'Scan src and the destination.'),
                                 ('d_est', 'Inspect d_est.'),
                                 ('de-st', 'Export here.')]:
            with self.subTest(key=key, instruction=instruction):
                x = self.report({key:'/work/export', 'brief':instruction}, key=key,
                                stdin='note', argv=['directory'])
                self.assertEqual(['/work/export'], [s['locator'] for s in x['suggestions']])

    def test_commit_articles_do_not_select_nouns_or_abbreviated_hashes(self):
        for instruction, ref in [('Commit the cafe order.', ''),
                                 ('Commit the cafe order. Use branch dev.', 'dev'),
                                 ('At commit the deadbeef.', ''), ('commit: deadbeef', ''),
                                 ('Commit the ' + 'be'*20, 'be'*20)]:
            with self.subTest(instruction=instruction):
                row, = self.report(dict(brief='Read repo /work/source. ' + instruction))['suggestions']
                self.assertEqual(ref, row['ref'])
        self.assertFalse(self.report(dict(dest='/work/repos/export',
                        brief='Write to dest and commit the cafe order.'), key='dest')['suggestions'])

    def test_explicit_git_selectors_and_conflicts_stay_visible(self):
        sha = 'ab' * 20
        for selector, ref in (('commit: player', 'player'), ('commit '+sha, sha), (sha, sha),
                              ('branch player', 'player'), ('ref refs/heads/player', 'refs/heads/player'),
                              ('branch dev or branch main', ''), ('branch dev, exclude dev', '')):
            with self.subTest(selector=selector):
                hint, = self.report(dict(brief='Read repo /work/source at '+selector))['suggestions']
                self.assertEqual(('repo', '/work/source', ref), (hint['kind'], hint['locator'], hint['ref']))
                if not ref:
                    self.assertTrue(hint['risk'])
                    if 'exclude' in selector:
                        self.assertEqual(['dev'], hint['excluded'])

    def test_program_destinations_do_not_request_originals(self):
        for value in ('/fake/exports', '/fake/repos/export', '/fake/My Notes', '/Reports dev', '/Releases main', '~/exports/demo/'):
            before = dict(destination=value, brief='Supplied note')
            r = self.report(dict(before))
            self.assertEqual([], r['suggestions'])
            self.assertEqual(['destination'], r['readiness']['destinations'])
            self.assertEqual([], r['readiness']['missingResearch'])
            self.assertEqual([], r['readiness']['findings'])
        self.assertEqual(['outputFolder'], self.report({'outputFolder':'/fake/out'},
                                                        key='outputFolder')['readiness']['destinations'])

    def test_attempt_and_permission_checks_are_independent_of_source_requests(self):
        import evidence_report
        data = dict(verb='preflight', graph=self.draft(), inputs=dict(destination='/work/repos/out'),
                    grants=[], policy=None, reference=False, budget=dict(maximum=0,used=0), terms=0)
        r = evidence_report.preflight(data)['readiness']
        self.assertEqual({'inference','exhausted'}, codes(r))
        self.assertEqual(dict(calls=1, remaining=-1, changes=[], dynamic=False), r['correctionBudget'])
        r = evidence_report.preflight(dict(data, grants=RUN, budget=dict(maximum=1,used=0)))['readiness']
        self.assertFalse(codes(r))
        self.assertNotIn('correctionBudget', r)

    def test_owner_can_explicitly_request_both_roles_for_one_folder(self):
        for key in ('/fake/repos/export', '/fake/other'):
            r = self.report(dict(destination='/fake/repos/export',
                                 brief='Read repo ' + key + ' on branch dev, not main'))
            self.assertEqual([(key,'repo','dev',['main'])], [(s['locator'], s['kind'], s['ref'], s['excluded'])
                                                              for s in r['suggestions']])
            self.assertIn('no_selection', {x['code'] for x in r['readiness']['findings']})
        r = self.report({'destination':'/work/repos/out','brief':'Read /work/notes'})
        self.assertEqual(['folder'], [x['kind'] for x in r['suggestions']])

    def test_reference_by_role_and_scope_inside_destination_survive(self):
        for inputs in (dict(destination='/project', brief='Compare files in the destination on branch dev, exclude main.'),
                       dict(destination='/project', brief='Check differences in output folder on branch dev excluding main.'),
                       dict(destination='/project', brief='Inspect repository in destination on branch dev excluding main'),
                       dict(destination='/project branch dev exclude main', brief='/project'),
                       dict(destination='/project', brief='The destination is also a source. Use dev not main.')):
            s, = self.report(inputs)['suggestions']
            self.assertEqual((s['kind'], s['locator'], s['ref'], s['excluded']), ('repo','/project','dev',['main']))
        r = self.report(dict(destination='/work/export', brief='Read repo /one and write results to the destination.'))
        self.assertEqual(['/one'], [s['locator'] for s in r['suggestions']])

    def test_only_a_citation_of_the_current_script_result_skips_a_new_read(self):
        from unittest.mock import patch
        import engine, evidence_requests as requests, evidence_scope
        from test_text_receipt import receipt
        plan = engine._Plan(self.draft())
        path = '/work/Notes.txt'
        text = 'Verified output: ' + path
        state = dict(status='completed', version='b'*64, output=dict(receipt('Résumé'), path=path))
        result = dict(event='completed', node='writer', version=state['version'], scriptResult='c'*64)
        run = dict(inputs={'destination':'/work'}, states={'writer':state}, events=[result])
        def preview(value=text):
            with patch('builtins.open', side_effect=AssertionError('no file reads')):
                return requests.followup(run, plan, value)['suggestions']
        self.assertEqual([], preview())
        self.assertEqual([], preview(dict(answer='Cite verified output: "/work/Notes.txt"')))
        for value in ('Read ' + path, text + ' and inspect it', text + '\nRead ' + path,
                      'Verified output: /work/Other.txt', dict(answer=text, action='Read it')):
            self.assertTrue(preview(value), value)
        for change in (dict(version='d'*64), dict(status='pending'),
                       dict(output=dict(state['output'], sha256='e'*64)),
                       dict(output=dict(state['output'], bytesMatch=False))):
            with patch.dict(state, change):
                self.assertTrue(preview())
        with patch.dict(result, scriptResult=''):
            self.assertTrue(preview())
        run['events'].append(dict(event=evidence_scope.EVENT, origin=requests.origin(path)))
        self.assertTrue(preview())

    def test_later_git_constraints_can_refer_to_the_directory(self):
        import engine, evidence_requests
        plan = engine._Plan(self.draft())
        run = dict(inputs=dict(destination='/project'), states={},
                   events=[dict(event='revise', note='Compare the destination on branch dev, exclude main.')])
        s, = evidence_requests.hints(evidence_requests.owner(run, plan))['suggestions']
        self.assertEqual((s['locator'], s['ref'], s['excluded']), ('/project','dev',['main']))

    def test_existing_source_keeps_its_locator(self):
        import engine, evidence_requests, evidence_scope
        locator = '/work/repos/export'
        for key in ('destination', 'dest'):
            plan = engine._Plan(self.draft(key=key))
            run = dict(inputs={key:locator}, states={},
                       events=[dict(event=evidence_scope.EVENT, origin=evidence_requests.origin(locator))])
            hint, = evidence_requests.hints(evidence_requests.owner(run, plan))['suggestions']
            self.assertEqual(hint['locator'], locator)
            self.assertEqual(hint['kind'], 'repo')

    def test_a_name_alone_cannot_hide_a_source(self):
        for args in ({'extra':True}, {'port':'repository'}, {'key':'references'}):
            r = self.report({args.get('key','destination'):'/work/repos/project'}, **args)
            self.assertEqual('repo', r['suggestions'][0]['kind'])
            self.assertFalse(r['readiness'].get('destinations'))
        for value in ('Read /notes', '/tmp/out and /refs', '/dir\nReview repo /src', 'https://example.org/docs'):
            self.assertTrue(self.report({'destination':value})['suggestions'])

    def test_follow_up_request_can_name_output_as_a_source(self):
        import evidence_requests, engine
        plan = engine._Plan(self.draft())
        run = dict(inputs=dict(destination='/work/repos/export'), events=[], states={})
        self.assertFalse(evidence_requests.hints(evidence_requests.owner(run, plan))['suggestions'])
        run['events'].append(dict(event='revise', note='Read repo /work/repos/export. Exclude main.'))
        hint, = evidence_requests.hints(evidence_requests.owner(run, plan))['suggestions']
        self.assertEqual(['main'], hint['excluded'])


if __name__ == '__main__':
    unittest.main()
