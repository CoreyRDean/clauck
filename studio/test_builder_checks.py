
"""Local graph repair before review, with exact independent reply replay."""
import unittest
from copy import deepcopy

import builder
from examples import cycle, node
import graph


def input_graph():
    return cycle('Example', [node('left', 'Left', 'input', 0), node('right', 'Right', 'input', 0, row=400)], [])


def two_failures():
    g = input_graph()
    for key, out in (('annex', 'object'), ('lean', 'text')):
        g['nodes'].append(node(key, key.title(), 'script', 1, out=out, op='identity', arg=''))
        g['edges'].extend([{'from': src, 'to': key, 'port': src, 'type': 'text', 'when': 'always'}
                           for src in ['left', 'right']])
    return g


class ProposalChecks(unittest.TestCase):
    def send(self, before, draft, *, question=''):
        self.saved, self.calls = [], []
        reply = dict(graph=graph.encode(draft).decode(), question=question, summary='Updated')
        def invoke(prompt, schema):
            self.calls.append(prompt)
            return reply, dict(adapter='codex', outputDigest=graph.digest(reply))
        return builder.propose(before, 'Group each pair.', invoke, self.saved.append)

    def test_all_bad_identities_fixed_on_one_reply_with_exact_inputs_and_receipt(self):
        before, draft = input_graph(), two_failures()
        original = deepcopy((before, draft))
        with self.assertRaisesRegex(ValueError, 'Pass through'):
            graph.validate(deepcopy(draft))
        result = self.send(before, draft)
        self.assertEqual((before, draft), original)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(result['localFixes']), 2)
        self.assertEqual(result['graph']['edges'], draft['edges'])
        self.assertEqual(graph.loads(self.saved[0]['reply']['graph']), draft)
        self.assertEqual(builder.reopen(self.saved[0])['graph'], result['graph'])
        annex, lean = result['graph']['nodes'][-2:]
        values = dict(left='north', right='south')
        self.assertEqual(graph.compute(annex, values), values)
        self.assertEqual(graph.compute(lean, values), 'north\n\nsouth')

    def test_restore_omitted_reference_without_exposing_original_or_accepting_a_foreign_hash(self):
        old = cycle('Example', [node('left','Left','input',0),
                    node('reader','Reader','agent',1,out='object',prompt='private phrase',fields=['result'])],
                    [('left', 'reader')])
        draft = deepcopy(old)
        draft['name'] = 'Example edit'
        for config in (None, {}, dict(prompt='invented'), dict(prompt='invented', fields=['result'])):
            draft['nodes'][1].pop('config', None)
            if config is not None:
                draft['nodes'][1]['config'] = config
            result = self.send(old, draft)
            self.assertEqual(result['graph']['nodes'], old['nodes'])
            self.assertNotIn('private phrase', result['summary']+self.calls[0])
            self.assertEqual(builder.reopen(self.saved[0])['graph'], result['graph'])
        for changed in (dict(prompt='task', fields=['other']), dict(prompt='task',access={})):
            draft['nodes'][1]['config'] = changed
            with self.assertRaisesRegex(builder.InvalidProposal, 'retained configuration'):
                self.send(old, draft)
        draft['nodes'][1]['config'] = dict(retainedConfig='0'*64)
        with self.assertRaisesRegex(builder.InvalidProposal, 'retained config') as problem:
            self.send(old, draft)
        self.assertEqual(problem.exception.repair, 'settings')
        self.assertFalse(self.saved)

    def test_chained_groups_reach_existing_agent_without_touching_its_settings(self):
        old = input_graph()
        old['nodes'].append(node('draft','Draft','agent',2,out='object',prompt='private',fields=['result']))
        old['edges'].append({'from':'left','to':'draft','port':'primary','type':'text','when':'always'})
        graph.validate(old)
        draft = two_failures()
        draft['nodes'][2]['config'].pop('arg')
        draft['nodes'].extend([node('group','Group','script',2,out='object',op='collect',arg=''),
                               {**old['nodes'][2], 'config':{}}])
        draft['edges'].extend([*old['edges'],
                               {'from':'annex','to':'group','port':'data','type':'object','when':'always'},
                               {'from':'group','to':'draft','port':'extra','type':'object','when':'always'},
                               {'from':'lean','to':'draft','port':'text','type':'text','when':'always'}])
        result = self.send(old, draft)
        self.assertEqual(len(result['localFixes']), 3)
        self.assertEqual(result['graph']['edges'], draft['edges'])
        self.assertEqual(result['graph']['nodes'][-1], old['nodes'][-1])
        self.assertEqual(builder.reopen(self.saved[0])['graph'], result['graph'])

    def test_check_downstream_fields_through_human_approval_before_review(self):
        draft=two_failures()
        draft['nodes'].extend([node('approve','Approve','human',2,out='object',prompt='Approve?'),
                               node('use','Use','script',3,out='text',op='field',arg='title')])
        draft['edges'].extend([{'from':'annex','to':'approve','port':'input','type':'object','when':'always'},
                               {'from':'approve','to':'use','port':'choice','type':'object','when':'always'}])
        with self.assertRaisesRegex(builder.InvalidProposal, 'Pass through'):
            self.send(input_graph(),draft)
        draft['nodes'][2]['config']['op']='collect'
        with self.assertRaisesRegex(builder.InvalidProposal, 'matching input name'):
            self.send(input_graph(),draft)
        self.assertFalse(self.saved)
        draft['nodes'][-1]['config']['arg']='left'
        result=self.send(input_graph(),draft)
        self.assertEqual(result['graph']['nodes'][-1]['config']['arg'],'left')

    def test_leave_ambiguous_wires_saved_operations_and_clarifications_alone(self):
        draft = two_failures()
        old = deepcopy(draft)
        old['edges'] = old['edges'][:-1]
        old['nodes'][-2]['config']['op'] = 'collect'
        graph.validate(old)
        with self.assertRaisesRegex(builder.InvalidProposal, 'Pass through'):
            self.send(old, old | {'edges': draft['edges']})
        with self.assertRaisesRegex(builder.InvalidProposal, 'clarification'):
            self.send(input_graph(), draft, question='Which input?')
        for kind in ('field', 'conditional', 'number'):
            bad = deepcopy(draft)
            if kind == 'field':
                bad['nodes'].append(node('pick', 'Pick', 'script', 2, op='field', arg='missing'))
                bad['edges'].append({'from':'annex','to':'pick','port':'input','type':'object','when':'always'})
            elif kind == 'conditional':
                bad['edges'][0]['when'] = 'true'
            else:
                bad['nodes'][-1]['out'] = 'number'
            with self.subTest(kind=kind), self.assertRaises(builder.InvalidProposal):
                self.send(input_graph(), bad)
            self.assertFalse(self.saved)

    def nested_draft(self, field='left', document=None):
        steps = input_graph()['nodes'] + [
            node('pocket','Pocket','script',1,out='object',op='collect',arg=''),
            node('store','Envelope','script',2,out='object',op='collect',arg=''),
            node('approval','Approve','human',3,out='object',prompt='Approve?')]
        wires = [('left','pocket'),('right','pocket'),('pocket','store','alias'),('store','approval')]
        if document:
            raw = graph.encode(dict(version=1,documents={'Summary.md':document})).decode()
            steps.append(node('send','Pack','script',4,out='object',op='documents',arg=raw))
            wires.append(('approval','send'))
        else:
            steps.extend([node('item','Read','script',4,out='object',op='field',arg='alias'),
                          node('send','Result','script',5,op='field',arg=field)])
            wires.extend([('approval','item'),('item','send')])
        return cycle('Probe', steps, wires)

    def test_follow_grouped_fields_and_document_paths_through_approval(self):
        for path in ('/approval/alias/missing','/approval/pocket/left','/approval/alias','/approval/alias/left/key',None):
            bad = self.nested_draft('not-here',path)
            # Old definitions can be read and inspected. Do not accept a new proposal.
            self.assertEqual(graph.validate(bad),bad)
            with self.subTest(path=path), self.assertRaises(builder.InvalidProposal) as issue:
                self.send(input_graph(),bad)
            self.assertEqual(issue.exception.repair,'fields')
            self.assertFalse(self.saved)
        for path in ('/approval/alias/left',None):
            reply = self.send(input_graph(),self.nested_draft(document=path))
            self.assertEqual(builder.reopen(self.saved[0])['graph'],reply['graph'])
            last = reply['graph']['nodes'][-1]
            pocket = dict(left='good',right='other')
            if path:
                self.assertIsInstance(graph.compute(last,dict(approval=dict(alias=pocket))),dict)
            else:
                self.assertEqual(graph.compute(last,dict(item=pocket)), 'good')

    def test_previous_receipt_remains_readable_when_its_path_would_now_fail(self):
        source = input_graph()
        intent = 'Group each pair.'
        proposed = self.nested_draft('absent')
        reply = dict(graph=graph.encode(proposed).decode(),question='',summary='Original')
        prompt = builder._preview_input(source,intent,attachments=8)[0]
        record = dict(format=8,source=source,intent=intent,share=False,path=None,reuse=None,large=False,
                      requestBinding=graph.digest([intent,False,None,None,None,None,False]),
                      reply=reply,provenance={},base=graph.digest(source),result=graph.digest(proposed),
                      request=graph.digest([prompt,builder.SCHEMA]),response=graph.digest(reply))
        self.assertEqual(builder.reopen(record)['graph'],proposed)
        with self.assertRaisesRegex(ValueError,'upstream field'):
            builder.reopen(dict(record,format=9))

    def test_fixed_form_fields_and_prefills_but_leave_adaptive_and_untyped_inputs_open(self):
        def draft(kind='text', prefill='/packet/left', field='answer', mode='manual', out='text'):
            f = dict(id='answer',label='Answer',kind=kind,required=True,help='',source=prefill,options=[])
            form = dict(version=1,mode=mode,instructions='Ask' if mode!='manual' else '',
                        fields=[] if mode=='adaptive' else [f])
            return cycle('Answers',input_graph()['nodes']+[
                node('packet','Grouped','script',1,out='object',op='collect',arg=''),
                node('ask','Question','human',2,out='object',prompt='Which?',form=form),
                node('pick','Answer','script',3,out=out,op='field',arg=field)],
                [('left','packet'),('right','packet'),('packet','ask'),('ask','pick')])
        for bad in [draft(prefill='/packet/unknown'),draft(field='wrong'),draft(kind='toggle'),
                    draft(prefill='',kind='toggle',out='text'),draft(mode='guided',field='wrong')]:
            with self.assertRaises(builder.InvalidProposal) as problem:
                self.send(input_graph(),bad)
            self.assertEqual(problem.exception.repair,'fields')
        for valid in [draft(),draft(prefill='',kind='toggle',out='boolean'),draft(field='unknown',mode='adaptive')]:
            self.assertEqual(self.send(input_graph(),valid)['graph'],valid)
        opened = cycle('Unknown', [
            node('payload','Source','input',0,out='object'),
            node('group','Group','script',1,out='object',op='collect',arg=''),
            node('pick','Payload','script',2,out='object',op='field',arg='payload'),
            node('value','Any','script',3,out='text',op='field',arg='runtime')],
            [('payload','group'),('group','pick'),('pick','value')])
        self.assertEqual(self.send(input_graph(),opened)['graph'],opened)

    def test_parent_connections_inform_pinned_child_validation_without_mutating_pins(self):
        child = cycle('Read an object', [
            node('data','Object','input',0,out='object'),
            node('item','Read','script',1,op='field',arg='available')],[('data','item')])
        for name in ('available','absent'):
            parent = cycle('Caller', [
                node('data','Text','input',0),
                node('group','Group','script',1,out='object',op='collect',arg=''),
                node('read','Read','cycle',2,pin=graph.digest(child))],
                [('data','group',name),('group','read')],[child])
            before = deepcopy(parent)
            draft = graph.loads(builder._preview_input(parent,'Rename')[0][len(builder.RULES):])['current']
            draft['name']='Renamed'
            if name=='available':
                self.assertEqual(self.send(parent,draft)['graph'],dict(parent,name='Renamed'))
            else:
                with self.assertRaisesRegex(builder.InvalidProposal,'upstream field'):
                    self.send(parent,draft)
            self.assertEqual(parent,before)

    def test_open_records_are_compatible_only_where_the_type_matches(self):
        import structured
        closed = dict(type='object',properties={'a':dict(type='array',items=dict(type='string'))})
        partial = dict(type='object',properties={'a':dict(type='array'),'maybe':dict(type='boolean')},
                       optional={'maybe'})
        self.assertTrue(structured.compatible(partial,closed,partial=True))
        self.assertFalse(structured.compatible(partial,closed))
        self.assertFalse(structured.compatible(dict(partial,optional=set()),closed,partial=True))
        partial['properties']['a']['type']='object'
        self.assertFalse(structured.compatible(partial,closed,partial=True))

    def test_branch_can_skip_before_an_always_wire_reaches_a_group(self):
        import engine
        contract = dict(version=1,schema=dict(type='object',required=['main'],
                        properties=dict(main=dict(type='string')),additionalProperties=False))
        draft = cycle('Optional input', [
            node('flag','Flag','input',0,out='boolean'),
            node('text','Main','input',0),
            node('branch','Sometimes','script',1,out='boolean',op='identity',arg=''),
            node('group','Group','script',2,out='object',op='collect',arg=''),
            node('inspect','Check','check',3,out='object',op='schema',arg=graph.encode(contract).decode())],
            [('flag','branch','flag','true'),('branch','group','extra'),('text','group','main'),('group','inspect')])
        self.assertEqual(self.send(input_graph(),draft)['graph'],draft)
        plan = engine._Plan(draft)
        ready = dict(status='completed',output='Value',version='v')
        values, _ = plan.inputs(dict(branch=dict(status='skipped'),text=ready),'group')
        self.assertEqual(values,{'main':'Value'})
        result = graph.compute(draft['nodes'][-2],values)
        self.assertEqual(graph.compute(draft['nodes'][-1],dict(group=result)),values)
        draft['edges'][0]['when']='always'
        with self.assertRaisesRegex(builder.InvalidProposal,'schema conflicts'):
            self.send(input_graph(),draft)

    def test_accumulated_repairs_are_fixed_deduplicated_and_bound_to_preview_and_receipt(self):
        source, intent = input_graph(), 'Group each pair.'
        codes = ['settings','fields']
        view = builder.preview(source,intent,False,True)
        revised = builder.preview(source,intent,False,True,repair=codes)
        self.assertNotEqual(view['material'],revised['material'])
        self.assertLessEqual(revised['bytes']-view['bytes'],view['repairMargins'][1])
        full = builder.preview(source,intent,False,True,repair=list(builder.REPAIR))
        self.assertEqual(full['bytes']-view['bytes'],view['repairMargins'][-1])
        self.assertEqual(full['repairMargins'],[0])
        self.assertEqual(full['bytes']-revised['bytes'],revised['repairMargins'][-1])
        target = self.nested_draft()
        records = []
        def send(prompt, schema):
            self.assertEqual(prompt,revised['prompt'])
            body = graph.loads(prompt[len(builder.RULES):])
            self.assertEqual(body['correction'],' '.join(builder.REPAIR[key] for key in codes))
            return dict(graph=graph.encode(target).decode(),summary='Grouped',question=''),{}
        result = builder.propose(source,intent,send,records.append,repair=codes)
        self.assertEqual(builder.reopen(records[0])['graph'],result['graph'])
        with self.assertRaises(ValueError):
            builder.reopen(dict(records[0],repair=list(reversed(codes))))
        for bad in [[],['fields','fields'],['fields','my private prompt'],{},[{'bad':True}],True]:
            with self.assertRaisesRegex(ValueError,'Unknown repair'):
                builder.preview(source,intent,False,True,repair=bad)
