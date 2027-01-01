"""Distinguish a collected value from its human decision, a local observation and delivery."""
from copy import deepcopy
import secrets
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import agent_files
import app
import audit
import engine
from examples import node, cycle
import graph
import local_script
import collected_results

TEXT = 'Open 7\nCheck the title — yes.\r\n'
NAME = 'Notes.txt'


def receipt(text=TEXT):
    return dict(name=NAME, readback=text, bytes=len(text.encode()), bytesMatch=True,
                sha256=graph._digest_bytes(text.encode()))


def grouped(live=False, reverse=False, wrapped=False):
    nodes = [node('original', 'Original', 'input', 0),
             node('accept', 'Review this note', 'human', 1, prompt='Use this note?'),
             node('other', 'Another note', 'input', 0, 360),
             node('match', 'Compare the note', 'check', 3, op='text_receipt', arg=NAME),
             node('packet', 'Collected notes', 'script', 4, out='object', op='collect', arg='')]
    edges = [('original','accept'), ('accept','match','body'), ('claim','match','report'),
             ('accept','packet','note'), ('match','packet','compared'), ('other','packet','sibling')]
    if live:
        props = {k:dict(type='boolean' if k=='bytesMatch' else 'integer' if k=='bytes' else 'string')
                 for k in receipt()}
        schema = dict(type='object',properties=props,required=list(props),additionalProperties=False)
        nodes.append(node('claim', 'Read the working file', 'agent', 2, out='object',
                          fields=list(props), contract=dict(version=1,schema=schema), prompt='Compare the note.'))
        edges.append(('accept','claim'))
    else:
        nodes.append(node('claim', 'Supplied receipt', 'input', 0, 550, 'object'))
    if wrapped:
        nodes.extend([node('keep','Keep packet','script',5,out='object',op='identity',arg=''),
                      node('require','Require packet','check',6,out='object',op='result',arg='')])
        edges.extend([('packet','keep','data'),('keep','require','bundle')])
    return cycle('Return to a collected result', nodes, edges[::-1] if reverse else edges)


class Collected(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        self.unexpected = Mock(side_effect=AssertionError('Unexpected provider call'))
        self.addCleanup(self.unexpected.assert_not_called)
        self.host = app.Studio(self.root, self.unexpected)
        self.addCleanup(self.host.stop)

    def finish(self, g=None, inputs=None, key='accept', invoke=None):
        graph_value = g or grouped()
        provider = invoke or self.unexpected
        runtime = engine.Engine(self.host.runs, provider)
        rid, _ = runtime.create_once(graph_value, inputs or dict(original=TEXT,other=TEXT,claim=receipt()),
                                     ['inference'] if invoke else [], 'a'*32, call_limit=int(bool(invoke)))
        if invoke:
            runtime.work_grant = agent_files.Grant(self.root, runtime.peek(rid),
                                                   dict(files=True,web=False,calls=5,kib=64))
        r = runtime.advance(rid)
        self.assertEqual(r['status'], 'waiting')
        runtime.action(rid,'approve',key,r['states'][key]['token'],expected=len(r['events']))
        r = runtime.advance(rid)
        self.assertEqual(r['status'], 'completed', [(k,s.get('error')) for k,s in r['states'].items() if s['status']!='completed'])
        audit.trace(r,engine._Plan.for_run(r))
        return r

    def display(self, run, local=True, display=True):
        return self.host.request('read',dict(id=run['id'],display=display),local_log=local)

    def test_only_real_forwarders_expose_the_exact_forwarded_port(self):
        data = self.display(self.finish(grouped(wrapped=True)))
        links = data['collectedResult']['forwarding']
        self.assertEqual([w['port'] for w in links], ['bundle','data'])
        self.assertEqual(data['trace']['require']['forwardPort'], 'bundle')
        self.assertEqual(data['trace']['keep']['forwardPort'], 'data')
        for key in ('accept','packet','other','match'):
            self.assertNotIn('forwardPort',data['trace'][key])

    def test_collected_text_has_its_own_decision_after_restart(self):
        r = self.finish()
        self.host.stop()
        self.host = app.Studio(self.root, self.unexpected)
        self.addCleanup(self.host.stop)
        for local, display in ((True,False),(False,True),(False,False)):
            self.assertNotIn('collectedResult', self.display(r,local,display))
        data = self.display(r)
        self.assertEqual(data['resultApprovals'], [])
        proof = data['collectedResult']
        self.assertEqual(proof['output'], 'packet')
        self.assertEqual(proof['version'], r['states']['packet']['version'])
        item, = proof['items']
        self.assertEqual(set(item['ports']), {'note','compared'})
        self.assertEqual(item['gate'], 'accept')
        self.assertEqual(item['version'], r['states']['accept']['version'])
        self.assertEqual(r['events'][item['seq']-1]['event'], 'approve')
        self.assertEqual(item['source'], 'original')
        self.assertEqual(item['sha256'], receipt()['sha256'])
        check, = item['receipts']
        self.assertEqual((check['check'],check['claim'],check['name']), ('match','claim',NAME))
        self.assertNotIn('observation', check)
        self.assertNotIn('Check the title', json.dumps(proof))
        self.assertFalse(data['deliveryIds'])
        self.assertEqual(self.host.engine.peek(r['id']),r)

    def observed(self, *, path=NAME, text=TEXT, edited=None, offset=None, write_only=False):
        def invoke(prompt, schema, cancel, reader):
            args = dict(path=path)
            write = json.loads(reader.call('write_file', dict(args, text=text)))
            self.assertNotIn('error', write)
            if offset is not None:
                args['offset'] = offset
            if not write_only:
                self.assertNotIn('error', json.loads(reader.call('read_file',args)))
            if edited:
                reader.call('write_file',dict(path=path,text=edited,sha256=write['sha256']))
                reader.call('read_file',args)
            return receipt(), dict(synthetic=True,tools=True)
        return self.finish(grouped(live=True,reverse=True),dict(original=TEXT,other=TEXT),invoke=invoke)

    def test_observed_file_is_a_historical_claim_only(self):
        r = self.observed()
        reads = [e for e in r['events'] if e['event']=='work-tool' and e['record']['tool']=='read_file']
        self.assertEqual(len(reads),1)
        proof = self.display(r)['collectedResult']
        self.assertEqual(proof['items'][0]['receipts'][0]['observation'],reads[0]['seq'])
        # No further I/O is needed to reconstruct the historical read.
        self.host.stop()
        self.host = app.Studio(self.root, self.unexpected)
        self.addCleanup(self.host.stop)
        self.assertEqual(proof,self.display(r)['collectedResult'])

    def test_first_offset_zero_matches(self):
        r = self.observed(offset=0)
        item, = self.display(r)['collectedResult']['items']
        self.assertGreater(item['receipts'][0]['observation'],item['seq'])

    def test_same_length_different_content_is_not_a_file_match(self):
        r = self.observed(text=TEXT.replace('7','8'))
        self.assertNotIn('observation',self.display(r)['collectedResult']['items'][0]['receipts'][0])

    def test_same_content_another_path_is_not_a_file_match(self):
        r = self.observed(path='Other.txt')
        self.assertNotIn('observation',self.display(r)['collectedResult']['items'][0]['receipts'][0])

    def test_reported_write_without_read_is_not_a_file_match(self):
        r = self.observed(write_only=True)
        self.assertNotIn('observation',self.display(r)['collectedResult']['items'][0]['receipts'][0])

    def test_later_disputed_read_prevents_positive_claim(self):
        r = self.observed(edited=TEXT+'!')
        self.assertNotIn('observation',self.display(r)['collectedResult']['items'][0]['receipts'][0])

    def test_untracked_journal_cannot_supply_its_own_display_claim(self):
        r = self.observed(path='Other.txt')
        fake = self.display(r)['collectedResult']
        fake['items'][0]['receipts'][0]['observation'], = [
            e['seq'] for e in r['events'] if e['event'] == 'work-tool' and e['record']['tool'] == 'read_file']
        path = self.host.engine._path(r['id'])
        # Older completed local journals without a head can be inspected.
        for suffix in ('.head', '.lock'):
            path.with_suffix(suffix).unlink()
        for malformed in (False, True):
            sample = deepcopy(r)
            if malformed:
                sample.update(collectedResult=fake, reviewedFiles=[{'gate':'fake'}],
                              resultApprovals=[{'node':'fake'}], finalOutputs=['fake'])
            path.write_bytes(graph.encode(dict(sample, checksum=graph.digest(sample))))
            for local, display in ((True, True), (False, True), (True,False)):
                data = self.display(r,local,display)
                self.assertNotIn('collectedResult',data)
                self.assertNotIn('reviewedFiles',data)
                self.assertFalse(data.get('resultApprovals'))
                self.assertNotEqual(data.get('finalOutputs'),['fake'])

    def test_stale_approval_or_different_value_never_reuses_a_proof(self):
        r = self.finish()
        for change in ['output','source','compare','actor','event','head','pending','interrupted']:
            x = deepcopy(r)
            gate = x['states']['accept']
            decision, = [e for e in x['events'] if e['event'] == 'approve']
            if change == 'output':
                x['states']['packet']['output']['note'] = TEXT.replace('7','8')
            elif change == 'source':
                gate['versions']['original'] = x['states']['other']['version']
            elif change == 'compare':
                x['inputs']['claim']['bytesMatch'] = False
            elif change == 'actor':
                decision['actor'] = 'someone else'
            elif change == 'event':
                decision['version'] = x['states']['other']['version']
            elif change == 'head':
                x['events'][-1]['time'] += 1
            elif change == 'pending':
                x['needsRecovery'] = True
            else:
                x['status'] = 'partial'
            self.assertIsNone(collected_results.collected_result(self.host.engine,x),change)
        self.assertIsNotNone(collected_results.collected_result(self.host.engine,r))

    def test_projected_field_of_an_approved_object(self):
        g = cycle('An approved record', [
            node('record', 'Record', 'input', 0, out='object'),
            node('accept', 'Approve record', 'human', 1, out='object', prompt='Approve this record?'),
            node('title', 'Read title', 'script', 2, op='field', arg='title'),
            node('bundle', 'Note', 'script', 3, out='object', op='collect', arg=''),
            node('result', 'Require note', 'check', 4, out='object', op='result', arg=''),
        ], [('record','accept'), ('accept','title'), ('title','bundle','copy'), ('bundle','result')])
        r = self.finish(g, {'record':dict(title=TEXT,private='Do not copy')})
        data = self.display(r)['collectedResult']
        self.assertEqual((data['output'],data['collector']), ('result','bundle'))
        item, = data['items']
        self.assertEqual(item['fields'],['title'])
        self.assertEqual(item['ports'],['copy'])
        self.assertNotIn('Do not copy',json.dumps(data))

    def nested(self, pick=None):
        inner = cycle('Two equal outputs', [
            node('inbox', 'Inbox', 'input', 0),
            node('accept', 'Accept', 'human', 1, prompt='Accept the first copy?'),
            node('unsigned', 'Unapproved', 'script', 1, 420, op='identity', arg=''),
        ], [('inbox','accept'), ('inbox','unsigned')])
        nodes = [node('source', 'Source', 'input', 0),
                 node('child', 'Child', 'cycle', 1, out='object', pin=graph.digest(inner)),
                 node('packet', 'Final packet', 'script', 3, out='object', op='collect', arg='')]
        wires = [('source','child')]
        if pick:
            nodes.append(node('pick', 'Select one', 'script', 2, op='field', arg=pick))
            wires.append(('child','pick'))
        wires.append(('pick' if pick else 'child','packet','note'))
        return self.finish(cycle('Test nested approvals',nodes,wires,[inner]),dict(source=TEXT),key='child/accept')

    def test_approval_is_only_for_one_nested_port(self):
        data = self.display(self.nested())['collectedResult']
        item, = data['items']
        self.assertEqual(item['gate'],'child/accept')
        self.assertEqual(item['ports'],['note.accept'])
        self.assertEqual([w['source'] for w in item['routes'][0]],['child','child/accept'])

    def test_selecting_the_approved_outlet(self):
        item, = self.display(self.nested('accept'))['collectedResult']['items']
        self.assertEqual(item['gate'],'child/accept')
        self.assertEqual(item['ports'],['note'])

    def test_selecting_the_other_outlet_with_identical_text(self):
        self.assertNotIn('collectedResult',self.display(self.nested('unsigned')))

    def test_an_equivalent_format_change_never_inherits_a_decision(self):
        g = cycle('Reformatted', [
            node('note', 'Note', 'input', 0),
            node('accept', 'Accept', 'human', 1, prompt='Accept this?'),
            node('format', 'Format', 'script', 2, op='trim', arg=''),
            node('packet', 'Packet', 'script', 3, out='object', op='collect', arg=''),
        ], [('note','accept'), ('accept','format'), ('format','packet')])
        r = self.finish(g,dict(note='Already trimmed'))
        self.assertNotIn('collectedResult',self.display(r))

    def scripted(self, *, change='', operator=True):
        """An approved object and a separate script result, with no filesystem access."""
        page = change.startswith('html')
        filename = 'Preview.html' if page else NAME
        content = '<button>Open 7</button>' if page else TEXT

        def report(name, port):
            return node(name,'Check '+name,'program',2,out='object',language='bash',
                        source='exit 2', stdin=port, argv=[], timeout=5, maxBytes=4096)

        nodes = [
            node('input', 'Original', 'input', 0),
            report('copy','text'),
            node('compare', 'Check copy', 'check', 3, op='text_receipt', arg=filename),
            node('size','Count checked characters','script',4,out='number',op='count',arg=''),
            node('location','Record filename','script',3,op='field',arg='path'),
            node('hash','Read digest','script',3,op='field',arg='sha256'),
            node('bytes','Read byte count','script',3,out='number',op='field',arg='bytes'),
            node('details','File evidence','script',4,out='object',op='collect',arg=''),
            node('candidate','Bundle for review','script',5,out='object',op='collect',arg=''),
            node('accept','Approve bundle','human',6,out='object',prompt='Keep this version?'),
            report('inspect','selected'),
            node('packet','Final collection','script',8,out='object',op='collect',arg='')]
        edges = [('input','copy','text'), ('copy','compare','receipt'), ('input','compare','text'),
                 ('compare','size'), ('copy','location'), ('copy','hash'), ('copy','bytes'),
                 ('size','details','characters'), ('location','details','destination'),
                 ('hash','details','sha256'), ('bytes','details','bytes'), ('details','candidate','record'),
                 ('input','candidate','body'), ('candidate','accept'),
                 ('accept' if operator else 'candidate','inspect','selected'),
                 ('accept','packet','approved'), ('inspect','packet','verification')]
        if change == 'unrelated':
            nodes += [node('body','A different note','input',0),node('other','Another copy','input',0)]
            edges.remove(('input','candidate','body'))
            edges.extend([('body','candidate','body'), ('other','candidate','oldDraft')])
        if change == 'ambiguous':
            nodes.extend([node('duplicate','Same bytes','input',0),
                          node('second','Another check','check',3,op='text_receipt',arg=filename)])
            edges.extend([('duplicate','second','name'),('copy','second','claim'),
                          ('second','details','text'),('duplicate','candidate','secondBody')])
        g = cycle('Approve and compare a file', nodes, edges)
        before = dict(receipt(content),name=filename,path='/private/tmp/fiction/'+filename)
        after = {k:before[k] for k in ('path','bytes','bytesMatch','sha256')}
        if page:
            value = {'htmltrue':True,'htmlfalse':False,'htmltext':'true','htmlnumber':1}
            if change in value:
                after['runtimeTested'] = value[change]
        elif change == 'unsupported':
            after = dict(bytesMatch=True)
        elif change == 'readback':
            after['readback'] = TEXT.replace('7','8')
        elif change == 'path':
            after['path'] = '/private/tmp/other/'+NAME
        elif change == 'digest':
            after['sha256'] = receipt(TEXT.replace('7','8'))['sha256']
        elif change == 'length':
            after['bytes'] += 1
        elif change == 'unconfirmed':
            after['bytesMatch'] = 1
        elif change == 'missing':
            after.pop('sha256')
        elif change == 'input':
            after.pop('path')
        engine_ = self.host.engine
        inputs = dict(input=content)
        if change == 'ambiguous':
            inputs['duplicate'] = content
        if change == 'unrelated':
            inputs.update(body=TEXT.replace('7','8'),other=TEXT)
        rid, _ = engine_.create_once(g,inputs,[],secrets.token_hex(16),call_limit=0)
        r = engine_.advance(rid)

        def record(key, reply):
            preview = self.host.request('program-preview', dict(id=rid, node=key,
                         token=r['states'][key]['token'], expected=len(r['events'])), local_log=True)
            data = {k:preview[k] for k in ('id','node','ticket','token','expected','material')}
            with patch.object(local_script, 'invoke', return_value=reply) as provider:
                self.host.request('program-run', dict(data,confirmed=True), local_log=True)
                self.host.wait_for_work()
                provider.assert_called_once()
            return engine_.peek(rid)

        r = record('copy',before)
        engine_.action(rid,'approve','accept',r['states']['accept']['token'],expected=len(r['events']))
        r = engine_.advance(rid)
        r = record('inspect',after)
        self.assertEqual(r['status'],'completed')
        with patch.object(local_script,'invoke',side_effect=AssertionError('No historical execution')):
            audit.trace(r,engine._Plan.for_run(r))
        return r

    def test_runtime_flags_do_not_promote_a_script_report(self):
        for key in ('html', 'htmltrue', 'htmlfalse', 'htmltext', 'htmlnumber'):
            with self.subTest(key=key):
                part, = self.display(self.scripted(change=key))['collectedResult']['items']
                report, = part['reports']
                self.assertEqual(report['status'],'consistent')
                self.assertEqual(report['name'],'Preview.html')
                self.assertNotIn('observation', report)
                self.assertNotIn('runtimeTested', report)
                self.assertFalse(part['receipts'])

    def test_separate_script_report_is_not_a_studio_observation(self):
        r = self.scripted()
        with patch.object(local_script,'invoke',side_effect=AssertionError('No historical execution')):
            data = self.display(r)
        part, = data['collectedResult']['items']
        self.assertEqual(part['ports'],['approved'])
        self.assertEqual(part['receipts'],[])
        claim, = part['reports']
        self.assertEqual(claim['port'],'verification')
        self.assertEqual(claim['node'],'inspect')
        self.assertEqual(claim['version'],r['states']['inspect']['version'])
        self.assertEqual(claim['status'],'consistent')
        self.assertGreater(claim['seq'],part['seq'])
        self.assertEqual(claim['name'],NAME)
        self.assertEqual(claim['material'],['body'])
        self.assertNotIn('observation', claim)
        self.assertNotIn('/private/tmp/',json.dumps(part))
        self.assertFalse(data['deliveryIds'])

    def test_reused_receipt_cannot_pick_between_equal_fields(self):
        part, = self.display(self.scripted(change='ambiguous'))['collectedResult']['items']
        self.assertEqual(part['gate'],'accept')
        self.assertFalse(part.get('reports'))

    def test_unrelated_script_cannot_credit_a_sibling(self):
        r = self.scripted(operator=False)
        part, = self.display(r)['collectedResult']['items']
        self.assertFalse(part.get('reports'))

    def test_disputed_or_incomplete_delivery_reports_are_not_positive(self):
        for change in ('readback','path','length','digest','unconfirmed','unsupported','missing','input'):
            with self.subTest(change=change):
                r = self.scripted(change=change)
                part, = self.display(r)['collectedResult']['items']
                self.assertEqual(part['gate'],'accept')
                self.assertFalse(part['receipts'])
                if change in ('path','length','digest','readback'):
                    record, = part['reports']
                    self.assertEqual(record['status'],'disputed')
                else:
                    self.assertFalse(any(x['status']=='consistent' for x in part.get('reports',())))

    def test_only_current_approval_after_identical_new_draft(self):
        g = cycle('Fresh decision', [
            node('input','First note','input',0),
            node('author','Receive the note','agent',1,out='object',fields=['text'],prompt='Repeat the note exactly.'),
            node('first','Confirm text','human',2,out='object',prompt='Approve the note?'),
            node('second','Next review','human',3,out='object',prompt='Keep this copy?',target='author'),
            node('packet','Packet','script',4,out='object',op='collect',arg=''),
        ], [('input','author'), ('author','first'), ('first','second'),
            ('first','packet','earlier'), ('second','packet','latest')])
        runtime = engine.Engine(self.host.runs,lambda *_, **kwargs:(dict(text=TEXT),dict(synthetic=True)))
        rid, _ = runtime.create_once(g,{'input':TEXT},['inference'],'a'*32,call_limit=2)
        r = runtime.advance(rid)
        def decide(command, key, note=''):
            self.assertEqual(r['status'],'waiting')
            runtime.action(rid,command,key,r['states'][key]['token'],note,expected=len(r['events']))
            return runtime.advance(rid)
        r = decide('approve','first')
        prior = r['states']['first']['version']
        self.assertNotIn('collectedResult',self.display(r))
        r = decide('revise','second','Check once more.')
        r = decide('approve','first')
        r = decide('approve','second')
        self.assertEqual(r['status'],'completed')
        self.assertNotEqual(r['states']['first']['version'],prior)
        items = self.display(r)['collectedResult']['items']
        self.assertEqual(len(items),2)
        for row in items:
            self.assertEqual(row['version'],r['states'][row['gate']]['version'])
            self.assertNotEqual(row['version'],prior)
        self.assertEqual({i['ports'][0]:i['gate'] for i in items},dict(earlier='first',latest='second'))

    def test_two_selected_fields_in_a_row(self):
        g = cycle('Nested values',[
            node('input','Record','input',0,out='object'),
            node('accept','Accept','human',1,out='object',prompt='Approve?'),
            node('details','Section','script',2,op='field',arg='details',out='object'),
            node('title','Title','script',3,op='field',arg='title'),
            node('packet','Packet','script',4,out='object',op='collect',arg=''),
        ], [('input','accept'),('accept','details'),('details','title'),('title','packet')])
        r = self.finish(g,dict(input=dict(details=dict(title=TEXT),title=TEXT.replace('7','8'))))
        item, = self.display(r)['collectedResult']['items']
        self.assertEqual(item['fields'],['details','title'])
        self.assertEqual(item['sha256'],receipt()['sha256'])

    def test_equal_copy_outside_checked_path_is_not_credited(self):
        r = self.scripted(change='unrelated')
        part, = self.display(r)['collectedResult']['items']
        self.assertFalse(part.get('reports'))
