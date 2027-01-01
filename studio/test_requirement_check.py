"""Synthetic plans and reports. Compare the actual approved input and a separate submission."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import engine
from examples import cycle, node
import graph
import inspection
import run_repair
import requirement_check as check


def plan(revision='plan-1'):
    return dict(revision=revision, policy='Keep the original files.',
                requirements=[dict(id='R'+str(n), text='Keep section '+str(n)) for n in range(1, 21)],
                tests=[dict(id='T'+str(n), requirements=['R'+str(1 + (n-1) % 20)],
                            method='manual' if n % 5 == 0 else 'automated',
                            expected='Section '+str(n)+' stays open') for n in range(1, 27)],
                evidence=[dict(id='O1', revision=revision, test='T5', observation='Open after relaunch.')])


def report():
    return dict(revision='report-1', terms=[dict(id='source',text='Examined two samples.'),
                                           dict(id='status',text='Undecided.')])


def sample(document=False, reverse=False, extra=False):
    schema = check.schema(document, policy=not document, evidence=not document)
    nodes = [node('original','Reference','input',0,out='object'),
             node('owner','Approve this revision','human',1,out='object',prompt='Approve this exact reference?'),
             node('author','Prepare the handoff','agent',2,out='object',prompt='Keep the reference.',
                  fields=list(schema['required']), contract=dict(version=1, schema=schema)),
             node('compare','Compare the approved reference','check',3,out='object',
                  op='coverage_v1',arg='',target='author'),
             node('accept','Accept this draft','human',4,out='object',prompt='Accept this revision?',target='author')]
    links = [('original','owner'),('owner','author','reference'),('owner','compare','approved'),
             ('author','compare','draft'),('compare','accept')]
    if extra:
        nodes.extend([node('a','Side input','input',0), node('keep','Independent work','script',1,500,op='upper',arg='')])
        links.extend([('a','keep'),('keep','author','context')])
    return cycle('Compare revisions',nodes,links[::-1] if reverse else links)


class Checks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'runs'
        self.answers = []
        self.requests = []
        self.host = self.reopen()

    def reopen(self):
        def invoke(prompt,schema,cancel,**kwargs):
            self.requests.append(prompt)
            return deepcopy(self.answers.pop(0)), dict(synthetic=True, callDigest=graph.digest(len(self.requests)))
        return engine.Engine(self.path, invoke)

    def start(self, g, approved, extra=False):
        inputs = dict(original=approved)
        if extra:
            inputs['a'] = 'independent'
        self.key = self.host.create(g, inputs, ['inference'], call_limit=10)
        run = self.host.advance(self.key)
        self.assertEqual(run['status'], 'waiting')
        return run

    def act(self, run, key, action='approve', **kwargs):
        self.host.action(self.key,action,key,run['states'][key]['token'],**kwargs)
        result = self.host.advance(self.key)
        self.assertEqual(self.reopen().read(self.key),result)
        return result

    def test_library_examples_require_both_decisions_and_preserve_input(self):
        root = Path(__file__).resolve().parents[1] / 'examples' / 'studio'
        for name in ('library-plan.json', 'library-report.json'):
            g = graph.validate(graph.loads((root / name).read_bytes()), check_fields=True)
            approved = graph.loads((root / 'inputs' / name).read_bytes())['original']
            original = deepcopy(approved)
            handoff = dict(deepcopy(approved), conflicts=[])
            if 'terms' in handoff:
                handoff['document'] = 'Library review\n' + '\n'.join(
                    f"[{row['id']}] {row['text']}" for row in handoff.pop('terms'))
            else:
                handoff['tests'].reverse()
            before = len(self.requests)
            run = self.start(g, approved)
            self.assertEqual(len(self.requests), before)
            self.assertEqual(run['states']['owner']['status'], 'waiting')
            self.answers.append(handoff)
            run = self.act(run, 'owner')
            self.assertEqual(len(self.requests), before + 1)
            self.assertEqual(run['states']['compare']['output'], handoff)
            self.assertEqual(run['states']['accept']['status'], 'waiting')
            saved = self.act(run, 'accept')
            self.assertEqual(saved['states']['accept']['output'], handoff)
            self.assertEqual(saved['states']['owner']['output'], original)
            self.assertEqual(saved['status'], 'completed')

    def test_twenty_requirements_twenty_six_tests_any_wire_order(self):
        for reverse in [True,False]:
            source = plan()
            source['tests'][0]['requirements'].append('R3')
            draft = dict(deepcopy(source),conflicts=[])
            draft['tests'][0]['requirements'].reverse()
            draft['tests'].reverse()
            before = self.start(sample(reverse=reverse),source)
            self.answers.append(draft)
            run = self.act(before,'owner')
            self.assertEqual(run['status'],'waiting')
            state = run['states']['compare']
            self.assertEqual(state['output'],draft)
            self.assertEqual(state['versions'],{p:run['states'][k]['version']
                                                for p,k in [('draft','author'),('approved','owner')]})
            info = inspection.trace(run,engine._Plan(run['graph']))['compare']
            self.assertTrue(info['verified'])
            self.assertEqual(info['coverage'],dict(requirements=20,tests=26,manual=5,evidence=1))
            self.assertEqual(self.act(run,'accept')['status'],'completed')

    def test_reject_unbound_authority_form_copy_and_wrong_target_before_running(self):
        for kind in ('copy','form','noTarget','wrongTarget','unlinked','untyped','badArg','otherPort'):
            g = sample(extra=True)
            n = {i['id']:i for i in g['nodes']}
            if kind=='copy':
                next(e for e in g['edges'] if e['port']=='approved')['from']='author'
            elif kind=='form':
                n['owner']['config']['form'] = dict(fields=[{'id':'ok','kind':'text','required':True,'label':'Why'}])
            elif kind=='noTarget':
                del n['compare']['config']['target']
            elif kind=='wrongTarget':
                n['compare']['config']['target']='owner'
            elif kind=='unlinked':
                g['edges']=[e for e in g['edges'] if e['port']!='reference']
            elif kind=='untyped':
                del n['author']['config']['contract']
            elif kind=='badArg':
                n['compare']['config']['arg']='copy'
            elif kind=='otherPort':
                next(e for e in g['edges'] if e['port']=='draft')['port']='status'
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                graph.validate(g)

    def test_missing_authority_and_impossible_baselines_never_spend(self):
        for error,mutate in [('repeats',lambda r:r['tests'].append(r['tests'][0])),
                             ('No approved test covers R20',lambda r:r['tests'].pop(19)),
                             ('unknown requirement',lambda r:r['tests'][0]['requirements'].append('R50')),
                             ('O1',lambda r:r['evidence'][0].update(revision='stale')),
                             ('output format',lambda r:r.pop('evidence'))]:
            record = plan()
            mutate(record)
            run = self.act(self.start(sample(),record),'owner')
            self.assertEqual(run['status'],'failed')
            self.assertIn(error,run['states']['author']['error'])
            self.assertEqual(run['callBudget']['used'],0)
        self.assertFalse(self.requests)

    def test_impossible_contract_constraints_fail_before_dispatch(self):
        for field, rule in [('revision',dict(const='prior')),('conflicts',dict(minItems=1)),
                            ('tests',dict(maxItems=25)),('document',dict(maxLength=10)),
                            ('document',dict(minLength=10**12)),('document',dict(enum=['wrong']))]:
            with self.subTest(field=field,rule=rule):
                document = field == 'document'
                g = sample(document=document)
                author = next(n for n in g['nodes'] if n['id']=='author')
                author['config']['contract']['schema']['properties'][field].update(rule)
                run = self.act(self.start(g,report() if document else plan()),'owner')
                self.assertEqual(run['status'],'failed')
                self.assertIn('Nothing was sent',run['states']['author']['error'])
                self.assertEqual(run['callBudget']['used'],0)
        self.assertFalse(self.requests)
        body = '[source] Examined two samples.\n[status] Undecided.'
        for rule in (dict(enum=['wrong',body]),dict(minLength=800,maxLength=800)):
            check.preflight(report(),dict(schema=check.schema(True)))
            spec = check.schema(True)
            spec['properties']['document'].update(rule)
            check.preflight(report(),dict(schema=spec))

    def test_approved_and_minimum_draft_must_fit_together(self):
        approved = plan()
        approved['requirements'][1]['text'] = 'x' * 1_100_000
        run = self.act(self.start(sample(),approved),'owner')
        self.assertIn('shortest matching draft',run['states']['author']['error'])
        self.assertEqual(run['callBudget']['used'],0)
        self.assertFalse(self.requests)

    def test_missing_duplicate_drift_conflict_and_stale_evidence(self):
        approved = plan()
        for error,mutate in [('revision',lambda d:d.update(revision='former')),
                             ('T11',lambda d:d.update(tests=d['tests'][:10])),
                             ('T18',lambda d:d['tests'][17].update(expected='Section 18 stays closed')),
                             ('T5',lambda d:d['tests'][4].update(method='automated')),
                             ('R19',lambda d:d['requirements'].pop(18)),
                             ('R8',lambda d:d['requirements'].append(d['requirements'][7])),
                             ('T2',lambda d:d['tests'].append(d['tests'][1])),
                             ('T3',lambda d:d['tests'][2]['requirements'].append('R3')),
                             ('T1',lambda d:d['tests'][0].update(requirements=['R2'])),
                             ('T27',lambda d:d['tests'].append(dict(d['tests'][0],id='T27'))),
                             ('policy',lambda d:d.update(policy='Keep the final files.')),
                             ('O1',lambda d:d['evidence'][0].update(test='T6')),
                             ('O1',lambda d:d['evidence'][0].update(revision='former')),
                             ('O1',lambda d:d['evidence'][0].update(observation='Closed after relaunch.')),
                             ('conflicts',lambda d:d.update(conflicts=['two different outcomes']))]:
            draft = dict(deepcopy(approved),conflicts=[])
            mutate(draft)
            self.answers.append(draft)
            run = self.act(self.start(sample(),approved),'owner')
            with self.subTest(reason=error):
                self.assertEqual(run['status'],'failed')
                self.assertIn(error,run['states']['compare']['error'])
                self.assertIn('author',run['states']['compare']['error'])
                self.assertTrue(run['states']['compare']['denied'])
                fix = run_repair._reference_fix(run,'compare',engine._Plan(run['graph']),'author')
                if error=='T18':
                    self.assertEqual(fix['entry'], 'T18')
                    self.assertEqual(graph.loads(fix['raw']),dict(approved, conflicts=[]))
                else:
                    self.assertIsNone(fix)
                self.assertEqual(run['states']['accept'],engine._ready())
                self.assertEqual(run['callBudget']['used'],1)

    def test_document_compares_actual_line_not_the_authors_copy(self):
        ref = report()
        valid = '[source] Examined two samples.\n[status] Undecided.'
        for body,bad in [(valid,None),
                         (valid+'\nSee [source] for context.',None),
                         (valid+'\n\u200b[status] Approved.','invisible'),
                         (valid+'\n \ufeff \u200d[status] Approved.','invisible'),
                         (valid+'\n\u2066\t[status] Approved.','invisible'),
                         ('[source] Examined ten samples.\n[status] Undecided.','source'),
                         ('[source] Examined two samples.','status'),
                         ('[source] Examined two samples.\n[status] Undecided.\n  [status] Approved.','indentation'),
                         ('[source] Examined two samples.\n[source] Second.\n[status] Undecided.','repeats')]:
            self.answers.append(dict(revision=ref['revision'],document=body,conflicts=[]))
            run = self.act(self.start(sample(document=True),ref),'owner')
            if bad:
                self.assertIn(bad,run['states']['compare']['error'])
            else:
                self.assertEqual(run['states']['compare']['output']['document'],body)
                self.assertEqual(run['states']['accept']['status'],'waiting')

    def test_reopen_changes_only_dependents_and_author_can_fix_without_new_authority(self):
        g = sample(extra=True)
        contract = check.schema(policy=True, evidence=True)
        contract['required'].remove('conflicts')
        del contract['properties']['conflicts']
        designer = node('design', 'Design', 'agent', 1, 500, out='object',
                        fields=contract['required'], contract=dict(version=1, schema=contract),
                        prompt='Return the proposal.')
        g['nodes'].append(designer)
        for n in g['nodes']:
            if n['id'] in ('owner','accept'):
                n['config']['target']='design'
        next(w for w in g['edges'] if w['to']=='owner')['from']='design'
        g['edges'].append({'from':'original','to':'design','port':'request','type':'object','when':'always'})
        old = plan()
        new = plan('plan-2')
        new['requirements'][3]['text']='Close section 4'
        new['tests'][3]['expected']='Section 4 closes'
        self.answers.extend([old, dict(old,conflicts=[]), new, dict(old,conflicts=[]), dict(new,conflicts=[])])
        before = self.start(g, old, extra=True)
        first = self.act(before, 'owner')
        accepted = first['states']['owner']['version']
        self.assertEqual(first['states']['accept']['status'],'waiting')
        revised = self.act(first,'accept','revise',note='Change section four.')
        self.assertEqual(revised['states']['owner']['status'],'waiting')
        for key in ('author','compare','accept'):
            self.assertNotIn('version',revised['states'][key])
            self.assertNotIn('token',revised['states'][key])
        for old_run, key in ((before,'owner'),(first,'accept')):
            with self.assertRaisesRegex(ValueError,'stale'):
                self.host.action(self.key,'approve',key,old_run['states'][key]['token'])
        failure = self.act(revised,'owner')
        self.assertIn('revision',failure['states']['compare']['error'])
        self.assertNotEqual(accepted,failure['states']['owner']['version'])
        self.host=self.reopen()
        corrected = self.act(failure,'compare','revise',note='Use the current approved test plan.')
        self.assertEqual(corrected['states']['owner'],failure['states']['owner'])
        self.assertEqual(corrected['states']['keep'],first['states']['keep'])
        self.assertEqual(corrected['states']['compare']['output'],dict(new,conflicts=[]))
        self.assertEqual(corrected['states']['accept']['status'],'waiting')
        self.assertEqual(len(self.requests),5)
        finished = self.act(corrected,'accept')
        self.assertEqual(finished['status'],'completed')
        self.assertEqual(finished['events'][:len(first['events'])],first['events'])
        self.assertEqual(finished['events'][:len(failure['events'])],failure['events'])

    def test_literal_800_characters_survives_and_changed_bytes_do_not(self):
        g = sample(document=True)
        ref=report()
        original='[source] Examined two samples.\n[status] Undecided.'
        doc='A'*(800-len(original)-1)+'\n'+original
        self.assertEqual(len(doc),800)
        author=next(n for n in g['nodes'] if n['id']=='author')
        author['config']['contract']['schema']['properties']['document']['maxLength']=800
        self.answers.append(dict(revision=ref['revision'],document=doc,conflicts=[]))
        run=self.act(self.start(g,ref),'owner')
        self.assertEqual(run['states']['accept']['candidate']['document'],doc)
        self.assertEqual(run['states']['original']['output'],ref)
        changed = deepcopy(run)
        changed['states']['author']['output']['document']=doc.replace('two','six')
        info=inspection.trace(changed,engine._Plan(g))['compare']
        self.assertFalse(info['verified'])
        self.assertNotIn('coverage',info)
        for key in ('owner','compare'):
            other = deepcopy(run)
            other['states'][key]['output']['revision'] = 'changed'
            info = inspection.trace(other, engine._Plan(g))['compare']
            self.assertFalse(info['verified'])
            self.assertNotIn('coverage',info)
        path = self.path / (self.key + '.json')
        original_bytes = path.read_bytes()
        try:
            engine._save(path,changed)
            with self.assertRaises(ValueError):
                self.reopen().read(self.key)
        finally:
            path.write_bytes(original_bytes)
        self.assertEqual(self.reopen().read(self.key),run)

    def test_preview_preserves_the_surrounding_document_and_approval(self):
        ref=report()
        body='Headline\r\n[source] Examined ten samples.\r\n[status] Undecided.\nEnd'
        self.answers.append(dict(revision=ref['revision'],document=body,conflicts=[]))
        run=self.act(self.start(sample(document=True),ref),'owner')
        frozen = deepcopy(run)
        key='compare'
        scope=run_repair._scope(run,key,run['events'][-1]['seq'])
        view=run_repair._view(run,key,*scope)
        fix=view['approvedEdit']
        self.assertEqual(fix['entry'],'source')
        self.assertEqual(fix['version'],run['states']['owner']['version'])
        self.assertEqual(graph.loads(fix['raw'])['document'],body.replace('ten','two'))
        self.assertEqual(run,frozen)
        stale=deepcopy(run)
        stale['states']['owner']['output']['revision']='switched'
        self.assertIsNone(run_repair._reference_fix(stale,key,scope[0],'author'))
        data=dict(node=key, expected=view['expected'], raw=fix['raw'], confirmed=True, mode='edit',
                  note='', extra=False, version=view['version'], pauseBeforeReview=True)
        with self.assertRaisesRegex(ValueError,'draft changed'):
            run_repair._change(deepcopy(run),dict(data,version='older'),'')
        adjusted=run_repair._change(deepcopy(run),data,'')
        self.assertEqual(adjusted['states']['owner'],run['states']['owner'])
        self.assertEqual(adjusted['states']['accept']['status'],'ready')
        self.assertEqual(adjusted['states']['compare']['status'],'ready')
        self.assertEqual(adjusted['status'],'paused')
        self.assertEqual(adjusted['callBudget'],run['callBudget'])
        self.assertEqual(len(self.requests),1)

    def test_builder_guidance_is_optional_versioned_and_replayable(self):
        import builder
        start = cycle('Begin', [node('original','Reference','input',0,out='object')], [])
        prompt = 'Compare each requirement with its approved test plan.'
        requests, receipts = [], []
        def propose(text,schema):
            requests.append(graph.loads(text[len(builder.RULES):]))
            reply = dict(graph=graph.encode(sample()).decode(),question='',summary='Compare the draft with the approved revision.')
            return reply,dict(adapter='codex',outputDigest=graph.digest(reply))

        draft = builder.propose(start,prompt,propose,receipts.append,share=True)
        self.assertEqual(len(requests),1)
        self.assertEqual(requests[0]['coverageGuide'],builder.COVERAGE_GUIDE)
        record=receipts[0]
        self.assertEqual(record['format'],builder.COVERAGE_FORMAT)
        reopened=builder.reopen(record)
        self.assertTrue(reopened['sameInstructions'])
        self.assertEqual(reopened['graph'],draft['graph'])
        graph.validate(reopened['graph'])
        for invalid in [dict(record,format=builder.COVERAGE_CONNECTION),
                        dict(record,format=builder.COVERAGE_CONNECTION+1)]:
            with self.assertRaises(ValueError):
                builder.reopen(invalid)
        basic=builder._preview_input(start,'Write a title.')[0]
        self.assertEqual(basic,builder._preview_input(start,'Write a title.',attachments=21)[0])
        self.assertNotIn('coverageGuide',graph.loads(basic[len(builder.RULES):]))
        hidden=builder._preview_input(sample(),'Adjust the title.')[0]
        self.assertNotIn('coverageGuide',graph.loads(hidden[len(builder.RULES):]))
        current=builder._preview_input(sample(),'Adjust the title.',share=True)[0]
        self.assertIn('coverageGuide',graph.loads(current[len(builder.RULES):]))

        # Reopen a proposal created with the earlier needs guidance and the same outcome.
        legacy_prompt='Search public sources to compare each requirement.'
        old,retained,catalog,fixed=builder._preview_input(start,legacy_prompt,True,attachments=21)
        self.assertNotIn('coverageGuide',graph.loads(old[len(builder.RULES):]))
        reply,meta=propose(old,builder.SCHEMA)
        reply['graph']=graph.encode(start).decode()
        meta['outputDigest']=graph.digest(reply)
        builder._finish(start,legacy_prompt,old,retained,catalog,fixed,reply,meta,
                        receipts.append,True,None,None,None,None,False,None)
        self.assertEqual(receipts[1]['format'],builder.NEEDS_FORMAT)
        self.assertFalse(builder.reopen(receipts[1])['sameInstructions'])
        with self.assertRaisesRegex(ValueError,'Missing approved reference'):
            builder.reopen(dict(receipts[0],intent='Write a title.',
                requestBinding=graph.digest(['Write a title.',True,None,None,None,None,False])))

    def test_no_approved_reference_on_a_live_branch(self):
        g=sample(extra=True)
        g['nodes'].extend([node('select','Include reference','input',0,800,'boolean'),
                           node('choose','Keep reference','script',1,800,'object',op='collect',arg='')])
        next(e for e in g['edges'] if e['to']=='owner')['from']='choose'
        g['edges'].extend([{'from':'original','to':'choose','port':'source','when':'always','type':'object'},
                           {'from':'select','to':'choose','port':'flag','when':'only-true','type':'boolean'}])
        key=self.host.create(g,dict(original=plan(),select=False,a='unrelated'),['inference'],call_limit=6)
        run=self.host.advance(key)
        self.assertEqual(run['states']['owner']['status'],'skipped')
        self.assertIn('approved revision',run['states']['author']['error'])
        self.assertFalse(self.requests)
        self.assertEqual(self.reopen().read(key),run)
