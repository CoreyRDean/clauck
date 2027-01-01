"""Reviewed local text is a starting value. The new run gets no approval or permissions."""
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

import app
import engine
import examples
from examples import cycle,node
import graph
import rerun_node
import retention


SAMPLE = 'North café\r\n🙂\rCombining e\u0301\n' + 'more text\n' * 1750 + 'final words\r\n'
NEW = 'd'*32


def example(op='identity'):
    return cycle('A small note',[
        node('note','Starting note','input',0),
        node('maker','Prepare the note','script',1,op='identity',arg=''),
        node('sign','Approve these words','human',2,prompt='Approve this exact wording?'),
        node('out','Keep the result','script',3,op=op,arg=''),
    ],[('note','maker'),('maker','sign'),('sign','out')])


def destination():
    return cycle('Compare inputs',[
        node('left','First','input',0),
        node('right','Second','input',0,380),
        node('joined','Combine','script',1,op='join',arg='|')
    ],[('left','joined'),('right','joined')])


class Approved(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.invoke = Mock(side_effect=AssertionError('No model call expected'))
        self.addCleanup(self.invoke.assert_not_called)
        self.open()
        self.run_id = self.finish()
        self.g = destination()
        self.dest = graph.digest(self.g)

    def open(self):
        self.host = app.Studio(self.home,self.invoke)
        self.addCleanup(self.host.stop)
        self.e = self.host.engine

    def finish(self,text=SAMPLE,*,g=None,inputs=None,gate='sign',decision='approve'):
        key = self.e.create(g or example(),inputs or dict(note=text),[],call_limit=0)
        run = self.e.advance(key)
        if decision:
            self.e.action(key,decision,gate,run['states'][gate]['token'],expected=run['events'][-1]['seq'])
            self.e.advance(key)
        return key

    def request(self,**data):
        return self.host.request('approved-text',data,local_log=True)

    def matches(self):
        return {r['id']:r for r in self.request()['matches']}

    def select(self,source=None,target='left',occurrence=NEW):
        key = source or self.run_id
        row = self.matches()[key]
        return self.request(id=key,revision=row['revision'],target=target,
                            digest=self.dest,occurrence=occurrence)

    def payload(self):
        data = self.select()
        return dict(graph=self.g,rawInputs=dict(left=data['text'],right='Keep'),grants=[],
                    occurrence=NEW,approvedText={'left':data['selection']})

    def start(self,payload):
        return self.host.request('start',payload,local_log=True)

    def files(self):
        return {p.name:p.read_bytes() for p in self.e.root.iterdir() if p.is_file()}

    def test_list_metadata_then_choose_complete_version_after_restart(self):
        self.host.stop()
        self.open()
        old = self.files()
        row = self.matches()[self.run_id]
        self.assertEqual(row['bytes'],len(SAMPLE.encode()))
        self.assertNotEqual(row['bytes'],len(SAMPLE))
        self.assertEqual(row['name'],'A small note')
        self.assertEqual(row['decision']['label'],'Approve these words')
        self.assertEqual(row['decision']['node'],'sign')
        self.assertEqual(row['producer']['node'],'maker')
        self.assertEqual(row['sha256'],sha256(SAMPLE.encode()).hexdigest())
        self.assertNotEqual(row['sha256'],graph.digest(SAMPLE))
        self.assertFalse(row['exception'])
        self.assertEqual(row['output'],'out')
        self.assertFalse(self.request()['incomplete'])
        for secret in ('North café','more text','final words','token','grants','inputs','prompt',str(self.home)):
            self.assertNotIn(secret,str(row))
        one = self.select()
        self.assertEqual(one['text'],SAMPLE)
        self.assertEqual(one['record'],row)
        self.assertNotIn('final words',str(one['selection']))
        self.assertEqual(old,self.files())

    def test_verbatim_field_with_two_matching_approvals(self):
        def submit():
            return self.finish(g=examples.weekly_notice(),
                         inputs=dict(booking='private-source-only',original='7',draft='7'),gate='review/approve')
        a,b = submit(),submit()
        rows = self.matches()
        self.assertEqual(rows[a]['sha256'],rows[b]['sha256'])
        self.assertNotEqual(rows[a]['revision'],rows[b]['revision'])
        result = self.select(a)
        self.assertEqual(result['record']['decision']['field'],'notice')
        self.assertEqual(result['text'],'Seed swap has moved to Room 7. Starts at 10 am.')
        self.assertNotIn('private-source-only',str(result))

    def test_input_approval_cannot_cross_formatter_or_sibling(self):
        self.finish('unchanged',g=example('trim'))
        self.finish(decision='reject')
        self.finish(decision=None)
        self.finish(g=destination(),inputs=dict(left='left',right='right'),decision=None)
        self.assertEqual(set(self.matches()),{self.run_id})

    def test_selected_use_is_exact_and_not_reapproved(self):
        req = self.payload()
        source = self.files()
        with patch.object(self.host,'schedule') as schedule:
            self.assertEqual(self.start(req)['id'],NEW)
            schedule.assert_called_once()
        run = self.e.advance(NEW)
        self.assertEqual(run['inputs'],dict(left=SAMPLE,right='Keep'))
        self.assertEqual(run['states']['joined']['output'],SAMPLE+'|Keep')
        self.assertEqual(run['grants'],[])
        self.assertNotIn(NEW,self.matches())
        self.assertNotIn(self.run_id,str(run))
        self.assertEqual(source,{k:v for k,v in self.files().items() if k in source})

    def test_edited_value_loses_link_and_can_start_as_plain_text(self):
        req = self.payload()
        req['rawInputs']['left'] = SAMPLE.replace('North','South')
        self.assertRaises(ValueError,self.start,req)
        self.assertFalse(self.e._path(NEW).exists())
        del req['approvedText']
        with patch.object(self.host,'schedule'):
            self.start(req)
        self.assertEqual(self.e.peek(NEW)['inputs']['left'],req['rawInputs']['left'])

    def test_two_inputs_can_reference_the_same_run_independently(self):
        req = self.payload()
        req['rawInputs']['right'] = SAMPLE
        req['approvedText']['right'] = self.select(target='right')['selection']
        with patch.object(self.host,'schedule'):
            self.start(req)
        self.assertEqual(self.e.peek(NEW)['inputs'],dict(left=SAMPLE,right=SAMPLE))

    def test_retarget_changed_value_or_malformed_selection_is_rejected(self):
        original = self.payload()
        for change in (lambda d:d.update(occurrence='c'*32),
                     lambda d:d['graph'].update(name='Other'),
                     lambda d:d['rawInputs'].update(left=SAMPLE.replace('\r\n','\n')),
                     lambda d:d['approvedText'].update(right=d['approvedText']['left']),
                     lambda d:d['approvedText']['left'].update(revision='0'*64),
                     lambda d:d['approvedText']['left'].update(approval=True),
                     lambda d:d['approvedText']['left'].update(id='../other'),
                     lambda d:d['approvedText'].update(other=d['approvedText']['left']),
                     lambda d:d.update(approvedText={}),lambda d:d.update(approvedText=None),
                     lambda d:d.update(inputs=d.pop('rawInputs'))):
            d=deepcopy(original)
            change(d)
            with self.assertRaises(ValueError):
                self.start(d)
            self.assertFalse(self.e._path(d['occurrence']).exists())

    def test_stale_selection_before_start(self):
        req = self.payload()
        row = self.matches()[self.run_id]
        path = self.e._path(self.run_id)
        path.unlink()
        self.assertTrue(self.request()['incomplete'])
        self.assertRaises(ValueError,self.request,id=row['id'],revision=row['revision'],target='left',
                          digest=self.dest,occurrence=NEW)
        self.assertRaises(ValueError,self.start,req)
        self.assertFalse(self.e._path(NEW).exists())

    def test_source_stamp_detects_a_later_operator_note(self):
        req = self.payload()
        r = self.e.peek(self.run_id)
        path = self.e._path(self.run_id)
        r['events'][-1]['time'] += 3
        engine._save(path,r)
        retention._write(path.with_suffix('.lock'),engine._binding(r),bytes.fromhex(graph.digest(r)))
        self.assertRaises(ValueError,self.start,req)
        self.assertFalse(self.e._path(NEW).exists())

    def test_inflight_checkpoint_link_and_malformed_approval(self):
        missing = self.finish('missing record')
        self.e._path(missing).with_suffix('.head').unlink()
        second = self.finish('linked record')
        os.link(self.e._path(second),self.home/'linked')
        spoof = self.finish('spoof')
        r = self.e.peek(spoof)
        next(e for e in r['events'] if e['event']=='approve')['actor']='author'
        path = self.e._path(spoof)
        engine._save(path,r)
        retention._write(path.with_suffix('.lock'),engine._binding(r),bytes.fromhex(graph.digest(r)))
        with engine._lock(self.e._path(self.run_id).with_suffix('.lock')):
            before = self.files()
            self.assertFalse(self.request()['matches'])
            self.assertTrue(self.request()['incomplete'])
            self.assertEqual(before,self.files())
        self.assertEqual(set(self.matches()),{self.run_id})

    def test_context_never_supplied_by_request(self):
        self.assertRaises(ValueError,self.host.request,'approved-text',{})
        self.assertRaises(ValueError,self.host.request,'approved-text',dict(local_log=True))
        for body in ({'id':self.run_id},{'selection':True},{'target':'x'},{'local_log':True}):
            self.assertRaises(ValueError,self.request,**body)
        self.assertRaises(ValueError,self.host.request,'start',self.payload())
        self.assertFalse(self.e._path(NEW).exists())

    def test_queued_start_rechecks_before_creating_or_calling(self):
        import trial_state
        from test_run_queue import Guard, start
        self.host.stop()
        route = Guard()
        with patch.object(trial_state,'STORE',self.home):
            h = self.host = app.Studio(self.home,route)
            try:
                self.e = h.engine
                h.inbox.begin_notifications()
                data = start(NEW)
                self.dest = graph.digest(data['graph'])
                picked = self.select(target='note')
                del data['inputs']
                data.update(rawInputs={'note':picked['text']},approvedText={'note':picked['selection']})
                with h.turns.turn(probe=True):
                    self.assertTrue(self.start(data)['queued'])
                    self.e._path(self.run_id).with_suffix('.head').unlink()
                with h.changed:
                    self.assertTrue(h.changed.wait_for(lambda:any(r['state']=='attention'
                                    for r in h.turns.rows()),6),h.turns.rows())
                self.assertFalse(self.e._path(NEW).exists())
                self.assertEqual(route.calls,[])
            finally:
                route.release.set()
                h.stop()

    def test_unreadable_ancestry_cannot_substitute_for_the_selected_revision(self):
        data = self.payload()
        link = self.e._path(self.run_id).with_suffix('.fork')
        link.write_bytes(b'incomplete link')
        self.assertTrue(self.request()['incomplete'])
        self.assertNotIn(self.run_id,self.matches())
        self.assertRaises(ValueError,self.start,data)
        self.assertFalse(self.e._path(NEW).exists())

    def test_duplicate_after_lost_reply_never_redispatches(self):
        data = self.payload()
        with patch.object(self.host,'schedule') as dispatch:
            self.start(data)
            self.e._path(self.run_id).unlink()
            self.assertEqual(self.start(data)['id'],NEW)
            dispatch.assert_called_once()

    def test_order_matches_visible_dates_after_restoring_an_older_file(self):
        import time
        newer = self.finish('A later letter')
        path = self.e._path(self.run_id)
        when = time.time() + 120
        os.utime(path,(when,when))
        rows = self.request()['matches']
        self.assertEqual({r['id'] for r in rows},{self.run_id,newer})
        self.assertEqual(rows,sorted(rows,key=lambda r:(r['when'],r['id']),reverse=True))

    def test_failed_audit_does_not_disclose_text(self):
        row = self.matches()[self.run_id]
        with patch('packet.evidence',side_effect=ValueError('unsafe private report')):
            self.assertEqual(row,self.matches()[self.run_id])
            self.assertNotIn('text',row)
            self.assertNotIn(SAMPLE,str(row))
            with self.assertRaisesRegex(ValueError,'verify|changed') as err:
                self.request(id=row['id'],revision=row['revision'],digest=self.dest,
                             occurrence=NEW,target='left')
            self.assertNotIn('private report',str(err.exception))
