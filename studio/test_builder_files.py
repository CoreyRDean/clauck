"""Model drift must neither rewrite an explicit file list nor widen its scope."""
from copy import deepcopy
import unittest

import builder
import graph
from examples import node, cycle


class LiteralFiles(unittest.TestCase):
    def setUp(self):
        self.g = cycle('Notes', [node('note','Note','input',0)], [])
        self.raw = '{ "documents": {"Daily.md": "/note"}, "version": 1 }'
        self.prefix = ('Upgrade into “Notebook” version 2.1.3. New script packet receives note. '
                       'Use op documents. Set the exact JSON below.\n')
        self.request = self.prefix + self.raw

    def draft(self):
        return cycle('Notebook', [*self.g['nodes'],
            node('packet','Pack','script',1,out='object',op='documents',arg=self.raw)],
            [('note','packet')])

    def respond(self, draft, text=None, question=''):
        reply = dict(graph=graph.encode(draft).decode(),summary='Ready',question=question)
        def invoke(prompt, schema):
            self.calls.append(prompt)
            return reply, dict(adapter='codex', outputDigest=graph.digest(reply))
        self.calls, self.records = [], []
        return builder.propose(self.g,text or self.request,invoke,self.records.append)

    def test_local_binding_has_no_extra_turn_and_preserves_the_raw_receipt(self):
        before = deepcopy(self.g)
        for wrong in ('', self.raw.replace('Daily.md','START-HERE.md'),
                      self.raw.replace('Daily.md','../other.txt'),
                      self.raw.replace('Daily.md','Two Words.md'),
                      self.raw.replace('Daily.md','Valid.json'),
                      self.raw.replace('/note','/other')):
            draft = self.draft()
            draft['nodes'][1]['config']['arg'] = wrong
            result = self.respond(draft)
            self.assertEqual(len(self.calls),1)
            self.assertNotIn('Daily.md',self.calls[0])
            self.assertEqual(graph.loads(self.calls[0][len(builder.RULES):])['attachedFiles']['ports'],['note'])
            self.assertEqual(result['graph'], dict(self.draft(),version='2.1.3'))
            record, = self.records
            self.assertEqual(graph.loads(record['reply']['graph']),draft)
            self.assertEqual(result['graph'], builder.reopen(record)['graph'])
            record['intent'] = self.request.replace('Daily.md','Other.md')
            with self.assertRaises(ValueError):
                builder.reopen(record)
        self.assertEqual(self.g,before)

    def test_reject_unsafe_or_duplicate_user_names_before_inference(self):
        for raw in (self.raw.replace('Daily.md','start-here.md'), self.raw.replace('Daily.md','a/b.txt'),
                    self.raw.replace('Daily.md','manifest.json'),
                    self.raw.replace('"/note"', '"/note","DAILY.md":"/note"'),
                    self.raw.replace('"/note"', '"/note","Daily.md":"/note"')):
            with self.assertRaises(ValueError):
                self.respond(self.draft(),self.prefix + raw)
            self.assertFalse(self.calls)
        a,b = (builder.preview(self.g,self.request.replace('Daily',name),False,False)
               for name in ('Daily','Other'))
        self.assertEqual(a['prompt'], b['prompt'])
        self.assertNotEqual(a['material'], b['material'])

    def test_wrong_target_duplicate_missing_port_or_question_cannot_claim_success(self):
        for case in ['renamed','double','missing','wrong','question']:
            draft = self.draft()
            if case == 'renamed':
                draft['nodes'][1]['id']=draft['edges'][0]['to']='other'
            elif case == 'double':
                draft['nodes'].append(dict(draft['nodes'][1],id='other'))
                draft['edges'].append(dict(draft['edges'][0],to='other'))
            elif case == 'missing':
                draft['edges'][0]['port']='notes'
            elif case == 'wrong':
                draft['nodes'][1]['config']=dict(op='collect',arg='')
            with self.assertRaises(ValueError):
                self.respond(draft,question='Ready?' if case=='question' else '')
            self.assertFalse(self.records)
            self.assertEqual(len(self.calls),1)

    def test_plain_request_never_rewrites_and_invalid_names_are_actionable(self):
        draft = self.draft()
        draft['nodes'][1]['config']['arg'] = self.raw.replace('Daily.md','START-HERE.md')
        with self.assertRaisesRegex(ValueError,'packet.*START-HERE.md.*automatically'):
            self.respond(draft,'Add a ZIP.')
        self.assertFalse(self.records)
        self.assertEqual(self.respond(self.draft(),'Consider this example\n'+self.raw)['graph'], self.draft())

    def test_source_alias_and_intent_binding(self):
        self.g['nodes'].append(node('other','Another note','input',1))
        draft=self.draft()
        draft['edges'][0]['from']='other'
        with self.assertRaisesRegex(ValueError, 'inputs differ'):
            self.respond(draft)
        request=self.request.replace('receives note', 'receives other as note')
        self.assertEqual(self.respond(draft,request)['graph']['edges'][0]['from'],'other')
        changed=dict(self.records[0],intent=request+' ')
        with self.assertRaises(ValueError):
            builder.reopen(changed)
        with self.assertRaises(ValueError):
            builder.reopen(dict(self.records[0],repair='files'))
        self.respond(dict(self.g,packages={}),question='Which style?')
        with self.assertRaises(ValueError):
            builder.reopen(dict(self.records[0],intent=self.request.replace('Daily','Weekly')))

    def test_example_negation_and_existing_step_do_not_force_attachment(self):
        for prefix in ('Do not use this exact document map. It is an example.',
                       'Change an existing script to use this exact document map.',
                       'Do not add a new script packet receives note. Use op documents. Set the exact JSON.',
                       'Example. New script packet receives note. Use op documents. Set the exact JSON.'):
            request=prefix+'\n'+self.raw
            self.assertFalse(builder._literals(request))
            self.assertEqual(self.respond(self.draft(),request)['graph'],self.draft())

    def test_repair_uses_a_fixed_reminder_and_needs_a_separate_ticket(self):
        with self.assertRaises(builder.InvalidProposal) as problem:
            self.respond(dict(self.g,name='Notebook'))
        self.assertEqual(problem.exception.repair,'files')
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.records,[])
        original = builder.preview(self.g,self.request,False,False)
        repair = builder.preview(self.g,self.request,False,False,repair='files')
        self.assertNotEqual(original['material'], repair['material'])
        self.assertIn(builder.REPAIR['files'],repair['prompt'])
        with self.assertRaises(ValueError):
            builder.preview(self.g,self.request,False,False,repair='any other instructions')
        records = []
        reply = dict(graph=graph.encode(self.draft()).decode(),summary='OK',question='')
        def infer(prompt,schema):
            self.assertEqual(prompt,repair['prompt'])
            return reply,dict(simulated=True)
        new = builder.propose(self.g,self.request,infer,records.append,repair='files')
        reopened = builder.reopen(records[0])
        self.assertTrue(reopened['sameInstructions'])
        self.assertEqual(reopened['graph'],new['graph'])

    def test_validate_known_types_without_guessing_unknown_paths(self):
        g = self.draft()
        def use(source):
            g['nodes'][-1]['config']['arg'] = self.raw.replace('/note',source)
            graph.validate(g)
        with self.assertRaisesRegex(ValueError,'field'):
            use('/note/unknown')
        g['nodes'][0]['out'] = g['edges'][0]['type'] = 'object'
        use('/note/unknown')
        with self.assertRaisesRegex(ValueError,'needs text'):
            use('/note')
        g['nodes'].insert(0, node('source','Idea','input',0))
        g['nodes'][1].update(kind='agent',config=dict(prompt='Write',fields=['title']))
        g['edges'].append({'from':'source','to':'note','type':'text','when':'always','port':'request'})
        use('/note/title')
        with self.assertRaisesRegex(ValueError,'field'):
            use('/note/missing')
        with self.assertRaisesRegex(ValueError,'field'):
            use('/note/title/detail')
