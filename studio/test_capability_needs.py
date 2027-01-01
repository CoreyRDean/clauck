"""Maker requirements, windows and dispatch. All inputs and providers are synthetic."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import agent_files
import app
import audit
import engine
import graph
import plan_inspection as plan
from examples import node, cycle


POLICY = dict(files=False, web=True, calls=5, kib=32)
EMPTY = dict(instructions=[], tools=[])
TOPIC = dict(approved=True, agents={'author':'general'}, topic='Maple trees', limit=2)


def draft(needs=None, *, access=None, branch=False, title='Return a title.'):
    cfg = dict(fields=['title'],prompt=title)
    if access is not None:
        cfg['access'] = deepcopy(access)
    if needs is not None:
        cfg['needs'] = needs
    nodes = [node('brief','Your idea','input',0),
             node('author','Author','agent',2,out='object', **cfg)]
    wires = [('brief','author')]
    if branch:
        nodes.append(node('want','Research','input',0,out='boolean'))
        wires.append(('want','author','active','only-true'))
    return cycle('Comparison',nodes,wires)


class Needs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.calls = []
        def send(*args,reader=None,**options):
            self.calls.append(reader)
            return dict(title='Maple'),dict(simulated=True,tools=bool(reader))
        self.provider = send
        self.engine = engine.Engine(self.root,send)

    def start(self, g, **extra):
        return self.engine.create_once(g,dict(brief='An idea',**extra),['inference'],'c'*32,call_limit=1)[0]

    def test_needs_are_closed_metadata_and_never_a_permission(self):
        for bad in [None, {}, [], 'browser', {'path':'required'}, {'images':True},
                    {'read_source':['required']},{'read_source':'allowed'},
                    {'choose_searches':'required','search_web':'optional'}]:
            g = draft()
            g['nodes'][1]['config']['needs'] = bad
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError,'needs|mode'):
                graph.validate(g)
        g = draft({'images':'optional', 'working_files':'optional'}, access=EMPTY)
        cloned = graph.validate(graph.loads(graph.encode(g)))
        self.assertEqual(g,cloned)
        self.assertEqual(graph.effects(g),['inference'])
        self.assertEqual(cloned['nodes'][1]['config']['access'],EMPTY)
        g['nodes'][0]['config']['needs'] = {'images':'optional'}
        with self.assertRaises(ValueError):
            graph.validate(g)

    def test_optional_does_not_open_resources(self):
        g = draft(dict(working_files='optional', browser='optional', choose_searches='optional'))
        key = self.start(g)
        done = self.engine.advance(key)
        self.assertEqual(done['status'],'completed')
        self.assertEqual(self.calls,[None])
        audit.trace(done,engine._Plan(g))

    def test_no_skill_supplies_a_browser_and_no_text_author_needs_a_disk(self):
        a = dict(instructions=[dict(id='user/AGENTS.md',digest='e'*64)],tools=[])
        g = draft({'browser':'required'},access=a)
        graph.validate(g)
        with self.assertRaisesRegex(ValueError,'Browser tests'):
            self.start(g)
        self.assertFalse(self.calls)
        plan.check_start(draft(title='Return the source as text. Do not test it in a browser.',access=EMPTY))

    def test_required_source_and_file_needs_are_distinct(self):
        for key in ('list_sources','search_sources','read_source'):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError,'original'):
                plan.check_start(draft({key:'required'}))
        g = draft(dict(read_source='required'),access=dict(instructions=[],tools=['search_sources']))
        n = g['nodes'][1]
        self.assertEqual(plan.matches(n,True,dict(POLICY,files=True),1),{'read_source':'restricted'})
        n['config'].pop('access')
        self.assertEqual(plan.matches(n,False,dict(POLICY,files=True),1),{'read_source':'originals'})
        self.assertEqual(plan.matches(n,True,None,0),{'read_source':'selected'})

    def test_no_default_revival_on_an_explicit_empty_selection(self):
        g = draft(dict(search_web='required'),access=EMPTY)
        with self.assertRaisesRegex(ValueError,'Public search'):
            self.start(g)
        with self.assertRaisesRegex(ValueError,'Public search'):
            plan.require_resources(engine._Plan(g),policy=POLICY,research=TOPIC)

    def test_topic_is_per_recipient_and_uses_a_separate_call_to_open_the_task(self):
        g = draft(dict(choose_searches='required',working_files='required'))
        p = engine._Plan(g)
        valid = dict(POLICY,files=True)
        plan.require_resources(p,policy=valid,research=TOPIC)
        for opts in [dict(terms=1,policy=valid),dict(policy=valid,research=dict(TOPIC,agents={'other':'general'})),
                     dict(policy=dict(valid,calls=2),research=TOPIC),dict(policy=POLICY,research=TOPIC)]:
            with self.subTest(opts=opts),self.assertRaisesRegex(ValueError,'requires'):
                plan.require_resources(p, **opts)
        self.assertEqual(plan.resources(p,policy=valid,research=TOPIC)[0]['states']['choose_searches'],'selected')

    def test_windows_reject_blank_search_before_creation_but_do_not_touch_an_old_occurrence(self):
        studio = app.Studio(self.root/'studio',invoke=self.provider)
        self.addCleanup(studio.pool.shutdown)
        data = dict(graph=draft(dict(search_web='required')),inputs=dict(brief='Mint'),grants=['inference'],
                    occurrence='b'*32,callLimit=0,workTools=dict(confirmed=True,policy=POLICY))
        with self.assertRaisesRegex(ValueError,'requires Public search'):
            studio.request('start',data,local_log=True)
        self.assertFalse(studio.engine._path(data['occurrence']).exists())
        approved = dict(data,workTools=dict(data['workTools'],terms=['Plants']))
        self.assertTrue(studio.request('start',approved,local_log=True)['created'])
        studio.wait_for_work()
        with self.assertRaises(agent_files.ChangedTools):
            studio.request('start',data,local_log=True)
        self.assertFalse(studio.request('start',approved,local_log=True)['created'])
        self.assertFalse(self.calls)

    def test_skipped_branch_is_never_a_grant_or_a_stop(self):
        g = draft(dict(browser='required'),branch=True)
        p = engine._Plan(g)
        self.assertEqual(plan.resources(p,design=True)[0]['route'],'conditional')
        self.assertEqual(plan.resources(p,dict(want=False))[0]['route'],'skipped')
        plan.require_resources(p,dict(want=False))
        with self.assertRaisesRegex(ValueError,'Browser'):
            plan.require_resources(p,dict(want=True))
        done = self.engine.advance(self.start(g,want=False))
        self.assertEqual(done['status'],'completed')
        self.assertEqual(done['states']['author']['status'],'skipped')
        self.assertFalse(self.calls)

    def test_reconnect_changes_the_effective_scope_not_the_original_graph(self):
        g = draft(dict(search_web='required'))
        key = self.start(g)
        run = self.engine.peek(key)
        self.engine.work_grant = agent_files.Grant(self.root,run,POLICY,terms=())
        paused = self.engine.advance(key)
        self.assertEqual(paused['status'],'paused')
        self.assertEqual(paused['events'][-1]['reason'],'agent_setup')
        self.assertEqual(paused['callBudget']['used'],0)
        self.assertEqual(paused['states']['author']['attempts'],0)
        self.assertFalse(self.calls)
        self.engine.work_grant = agent_files.Grant(self.root,run,POLICY,terms=('Maple',))
        self.engine.action(key,'resume')
        done = self.engine.advance(key)
        self.assertEqual((done['status'],len(self.calls)),('completed',1))
        self.assertEqual(done['graph'],g)
        self.assertFalse(any(e['event']=='work-tool' for e in done['events']))
        audit.trace(done,engine._Plan(g))

    def test_lost_grant_blocks_even_if_the_prior_policy_allowed_files(self):
        g = draft(dict(working_files='required'))
        key = self.start(g)
        self.engine.work_grant = agent_files.Grant(self.root,self.engine.peek(key),dict(POLICY,files=True))
        self.engine.work_grant = None
        run = self.engine.advance(key)
        self.assertEqual(run['status'],'paused')
        self.assertEqual(run['events'][-1]['issue'],'files')
        self.assertEqual(run['callBudget']['used'],0)
        self.assertFalse(self.calls)
    def test_skipped_explicit_reader_requires_consent_but_no_originals_even_on_reopen(self):
        studio = app.Studio(self.root/'s',invoke=self.provider)
        self.addCleanup(studio.stop)
        g = draft(dict(read_source='required'),branch=True,access=dict(instructions=[],tools=['read_source']))
        def review(**args):
            return dict(confirmed=True,ticket=studio.request('agent-review',args,local_log=True)['ticket'])
        args = dict(graph=g,rawInputs=dict(brief='A word',want='false'),grants=['inference'],
                    occurrence='c'*32,callLimit=0)
        with self.assertRaisesRegex(ValueError,'access|consent'):
            studio.request('start',args,local_log=True)
        key = studio.request('start',dict(args,accessConsent=review(graph=g)),local_log=True)['id']
        studio.wait_for_work()
        history = studio.engine.peek(key)
        self.assertNotIn('reference',history)
        self.assertEqual(history['states']['author']['status'],'skipped')
        studio.request('agent-reconnect',dict(id=key,accessConsent=review(id=key)),local_log=True)
        audit.trace(history,engine._Plan(g))
        self.assertFalse(self.calls)
        for flags in [{},dict(want=True),dict(want='false')]:
            self.assertTrue(plan.requires_originals(engine._Plan(g),flags))
        with self.assertRaisesRegex(ValueError,'Read original'):
            studio.request('start',dict(args,occurrence='d'*32,accessConsent=review(graph=g),
                rawInputs=dict(brief='A word',want='true')),local_log=True)
        with self.assertRaisesRegex(ValueError,'Choose local references'):
            self.start(g,want=True)

    def test_explicit_source_reader_without_run_tools_has_a_separate_budget(self):
        g = draft(dict(list_sources='required',read_source='required'),
                  access=dict(instructions=[],tools=['list_sources','read_source']))
        g['nodes'].append(node('sibling','Notes','agent',2,out='object',fields=['text'],
                               prompt='Make notes',needs=dict(working_files='required')))
        g['edges'].append(dict(g['edges'][0],to='sibling'))
        p = engine._Plan(graph.validate(g))
        self.assertEqual(engine.work_agents(p),{'sibling'})
        policy = dict(POLICY,files=True,web=False,calls=1)
        plan.require_resources(p,policy=policy,reference=True)
        self.assertFalse(plan.resources(p,policy=policy,reference=True)[0]['missing'])
        g['nodes'][1]['config'].pop('access')
        with self.assertRaisesRegex(ValueError,'requires'):
            plan.require_resources(engine._Plan(g),policy=policy,reference=True)

    def test_builder_describes_requirements_without_gaining_or_dropping_access(self):
        import builder
        g = draft(dict(images='optional'),access=EMPTY)
        offered = draft(dict(images='optional',choose_searches='required'))
        requests, receipts = [], []
        def reply(prompt,schema):
            requests.append(graph.loads(prompt[len(builder.RULES):]))
            answer = dict(graph=graph.encode(offered).decode(),question='',summary='Check the public sources.')
            return answer,dict(adapter='codex', outputDigest=graph.digest(answer))
        result = builder.propose(g,'Research public names.',reply,receipts.append,share=True)
        self.assertEqual(len(requests),1)
        self.assertEqual(requests[0]['agentNeeds'],builder.NEEDS_GUIDE)
        self.assertEqual(receipts[0]['format'],builder.NEEDS_FORMAT)
        restored = builder.reopen(receipts[0])
        self.assertTrue(restored['sameInstructions'])
        self.assertEqual(restored['graph'],result['graph'])
        cfg = result['graph']['nodes'][1]['config']
        self.assertEqual(cfg['access'],EMPTY)
        self.assertEqual(cfg['needs'],offered['nodes'][1]['config']['needs'])
        with self.assertRaisesRegex(ValueError,'Agent-selected searches'):
            plan.check_start(result['graph'])
        offered['nodes'][1]['config']['needs'] = dict(images='required')
        with self.assertRaisesRegex(ValueError,'preserve existing needs'):
            builder.propose(g,'Research public names.',reply,share=True)
        offered['nodes'][1]['config'].pop('needs')
        result = builder.propose(g,'Condense the draft.',reply,share=True)
        self.assertEqual(result['graph']['nodes'][1]['config'],g['nodes'][1]['config'])

    def test_requirements_only_proposal_compares_and_rechecks_exact_changes_without_a_grant(self):
        host = app.Studio(self.root/'test',invoke=self.provider)
        self.addCleanup(host.stop)
        for access in [None, EMPTY]:
            g = draft(access=access)
            change = dict(path=[],node='author',needs=dict(browser='required'))
            args = dict(graph=g,base=graph.digest(g),selection=None,mode='proposal',changes=[change],confirm=None)
            def op(**edits):
                return host.request('resource-plan',dict(args,**edits),local_log=True)
            preview = op()
            proof = preview['comparison']
            self.assertNotIn('applied',preview)
            self.assertEqual(preview['changes'][0]['needs'],dict(before=None,after=change['needs']))
            with self.assertRaisesRegex(ValueError,'Compare'):
                op(confirm=proof,changes=[dict(change,needs=dict(browser='optional'))])
            with self.assertRaises(ValueError):
                op(confirm=proof,mode='run')
            applied = op(confirm=proof)['graph']
            self.assertNotIn('needs',g['nodes'][1]['config'])
            self.assertEqual(applied['nodes'][1]['config'],dict(g['nodes'][1]['config'],needs=change['needs']))
            view = host.request('resource-inventory',dict(graph=applied),local_log=True)
            self.assertEqual(view['requirements'][0]['missing'],'browser')
        self.assertFalse(self.calls or host.agent_reviews or host.work_grants or host.saved_graphs([]))

    def test_cog_carries_only_the_declared_needs_and_rechecks_at_the_nested_path(self):
        import cogs
        config = dict(prompt='Research',fields=['title'],needs=dict(choose_searches='required'))
        child = cogs.build(dict(name='Research',version='1.0.0',
            step=dict(id='author',label='Author',kind='agent',out='object',config=config),
            inputs=[dict(port='brief',type='text',when='always',required=False)]))
        outer = cycle('Research note',[node('topic','Topic','input',0),
            node('process','Process','cycle',1,out='object',pin=graph.digest(child))],
            [('topic','process','brief')],[child])
        g = graph.validate(graph.loads(graph.encode(outer)))
        p = engine._Plan(g)
        self.assertEqual(engine.work_agents(p),{'process/author'})
        result = plan.resources(p,policy=POLICY,research=TOPIC)
        self.assertEqual(result[0]['missing'],'choose_searches')
        plan.require_resources(p,policy=POLICY,research=dict(TOPIC,agents={'process/author':'general'}))
        self.assertFalse(graph.has_access(g))

    def test_preflight_counts_each_criterion_one_time_and_the_immediate_revision(self):
        import evidence_report
        import test_builder_attempt_plan
        data = dict(verb='preflight',graph=test_builder_attempt_plan.source(),inputs=dict(text='Blue'),
                    grants=['inference'],policy=None,reference=False,budget=dict(maximum=5,used=1),terms=0)
        report = evidence_report.preflight(data)['readiness']['correctionBudget']
        self.assertEqual((report['calls'],report['remaining'],report['dynamic']),(3,1,False))
        row, = report['changes']
        self.assertEqual((row['calls'],row['reviews'],row['scripts']),(3,2,0))
        self.assertEqual(row['triggers'],['check:1/critic'])
        g = draft(dict(choose_searches='required'),branch=True)
        args = dict(data,graph=g,policy=POLICY,inputs=dict(brief='Moon',want='true'))
        def active(**changes):
            r, = evidence_report.preflight(dict(args,**changes))['readiness']['requirements']
            return r['route'],r['missing']
        self.assertEqual(active(),('active','choose_searches'))
        self.assertEqual(active(research=dict(agents=['author'],limit=2)),('active',None))
        self.assertEqual(active(inputs=dict(want='false')),('skipped',None))
        self.assertEqual(active(inputs={}),('conditional','choose_searches'))
        self.assertFalse(self.calls)

    def test_utf8_escaping_exact_request_boundary_and_invalidating_a_byte(self):
        g = draft()
        n = g['nodes'][1]
        port = g['edges'][0]['port']
        empty,_ = engine._request(n,{}, {port:''})
        prefix = 'é"\n' * 150
        used = len(engine._request(n,{}, {port:prefix})[0].encode())
        self.assertEqual(used-len(empty.encode()),900)
        pad = graph.LIMIT-used
        text = prefix + 'é ' * (pad//3) + ' ' * (pad%3)
        for ok in [False,True]:
            value = text if ok else text+'!'
            key,_ = self.engine.create_once(g,{'brief':value},['inference'],('b' if ok else 'a')*32,call_limit=1)
            result = self.engine.advance(key)
            self.assertEqual(result['callBudget']['used'], int(ok))
            self.assertEqual(len(self.calls),int(ok))
            if ok:
                self.assertEqual(result['status'],'completed')
                audit.trace(result,engine._Plan(g))
            else:
                state = result['states']['author']
                self.assertEqual(state['status'],'failed')
                self.assertIn('2,000,001 bytes',state['error'])
                self.assertEqual(state['attempts'],0)
                self.assertTrue(state['inputIssue'])
                self.assertNotIn(prefix,state['error'])

    def test_schedule_cannot_reserve_a_slot_for_unavailable_tools(self):
        import schedules
        service = schedules.Schedules(self.root,self.engine,clock=lambda:60)
        for need in ('browser','working_files','search_web','choose_searches'):
            data = dict(id='proof', revision=1, graph=draft({need:'required'},branch=True),
                        inputs=dict(brief='Sample',want=True),grants=['inference'],step=False,callLimit=1,
                        rule=dict(type='manual'),confirmed=True)
            with self.subTest(need), self.assertRaisesRegex(ValueError,'requires'):
                service.request('scheduleEnroll',data)
            self.assertEqual(service.request('scheduleList',{})['schedules'],[])
        data['inputs']['want'] = False
        row, = service.request('scheduleEnroll',data)['schedules']
        result = service.request('scheduleFire',dict(id='proof',expected=row['checkpoint'],confirmed=True))
        self.assertEqual(len(result['admitted']),1)
        self.assertFalse(self.calls)

    def test_existing_schedule_stays_readable_but_an_invalid_fire_cannot_leave_a_reservation(self):
        import schedules
        from unittest.mock import patch
        service = schedules.Schedules(self.root,self.engine,clock=lambda:60)
        data = dict(id='proof', revision=1,graph=draft(dict(working_files='required')),
                    inputs=dict(brief='Sample'),grants=['inference'],step=False,callLimit=1,
                    rule=dict(type='manual'),confirmed=True)
        # Represent a previously admitted revision. Reopening it must not activate it.
        with patch.object(plan,'require_resources'):
            row, = service.request('scheduleEnroll',data)['schedules']
        self.assertEqual(service.request('scheduleEnroll',data)['schedules'],[row])
        with self.assertRaisesRegex(ValueError,'requires'):
            service.request('scheduleFire',dict(id='proof',expected=row['checkpoint'],confirmed=True))
        self.assertEqual(service.request('scheduleList',{})['schedules'],[row])
        self.assertFalse(self.calls)

    def test_pinned_instruction_bytes_precede_reservation_and_stay_private(self):
        import agent_access
        import agent_catalog
        secret = 'é"\n' * 50
        row = agent_catalog.add(self.root,'note',secret)
        pin = dict(id=row['id'],digest=row['digest'])
        g = draft(access=dict(instructions=[pin],tools=[]))
        agent = g['nodes'][1]
        port = g['edges'][0]['port']
        base = len(engine._request(agent,{}, {port:''})[0].encode())
        for i, room in enumerate((100,2000)):
            value = 'z' * (graph.LIMIT-base-room)
            key,_ = self.engine.create_once(g,dict(brief=value),['inference'],str(i)*32,call_limit=1)
            self.engine.agent_grant = agent_access.Grant(self.root,self.engine.peek(key))
            done = self.engine.advance(key)
            self.assertEqual(done['callBudget']['used'],i)
            self.assertEqual(len(self.calls),i)
            self.assertEqual(done,self.engine.peek(key))
            if i:
                audit.trace(done,engine._Plan(g))
            else:
                self.assertNotIn(secret,str(done))
                self.assertEqual(done['states']['author']['attempts'],0)
                error = next(e for e in done['events'] if e['event']=='model-input-error')
                self.assertGreater(error['instructionBytes'],200)
                error['instructionBytes'] += 1
                with self.assertRaisesRegex(ValueError,'Invalid model input failure'):
                    audit.trace(done,engine._Plan(g))

    def test_assisted_form_and_cycle_input_refusals_do_not_use_model_attempts(self):
        from test_gate_contract import form
        from test_dynamic_cycle import request
        for i, (step, size, message) in enumerate((
                (request(maxSteps=4,maxIterations=0),70000,'64 KiB'),
                (node('gate','Choose','human',1,out='object',prompt='Choose',form=form('guided')),
                 1999000,'bytes'),
                (node('gate','Choose','human',1,out='object',prompt='Choose',form=form('adaptive')),
                 1999940,'2 MB'))):
            g = cycle('Plan',[node('input','Input','input',0),step],[('input',step['id'])])
            key,_ = self.engine.create_once(g,dict(input='a'*size),['inference'],str(i)*32,call_limit=1)
            result = self.engine.advance(key)
            with self.subTest(step['id'],size=size):
                self.assertEqual(result['callBudget']['used'],0)
                self.assertFalse(self.calls)
                self.assertIn(message,result['states'][step['id']]['error'])
                self.assertFalse(any(e['event']=='started' and e['node']==step['id'] for e in result['events']))
                self.assertEqual(result,self.engine.peek(key))

    def test_schema_limit_is_distinct_from_the_encoded_task(self):
        value = graph.SCHEMA_LIMIT - len(graph.encode(dict(description='')))
        schema = dict(description='é'*(value//2)+' '*(value%2))
        self.assertIsNone(engine.request_size_error('é'*(graph.LIMIT//2),schema))
        schema['description']+='0'
        self.assertIn('65,537 bytes',engine.request_size_error('tiny',schema))

    def test_repeated_input_and_review_sources_include_all_copies_without_a_second_call(self):
        g = draft()
        g['edges'].append(dict(g['edges'][0],port='again'))
        inputs = dict(brief='é ' * 350000)
        key,_ = self.engine.create_once(g,inputs,['inference'],'d'*32,call_limit=2)
        result = self.engine.advance(key)
        self.assertIn('Combined inputs',result['states']['author']['error'])
        self.assertFalse(self.calls)
        g = draft()
        g['nodes'].append(node('check','Review','review',3,out='object',target='author',criteria=['Read all']))
        g['edges'].append({'from':'author','to':'check','type':'object','port':'draft','when':'always'})
        def large(*args,**kw):
            self.calls.append('send')
            return dict(title='É ' * 350000),dict(tools=False,simulated=True)
        self.engine.invoke = large
        key,_ = self.engine.create_once(g,inputs,['inference'],'e'*32,call_limit=2)
        result = self.engine.advance(key)
        self.assertEqual(self.calls,['send'])
        self.assertEqual(result['states']['author']['status'],'completed')
        self.assertIn('Nothing was sent',result['states']['check']['error'])
        self.assertEqual(result['states']['check']['attempts'],0)
        self.assertEqual(result['callBudget']['used'],1)
        self.assertEqual(result,self.engine.peek(key))

    def test_correction_history_and_local_receipt_can_tip_a_valid_draft_over_the_limit(self):
        g = draft()
        p = engine._Plan(g)
        n = g['nodes'][1]
        state = engine._ready()
        state['feedback'] = [dict(previous='é ' * 340000, note='Edit', repair=dict(localCheck='!'))]
        data = dict(brief='é ' * 325000)
        preview = dict(states={k:engine._ready() for k in p.nodes},events=[])
        self.assertIsNone(engine.model_input_error(preview,p,'author',data,{},state))
        state['feedback'][0]['repair']['localCheck'] = '\n' * 3000
        self.assertIn('Nothing was sent', engine.model_input_error(preview,p,'author',data,{},state))
