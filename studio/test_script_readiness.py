"""A proposed destination is a requirement. Static checks never run the program."""
from copy import deepcopy
import tempfile
import unittest
from unittest.mock import patch

import builder_resources
import dynamic_cycle
import engine
import examples
import graph
import inspection
import resource_plan
import run_to
from test_script_consent import flow

CHECK = """from pathlib import Path
place = Path.home() / 'ReviewedOutput'
if place.is_symlink() or not place.is_dir():
    raise ValueError("Create the private directory first")
print("held")
"""


def writer(source=CHECK):
    return examples.cycle('Review a note', [
        examples.node('idea', 'Idea', 'input', 0),
        examples.node('author', 'Author', 'agent', 1, out='object', prompt='Draft the note.', fields=['note']),
        examples.node('note', 'Read the note', 'script', 2, op='field', arg='note'),
        examples.node('proof', 'Require a note', 'check', 3, op='nonempty', arg=''),
        examples.node('allow', 'Approve the write', 'human', 4, prompt='Review this copy.'),
        examples.node('export', 'Write the file', 'program', 5, source=source, language='python',
                      stdin='copy', argv=[], timeout=5, maxBytes=2048),
    ], [('idea','author'), ('author','note'), ('note','proof'), ('proof','allow'), ('allow','export','copy')])


def planned_review(criteria, *, context=False, policy=False, upstream=False, checked=False, from_author=False):
    n, cycle = examples.node, examples.cycle
    steps = [
        n('folder','Output folder','input',0),
        n('idea','Draft brief','input',0),
        n('author','Writer','agent',1,out='object',fields=['body'],prompt='Write the supplied idea.',
          access=dict(tools=[], instructions=[])),
        n('proof','Inspect the source','review',2,out='object',target='author',criteria=criteria),
        n('writer','Create a file','program',4,out='object',language='python',source='print("{}")',
          argv=['directory'],stdin='text',timeout=5,maxBytes=2048)
    ]
    edges = [('folder','writer','directory'),('author','proof','artifact')]
    if upstream:
        edges += [('idea','writer','text'), ('writer','author','earlier')]
    else:
        steps.append(n('source','Source','script',3,op='field',arg='body'))
        edges += [('idea','author','idea'),('proof','source'),('source','writer','text')]
    if context or policy:
        steps.append(n('approved','Reference','input',0,out='object'))
        edges.append(('approved','author','policy') if policy else ('approved','proof','context'))
    if from_author:
        steps.append(n('copy','From the draft','script',2,op='collect',arg='',out='object'))
        edges.extend([('author','copy','agent'),('copy','proof','context')])
    if checked:
        steps.append(n('match','Compare readback','check',5,op='text_receipt',arg='index.html'))
        edges.extend([('source','match','text'),('writer','match','receipt')])
    return cycle('Proof order', steps, edges)


class EvidenceOrder(unittest.TestCase):
    def issues(self, *criteria, **values):
        draft = planned_review(list(criteria), **values)
        original = deepcopy(draft)
        with patch('subprocess.Popen',side_effect=AssertionError('No execution')):
            report = resource_plan.inventory(dict(graph=draft))
            import plan_inspection
            plan_inspection.check_start(draft)
        self.assertEqual(draft, original)
        return report['coverage'].get('reviewOrder', [])

    def test_early_review_cannot_see_the_future(self):
        for requirement in ('Verify the written file before accepting.', 'Open index.html in the browser.',
                            'Require proof of the file on disk.', 'Check the file readback.'):
            for checked in (True, False):
                self.assertEqual([dict(node='proof',kind='file',criterion=1,conditional=False,
                                       later='match' if checked else 'writer')],
                                 self.issues('Read the supplied text.', requirement, checked=checked))
        self.assertFalse(self.issues('Open index.html in the browser.', upstream=True))

    def test_static_planned_supplied_quoted_and_negated_cases(self):
        for requirement in ('Inspect the source. Leave file testing to the writer.',
                            'Check the supplied file readback.', 'Do not test the written file.',
                            'Example “Verify the written file”.', 'If available, check the saved page.',
                            'Plan a test of the written file.', 'Check the file after the writer.',
                            'Inspect the supplied source of index.html.'):
            self.assertFalse(self.issues(requirement), requirement)

    def test_author_cannot_establish_the_expected_policy(self):
        for extras in ({}, {'from_author':True}):
            issues = self.issues('Confirm the exact content policy.', 'Verify the saved file.', **extras)
            self.assertEqual([(i['kind'],i['criterion']) for i in issues],[('policy',0),('file',1)])
        self.assertFalse(self.issues('Verify the expected content security policy.', policy=True))
        with self.assertRaisesRegex(ValueError, 'context must derive only'):
            planned_review(['Confirm the exact content policy.'], context=True)

    def test_unrelated_program_and_flag_do_not_establish_evidence(self):
        draft = planned_review(['Confirm approved policy.', 'Open index.html.'], policy=True, checked=True)
        next(n for n in draft['nodes'] if n['id']=='approved')['out']='boolean'
        next(w for w in draft['edges'] if w['from']=='approved')['type']='boolean'
        draft['nodes'].append(examples.node('prep','Prepare','program',1,language='python',
                             source='print("hello")',argv=['directory'], stdin='@none',timeout=5,maxBytes=200))
        for src, dest, port in [('folder','prep','directory'),('prep','author','title')]:
            draft['edges'].append(dict(type='text',when='always',port=port, **{'from':src,'to':dest}))
        rows = resource_plan.inventory(dict(graph=draft))['coverage'].get('reviewOrder',[])
        self.assertEqual([(r['kind'], r.get('later')) for r in rows],[('policy',None),('file','match')])

    def test_conditional_policy_may_be_missing(self):
        draft = planned_review(['Confirm approved policy.'])
        draft['nodes'].extend([examples.node('guard','Optional','input',0,out='boolean'),
                               examples.node('rules','Reference','input',0),
                               examples.node('carry','Pass on','script',1,out='object',op='collect',arg='')])
        for src,dest,port,kind,when in [('rules','carry','value','text','always'),
                                       ('guard','carry','yes','boolean','only-true'),
                                       ('carry','author','policy','object','always')]:
            draft['edges'].append(dict(type=kind,when=when,port=port, **{'from':src,'to':dest}))
        info = resource_plan.inventory(dict(graph=draft))['coverage']
        self.assertEqual(info.get('reviewOrder'),[dict(kind='policy',node='proof',criterion=0,conditional=True)])

    def test_builder_order_guide_is_scoped_and_versioned(self):
        import builder
        seed = examples.cycle('Seed', [examples.node('text','Text','input',0)], [])
        request = 'Compare the file readback before a playtest.'
        calls, records = [], []

        def fake(prompt, schema):
            calls.append(prompt)
            reply = dict(graph=graph.encode(seed).decode(), summary='Keep the brief', question='')
            return reply, dict(adapter='codex',outputDigest=graph.digest(reply))

        builder.propose(seed,request,fake,records.append,share=True)
        generated, = calls
        saved, = records
        self.assertEqual(saved['format'],builder.ORDER_FORMAT)
        self.assertEqual(builder.reopen(saved)['graph'],seed)
        self.assertTrue(builder.reopen(saved)['sameInstructions'])
        prompt = builder._preview_input
        earlier = prompt(seed,request,True,attachments=builder.PROOF_FORMAT)[0]
        self.assertNotIn('verificationOrder',earlier)
        old = dict(saved,format=builder.PROOF_FORMAT,request=graph.digest([earlier,builder.SCHEMA]))
        self.assertFalse(builder.reopen(old)['sameInstructions'])
        with self.assertRaises(ValueError):
            builder.reopen(dict(saved,format=builder.ORDER_CONNECTION))
        self.assertNotIn('verificationOrder',prompt(seed,'Write a title.')[0])
        self.assertIn('verificationOrder',prompt(planned_review(['Review the source.']),'Adjust.',True)[0])
        self.assertIn('Check the actual file only after creation.',generated)
        full = prompt(seed,request,True,attachments=builder.COVERAGE_FORMAT)[0]
        self.assertEqual(len(generated.encode())-len(full.encode()),
                         len(graph.encode({'verificationOrder':builder.ORDER_GUIDE}))-1)
        with patch.object(builder,'PROMPT_BYTES',len(generated.encode())-1):
            self.assertEqual(prompt(seed,request,True)[0],full)

    def test_retained_child_findings_keep_their_route(self):
        child = planned_review(['Verify the written file.'], checked=True)
        parent = examples.cycle('Wrap', [examples.node('folder','Folder','input',0),
                                examples.node('idea','Idea','input',0),examples.node('part','Part','cycle',1,
                                pin=graph.digest(child))], [('folder','part','folder'),('idea','part','idea')],[child])
        row, = resource_plan.inventory(dict(graph=parent))['coverage']['reviewOrder']
        self.assertEqual((row['node'],row['later']),('part/proof','part/match'))


class Destination(unittest.TestCase):
    def test_assembled_preview_milestone_and_new_start(self):
        g = writer()
        prior = deepcopy(g)
        with patch('subprocess.Popen', side_effect=AssertionError('unexpected process')), \
                patch('local_script.invoke', side_effect=AssertionError('unexpected execution')):
            report = inspection.plan_report(g)
            issue, = report['plan']['destinations']
            self.assertEqual(('export', 'temporary_home', 3, 'proof', 'allow'),
                             tuple(issue[k] for k in ('node','code','line','source','approval')))
            self.assertTrue(issue['blocked'])
            self.assertNotIn('ReviewedOutput', str(issue))
            self.assertEqual(report['plan']['turns'], 1)
            self.assertEqual(resource_plan.inventory(dict(graph=g))['plan'], report['plan'])
            after = dict(graph=g)
            builder_resources.report(after, g, g, None)
            finding, = [r for r in after['resourceFindings'] if r['node']=='export']
            self.assertEqual(finding['code'], issue['code'])
            self.assertEqual(finding['level'], 'blocked')
            partial = run_to.plan(dict(graph=g, target=issue['source']))
            self.assertEqual((partial['plan']['expanded'],partial['plan']['turns']), (4,1))
            self.assertNotIn('destinations',partial['plan'])
            self.assertEqual(run_to.plan(dict(graph=g, target='export'))['plan']['destinations'], [issue])
            self.assertEqual(g, prior)

    def test_incidental_and_scratch_operations_are_not_blockers(self):
        for source in ['print("HOME")', 'print("Path.home()")', '# '+CHECK.replace('\n','\n# ')+'\nprint(1)',
                       'print('+repr(CHECK)+')', CHECK.replace('if place.', 'place.mkdir()\nif place.'),
                       CHECK.replace('    raise', '    place.mkdir()\n    raise'),
                       CHECK.replace('or not', 'and not'), CHECK.replace('    raise', '    print'),
                       CHECK.replace('Path.home()', 'Path.cwd()'), CHECK.replace('place.is_dir','other.is_dir'),
                       CHECK.replace("'ReviewedOutput'", "'step.py'").replace('.is_dir()', '.exists()'),
                       CHECK.replace('place = ', 'with open("ReviewedOutput","w") as f: pass\nplace = '),
                       CHECK.replace("'ReviewedOutput'", "'.'"), CHECK.replace("'ReviewedOutput'", "'/tmp'"),
                       CHECK.replace('Path.home()', 'Path("/tmp")'),
                       "def optional():\n    "+CHECK.replace('\n','\n    ')+'\nprint("HOME")',
                       'from pathlib import Path\nprint(Path.home())']:
            with self.subTest(source=source):
                g=flow('python',source)
                self.assertNotIn('destinations', inspection.summary(g))
        self.assertNotIn('destinations', inspection.summary(flow('bash','echo "$HOME"')))

    def test_line_numbers_and_minor_guard_variants(self):
        for code in [CHECK.replace('place.is_symlink() or ', ''),
                     CHECK.replace('is_dir()', 'exists()'),
                     CHECK.replace('from pathlib import Path','import pathlib as pl').replace('Path.home()', 'pl.Path.home()'),
                     CHECK.replace('import Path','import Path as P').replace('Path.home()', 'P.home()'),
                     CHECK.replace("place = ", "place = (").replace("'ReviewedOutput'", "'ReviewedOutput')"),
                     CHECK.replace('place.is_symlink() or not place.is_dir()', 'not place.is_dir() or place.is_symlink()'),
                     CHECK.replace(':\n    raise', ': raise')]:
            with self.subTest(code=code):
                item, = inspection.summary(flow('python',code))['destinations']
                self.assertTrue(item['blocked'])
                self.assertEqual(item['line'], 3)
                self.assertNotIn('source',item)

    def test_ambiguous_names_and_rebound_aliases_do_not_block(self):
        for prefix in ['class Path:\n    pass\n','from other import Path\n',
                       'import something as Path\n', 'Path = Factory\n', 'from other import *\n',
                       'Path.home = other\n', 'os.environ["HOME"] = path\n']:
            with self.subTest(prefix=prefix):
                self.assertNotIn('destinations', inspection.summary(writer(
                    CHECK.replace('place = ', prefix+'place = '))))

    def test_recorded_child_can_be_read_and_unreachable_repeat_can_be_skipped(self):
        from test_dynamic_cycle import request, repeat
        child = flow('python', CHECK)
        host = request(allowScripts=True)
        with self.assertRaisesRegex(ValueError, 'temporary HOME'):
            dynamic_cycle.admit(host, 'text', child)
        self.assertEqual(dynamic_cycle.admit(host,'text',child,recorded=True)['pin'],graph.digest(child))
        zero = repeat(child,0)
        self.assertNotIn('destinations', inspection.summary(zero))
        self.assertFalse(any(r['code']=='temporary_home' for r in resource_plan.inventory(dict(graph=zero))['findings']))
        twice = repeat(child,2)
        first, second = inspection.summary(twice)['destinations']
        self.assertEqual([first['node'],second['node']],['result:1/work','result:2/work'])
        self.assertTrue(first['blocked'] and second['blocked'])
        findings = resource_plan.inventory(dict(graph=twice))['findings']
        self.assertEqual([(x['node'],x['level']) for x in findings if x['code']=='temporary_home'],
                         [('result/work','blocked')])

    def test_replay_uses_the_original_grammar_and_is_honest_about_changed_guidance(self):
        import builder
        import cli_human
        source = writer()
        request = 'Review the Script.'
        delivered = []
        def invoke(prompt, schema):
            reply = dict(graph=graph.encode(source).decode(), question='', summary='Review only')
            return reply, dict(adapter='codex',outputDigest=graph.digest(reply))
        result = builder.propose(source,request,invoke,delivered.append,share=True)
        receipt, = delivered
        self.assertEqual(receipt['format'],17)
        reopened = builder.reopen(receipt)
        self.assertTrue(reopened['sameInstructions'])
        self.assertEqual(result['graph'],reopened['graph'])
        for version in (12,14):
            old = builder._preview_input(source,request,True,attachments=version)[0]
            self.assertNotIn(builder.SCRIPT_GUIDE, old)
            previous = dict(receipt,format=version, request=graph.digest([old,builder.SCHEMA]))
            opened = builder.reopen(previous)
            self.assertFalse(opened['sameInstructions'])
            self.assertEqual(opened['graph'],result['graph'])
        for version in (18,19,True):
            with self.assertRaises(ValueError):
                builder.reopen(dict(receipt,format=version))
        memo=run_to.plan(dict(graph=source,target='proof'))['graph']
        self.assertEqual(builder._preview_input(memo,'Write a memo.')[0],
                         builder._preview_input(memo,'Write a memo.',attachments=14)[0])
        display='\n'.join(cli_human._validate(inspection.plan_report(source),source))
        self.assertIn('Cannot start  export  line 3',display)
        self.assertIn('Run to here at proof',display)
        self.assertNotIn('ReviewedOutput',display)


class Protection(unittest.TestCase):
    def setUp(self):
        import app
        from pathlib import Path
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home=Path(d.name).resolve()
        self.studio=app.Studio(self.home,self.fail)
        self.addCleanup(self.studio.stop)
        for item in ('local_script.invoke','subprocess.Popen','run_outputs._reveal'):
            guard = patch(item,side_effect=AssertionError('unexpected '+item))
            trap=guard.start()
            self.addCleanup(guard.stop)
            self.addCleanup(trap.assert_not_called)

    def window(self, op, **kwargs):
        return self.studio.request(op, kwargs, local_log=True)

    def test_no_new_run_and_no_duplicate_start_or_lost_old_review(self):
        from test_script_consent import Consent
        g=flow('python',CHECK)
        values=dict(seed='Original text\n☀')
        engine=self.studio.engine
        with self.assertRaisesRegex(ValueError, 'temporary HOME'):
            self.window('start',graph=g,grants=[],inputs=values,step=False)
        with self.assertRaisesRegex(ValueError, 'temporary HOME'):
            engine.create(g,values,[],call_limit=0)
        occurrence='3'*32
        with patch('script_readiness.check_start'):
            key,new=engine.create_once(g,values,[],occurrence,call_limit=0)
        self.assertTrue(new)
        before=engine.advance(key)
        self.assertEqual(before['states']['work']['status'],'waiting')
        self.assertEqual(engine.create_once(g,values,[],occurrence,call_limit=0), (key,False))
        view=self.window('program-preview',id=key,node='work',expected=len(before['events']),
                         token=before['states']['work']['token'])
        self.assertEqual(view['source'],CHECK)
        self.assertEqual(view['stdin'],values['seed'])
        self.assertEqual(view['destination']['line'],3)
        with self.assertRaisesRegex(ValueError,'temporary HOME'):
            self.window('program-run',**Consent.consent(view))
        with self.assertRaisesRegex(ValueError,'Review the current'):
            self.window('program-run',**Consent.consent(view))
        self.assertEqual(engine.peek(key),before)

    def test_optional_route_and_unrelated_condition(self):
        g=flow('python',CHECK)
        g['nodes'].append(examples.node('use','Use this route','input',0,out='boolean'))
        gate=dict(type='boolean',port='use',to='work',when='only-true')
        gate['from']='use'
        g['edges'].append(gate)
        self.assertFalse(inspection.summary(graph.validate(g))['destinations'][0]['blocked'])
        k=self.studio.engine.create(g,dict(seed='test',use=False),[],call_limit=0)
        self.assertEqual(self.studio.engine.advance(k)['states']['work']['status'],'skipped')
        g['nodes'].append(examples.node('optional','Optional reader','agent',2,out='object',
                                         prompt='Read the copy',fields=['note']))
        gate['to']='optional'
        result=resource_plan.inventory(dict(graph=graph.validate(g)))
        self.assertTrue(result['plan']['destinations'][0]['blocked'])
        self.assertIn('blocked',[r['level'] for r in result['findings'] if r['code']=='temporary_home'])

    def test_save_text_separately_after_restart_and_retain_after_failed_export(self):
        import app
        from pathlib import Path
        source=examples.cycle('Local copy',[examples.node('start','Source','input',0),
            examples.node('proof','Check content','check',1,op='nonempty',arg=''),
            examples.node('allow','Confirm destination','human',2,prompt='Check the writer.'),
            deepcopy(writer()['nodes'][-1])],
            [('start','proof'),('proof','allow'),('allow','export','copy')])
        segment=run_to.plan(dict(graph=source,target='proof'))['graph']
        text='  <h1>Test ☀</h1>\r\n<!-- source only -->\n'
        key=self.studio.engine.create(segment, dict(start=text),[],call_limit=0)
        before=self.studio.engine.advance(key)
        self.assertEqual(before['status'],'completed')
        self.assertEqual(set(before['states']), {'start','proof'})
        self.studio.stop()
        self.studio=app.Studio(self.home,self.fail)
        self.addCleanup(self.studio.stop)
        self.assertEqual(self.studio.engine.peek(key),before)
        params=dict(id=key,expected=before['events'][-1]['seq'],digest=before['digest'],confirmPrivate=True,fresh=False)
        folder=self.home/'outputs'
        other=self.home/'elsewhere'
        other.mkdir()
        folder.symlink_to(other,target_is_directory=True)
        with self.assertRaises((ValueError,OSError)):
            self.window('show-outputs',**params)
        self.assertFalse(list(other.iterdir()))
        folder.unlink()
        with patch('run_outputs._checked_file',side_effect=PermissionError('synthetic denial')):
            with self.assertRaises((ValueError,OSError)):
                self.window('show-outputs',**params)
        self.assertEqual(self.studio.engine.peek(key),before)
        with patch('run_outputs._reveal',return_value=True):
            first=Path(self.window('show-outputs',**dict(params,fresh=True))['path'])/'proof.txt'
            self.assertEqual(first.read_bytes(),text.encode())
            first.write_bytes(b'Owner edit')
            next_copy=Path(self.window('show-outputs',**dict(params,fresh=True))['path'])/'proof.txt'
            self.assertNotEqual(next_copy.parent, first.parent)
            self.assertEqual(next_copy.read_bytes(), text.encode())
            self.assertEqual(first.read_bytes(),b'Owner edit')
        self.assertEqual(self.studio.engine.peek(key),before)
