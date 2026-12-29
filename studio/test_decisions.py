"""Deterministic UI/API contract for concurrent human decisions."""
import copy
from pathlib import Path
import tempfile
import unittest

import app
import examples
import gates
import graph
import inspection
import packet


def option(value, source=''):
    return dict(value=value,label=value.title(),detail='',source=source)


def question(key='reply', kind='choice', **kw):
    choices = [option('one','/left'),option('two','/right')] if kind in ('choice','multiple') else []
    q = dict(id=key,label='Your response',kind=kind,required=True,source='',options=choices,help='')
    return dict(q,**kw)


def form(mode='manual'):
    fields = [] if mode=='adaptive' else [question(),question('scope','paragraph',source='/left')]
    return dict(version=1,mode=mode,fields=fields,instructions='Show both sources.')


def block(kind,**kw):
    return dict(dict(kind=kind,title='',text='',field='',source='',other=''),**kw)


def designed(adaptive=False):
    return dict(headline='Compare the two notes',overview='They are different.',
                fields=[question()] if adaptive else [],
                blocks=[block('pair',source='/left',other='/right'),block('field',field='reply')]+
                       ([] if adaptive else [block('field',field='scope')]))


def workflow(mode='manual'):
    n = examples.node
    return examples.cycle('Compare notes',[
        n('left','First note','input',0),
        n('right','Second note','input',0,300),
        n('decide','Select one','human',1,out='object',prompt='Choose a note',form=form(mode)),
        n('approve','Approve title','human',1,300,prompt='Approve local title'),
        n('merge','Combine','script',2,out='object',op='collect',arg='')
    ],[('left','decide'),('right','decide'),('left','approve'),('decide','merge'),('approve','merge')])


class InboxTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.calls=[]
        self.studio = app.Studio(self.home, self.infer)
        self.addCleanup(self.studio.stop)
        self.engine=self.studio.engine

    def test_unmarked_record_allows_inspection_before_reconciliation(self):
        rid = self.engine.create(workflow(),dict(left='A',right='B'),[])
        held = self.engine.advance(rid)
        path = self.engine._path(rid)
        path.with_suffix('.head').unlink()
        path.with_suffix('.lock').write_bytes(b'')
        before = path.read_bytes()
        token = held['states']['approve']['token']
        self.assertEqual(self.studio.request('inbox',{})['items'],[])
        view = self.studio.request('decision',dict(id=rid,node='approve',token=token))
        self.assertEqual(view['candidate'],'A')
        with self.assertRaises(ValueError):
            self.engine.action(rid,'approve','approve',token)
        self.assertEqual(before,path.read_bytes())
        check = self.studio.request('read',dict(id=rid))['needsBaseline']
        self.studio.request('baseline',dict(id=rid,expected=check,reconciled=True))
        self.assertEqual(len(self.studio.request('inbox',{})['items']),2)
        self.assertEqual(before,path.read_bytes())

    def infer(self,prompt,schema,cancel=None):
        self.calls.append(prompt)
        return designed('"mode":"adaptive"' in prompt), {'synthetic':True}

    def wait(self,mode='manual'):
        g=workflow(mode)
        rid=self.engine.create(g,{'left':'First','right':'Second'},graph.effects(g))
        waiting=self.engine.advance(rid)
        self.assertEqual(waiting['status'],'waiting')
        self.assertEqual(waiting['states']['approve']['status'],'waiting')
        item=waiting['states']['decide']
        return rid, item['token'], graph.digest(item['candidate'])

    def test_manual_guided_and_adaptive(self):
        for mode in ('manual','guided','adaptive'):
            self.calls.clear()
            with self.subTest(mode=mode):
                rid, token, candidate = self.wait(mode)
                r = self.engine.read(rid)
                self.assertEqual(inspection.summary(r['graph'])['turns'],int(mode!='manual'))
                if mode != 'manual':
                    self.assertIn('First',self.calls[0])
                    self.assertIn('Second',self.calls[0])
                for data in (dict(candidate='0'*64,answers={}),dict(candidate=candidate,answers={'reply':'unknown'})):
                    with self.assertRaises(ValueError):
                        self.engine.action(rid,'respond','decide',token,**data)
                with self.assertRaises(ValueError):
                    self.engine.action(rid,'approve','decide',token)
                reply = {'reply':'two'}
                if mode!='adaptive':
                    reply['scope']='Edited first note'
                self.engine.action(rid,'respond','decide',token,candidate=candidate,answers=reply)
                with self.assertRaises(ValueError):
                    self.engine.action(rid,'respond','decide',token,candidate=candidate,answers=reply)
                self.assertEqual(len(self.studio.request('inbox',{})['items']),1)
                self.engine.action(rid,'approve','approve',r['states']['approve']['token'])
                done=self.engine.advance(rid)
                self.assertEqual(done['states']['merge']['output'], {'approve':'First','decide':reply})
                self.assertEqual(len(self.calls),int(mode!='manual'))
                proof=packet.evidence(done)
                files=packet.verify(proof,packet.sha(proof))
                self.assertEqual(proof,packet.evidence(graph.loads(files['journal.json'])))
                for change in ('view','answers','decision'):
                    bad=copy.deepcopy(done)
                    event=next(e for e in bad['events'] if e['event']=='respond')
                    if change=='view':
                        bad['states']['decide']['formEvidence']['inputs']['left']='Changed'
                    elif change=='answers':
                        event['answers']='0'*64
                    else:
                        event['event']='approve'
                    with self.assertRaises(ValueError):
                        packet.evidence(bad)

    def test_draft_cas_and_foreign_window(self):
        rid, token, candidate = self.wait('guided')
        payload=dict(id=rid,node='decide',token=token)
        window=app.Studio(self.home,self.infer)
        self.addCleanup(window.stop)
        view=window.request('decision',payload)
        self.assertEqual(view['digest'],candidate)
        draft=dict(values={'scope':'work in progress'},note='Unfinished')
        save=dict(payload,candidate=candidate,draft=draft,draftVersion='')
        version=self.studio.request('defer',save)['draftVersion']
        restored=window.request('decision',payload)
        self.assertEqual(restored['draft'],draft)
        self.assertEqual(restored['candidate'],view['candidate'])
        self.assertEqual(len(self.calls),1)
        with self.assertRaisesRegex(ValueError,'Another window'):
            window.request('defer',dict(save,draft=dict(draft,note='different')))
        answer=dict(payload,command='respond',candidate=candidate,
                    answers={'reply':'one','scope':'Current note'},draftVersion='')
        with self.assertRaisesRegex(ValueError,'newer draft'):
            window.request('action',answer)
        window.request('action',dict(answer,draftVersion=version))
        with self.assertRaisesRegex(ValueError,'Decision has changed'):
            self.studio.request('defer',save)
        self.assertEqual(len(self.studio.request('inbox',{})['items']),1)
        self.assertNotIn('work in progress',str(self.engine.read(rid)))

    def test_renewal_preserves_draft_and_blocks_old_window(self):
        from unittest.mock import patch
        g = workflow('guided')
        g['nodes'][2]['config']['expiresAfter'] = 300
        rid = self.engine.create(g,{'left':'First','right':'Second'},['inference'])
        pending = self.engine.advance(rid)['states']['decide']
        payload = dict(id=rid,node='decide',token=pending['token'])
        view = self.studio.request('decision',payload)
        draft = dict(values={'scope':'Not finished'},note='Private')
        saved = self.studio.request('defer',dict(payload,draft=draft,candidate=view['digest'],draftVersion=''))
        with patch('engine.time.time',return_value=pending['expiresAt']+1):
            with self.assertRaisesRegex(ValueError,'newer draft'):
                self.studio.request('action',dict(payload,command='refresh'))
            self.studio.request('action',dict(payload,command='refresh',**saved))
        with self.assertRaisesRegex(ValueError,'changed'):
            self.studio.request('decision',payload)
        fresh = self.engine.read(rid)['states']['decide']
        restored = self.studio.request('decision',dict(payload,token=fresh['token']))
        self.assertEqual(restored['draft'],draft)
        self.assertEqual(restored['draftVersion'],saved['draftVersion'])
        self.assertEqual(restored['digest'],view['digest'])
        self.assertEqual(len(self.calls),1)

    def test_read_and_preview_never_choose_a_pending_checkpoint(self):
        import retention
        rid = self.engine.create(examples.compare(),{'left':'One','right':'Two'},[])
        held = self.engine.advance(rid)
        node = held['states']['settings']
        data = dict(id=rid,node='settings',token=node['token'],candidate=graph.digest(node['candidate']),
                    raw=dict(includeTitle=False,width='0.0'))
        lock = self.engine._path(rid).with_suffix('.lock')
        request = held['events'][0]['request']
        observed = bytes.fromhex(graph.digest(held))
        retention._write(lock,request,observed,bytes(32))
        def evidence():
            return {p.name:(p.stat().st_ino,p.read_bytes()) for p in lock.parent.iterdir()}
        before = evidence()
        self.studio.request('decision',data)
        self.studio.request('preview-answers',data)
        self.assertEqual(evidence(),before)
        self.engine.action(rid,'pause')
        self.assertFalse(retention._head(lock,request)[1])

    def test_checked_preview_preserves_exact_number_and_rejects_edits(self):
        g = examples.compare()
        rid = self.engine.create(g,{'left':'One','right':'Two'},[])
        state = self.engine.advance(rid)['states']['settings']
        raw = dict(includeTitle=False,width='0.0')
        data = dict(id=rid,node='settings',token=state['token'],candidate=graph.digest(state['candidate']),raw=raw)
        preview = self.studio.request('preview-answers',data)
        self.assertIs(preview['answers']['includeTitle'],False)
        self.assertIs(type(preview['answers']['width']),float)
        action = dict(data,command='respond',answerDigest=preview['digest'])
        for invalid in ('1','-','1e309','NaN','00','false'):
            with self.assertRaises(ValueError):
                self.studio.request('action',dict(action,raw=dict(raw,width=invalid)))
        self.studio.request('action',action)
        value = self.engine.read(rid)['states']['settings']['output']
        self.assertEqual(graph.digest(value),preview['digest'])

    def test_parallel_runs_and_cancel(self):
        r1,*_=self.wait()
        r2,*_=self.wait()
        inbox=self.studio.request('inbox',{})['items']
        self.assertEqual([x['id'] for x in inbox],[r1,r1,r2,r2])
        self.engine.action(r1,'cancel')
        self.assertEqual({x['id'] for x in self.studio.request('inbox',{})['items']},{r2})

    def test_repeated_sources_bounded_before_render(self):
        f = form()
        f['fields'] = [question('pick'+str(i)) for i in range(24)]
        gates.prepare(f,{'left':'sample','right':'small'})
        with self.assertRaisesRegex(ValueError,'Repeated input'):
            gates.prepare(f,{'left':'x'*1_000_000,'right':'small'})

    def test_minimum_canvas_size_before_design_turn(self):
        node = workflow('adaptive')['nodes'][2]
        with self.assertRaisesRegex(ValueError,'exceeds 2 MB'):
            gates.request(node,{'left':'x'*1_999_950,'right':'right'})

    def test_reject_unsafe_input_before_design_turn(self):
        g=workflow('adaptive')
        g['nodes'][1]['out']=g['edges'][1]['type']='number'
        rid=self.engine.create(g,{'left':'Example','right':9007199254740992},['inference'])
        state=self.engine.advance(rid)
        self.assertEqual(state['states']['decide']['status'],'failed')
        self.assertFalse(self.calls)

    def test_untrusted_view_holds(self):
        with self.assertRaisesRegex(ValueError,'grant'):
            self.engine.create(workflow('guided'),{'left':'First','right':'Second'},[])
        self.engine.invoke=lambda *a,**k: (dict(designed(),script='eval()'),{'synthetic':True})
        key=self.engine.create(workflow('guided'),{'left':'First','right':'Second'},['inference'])
        result=self.engine.advance(key)
        self.assertEqual(result['status'],'uncertain')
        self.assertEqual(result['states']['approve']['status'],'waiting')
        self.assertNotIn('candidate',result['states']['decide'])

    def test_pointers_and_dynamic_options(self):
        self.assertEqual(gates.resolve({'p':['first','second']},'/p/1'),'second')
        for ref in ('/p/-1','/p/01','/p/~9','/p/2'):
            with self.assertRaises(ValueError):
                gates.resolve({'p':['first','second']},ref)
        bad = workflow()
        bad['nodes'][2]['config']['form']['fields'][0]['options'][0]['source']='/absent'
        with self.assertRaises(ValueError):
            graph.validate(bad)


if __name__ == '__main__':
    unittest.main()
