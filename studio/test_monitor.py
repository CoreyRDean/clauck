"""Run inspection never dispatches, clears uncertainty, or guesses a value."""
from concurrent.futures import ThreadPoolExecutor
import copy
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import app
import consumers
import engine
import examples
import graph
import inspection
import retention


def draft():
    n = examples.node
    return examples.cycle('Test draft', [
        n('text','Input','input',0),
        n('draft','Draft','agent',1,out='object',prompt='Draft',fields=['answer']),
        n('verify','Check','review',2,out='object',target='draft',criteria=['Accurate','Exact'])
    ], [('text','draft','raw'), ('draft','verify')])


class Monitor(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []

        def model(prompt, schema, cancel):
            self.calls.append(prompt)
            if 'pass' in schema['properties']:
                return {'pass':True, 'feedback':'Matches', 'evidence':'Blue'}, {'simulated':True}
            return {'answer':'Blue'}, {'simulated':True}

        self.service = app.Studio(Path(folder.name), model)
        self.addCleanup(self.service.stop)
        self.e = self.service.engine
        self.g = examples.library()[0]

    def hashes(self):
        return {f.name:(f.stat().st_ino, f.read_bytes()) for f in self.e.root.iterdir()}

    def read(self, rid):
        return self.service.request('read', {'id':rid,'display':True})

    def test_during_call_and_recovery_requires_observed_digest(self):
        started, finish = threading.Event(), threading.Event()

        def interrupt(prompt, schema, cancel):
            started.set()
            if not finish.wait(10):
                raise AssertionError('Test never released worker')
            raise SystemExit('Simulated interruption')

        self.e.invoke = interrupt
        key = self.e.create(draft(), {'text':'Blue'}, ['inference'], call_limit=3)
        with ThreadPoolExecutor(1) as pool:
            task = pool.submit(self.e.advance, key)
            try:
                self.assertTrue(started.wait(6))
                before = self.hashes()
                view = self.read(key)
                self.assertEqual(view['status'],'running')
                self.assertNotIn('needsRecovery',view)
                self.assertEqual(self.service.request('read',dict(id=key,display=True,since=view['frame'])),
                                 dict(unchanged=True,frame=view['frame']))
                self.assertTrue(view['trace']['text']['supplied'])
                port = view['trace']['draft']['ports'][0]
                self.assertEqual((port['source'],port['port'],port['use']),('text','raw','used'))
                self.assertEqual(view['states'][port['source']]['output'],'Blue')
                self.assertEqual(view['trace']['verify']['eligible'],'blocked')
                self.assertEqual(self.service.bootstrap()['runs'][0]['active'], 1)
                with self.assertRaisesRegex(ValueError,'active'):
                    self.e.recover(key,graph.digest(self.e.peek(key)))
                self.assertEqual(before,self.hashes())
                self.e.action(key,'pause')
                with self.assertRaisesRegex(ValueError,'finish pausing'):
                    self.service.request('action',dict(command='step',id=key))
            finally:
                finish.set()
            with self.assertRaises(SystemExit):
                task.result()
        before = self.hashes()
        view = self.service.request('read',dict(id=key,display=True,since=view['frame']))
        self.assertEqual(view['needsRecovery'],graph.digest(self.e.peek(key)))
        inbox = self.service.request('inbox',{})
        self.assertTrue(inbox['runs'][0]['recovery'])
        self.assertNotIn('Blue',str(inbox))
        with self.assertRaisesRegex(ValueError,'changed'):
            self.e.recover(key,'0'*64)
        self.assertEqual(before,self.hashes())
        req = {'id':key,'checkpoint':view['needsRecovery']}
        self.service.request('recover',req)
        with self.assertRaises(ValueError):
            self.service.request('recover',req)
        fresh = self.read(key)
        self.assertEqual(fresh['status'],'paused')
        self.assertEqual(fresh['states']['draft']['status'],'uncertain')
        self.e.action(key,'resume')
        self.assertEqual(self.e.peek(key)['status'],'uncertain')
        self.assertEqual(fresh['callBudget']['used'],1)
        self.assertEqual(self.calls,[])
        self.assertTrue(any(x['event']=='interrupted' for x in fresh['events']))

    def test_old_snapshot_and_unsettled_marker_are_not_modified(self):
        rid = self.e.create(self.g, {'title':'hello'}, [])
        file = self.e._path(rid)
        lock = file.with_suffix('.lock')
        run = self.e.peek(rid)
        def crash():
            raise OSError('Interrupted commit')

        with self.assertRaises(OSError):
            retention.commit(lock, engine._binding(run), '1'*64, crash)
        before = self.hashes()
        self.read(rid)
        self.service.bootstrap()
        self.assertEqual(before,self.hashes())
        self.e.read(rid)
        self.assertNotEqual(before,self.hashes())
        self.assertEqual(len(self.service.request('inbox',{})['runs']),1)
        lock.unlink()
        self.assertEqual(len(self.service.request('inbox',{})['runs']),0)
        with self.assertRaisesRegex(ValueError,'lock'):
            self.read(rid)
        file.with_suffix('.head').unlink()
        before = self.hashes()
        self.assertTrue(self.read(rid)['needsBaseline'])
        self.assertTrue(self.service.bootstrap()['runs'][0]['baseline'])
        self.assertEqual(before,self.hashes())

    def test_script_step_conditions_and_nested_outputs(self):
        key = self.e.create(self.g, {'title':'  Blue  '}, [])
        self.e.advance(key,True)
        a = self.read(key)
        self.assertEqual(a['status'],'paused')
        self.assertEqual(a['trace']['clean/source']['ports'][0]['use'],'next')
        seq = a['events'][-1]['seq']
        with self.assertRaisesRegex(ValueError,'checkpoint changed'):
            self.service.request('action',dict(command='step',id=key,expected=seq-1))
        self.e.action(key,'resume',expected=seq)
        self.e.advance(key)
        view = self.read(key)
        self.assertEqual(view['states']['clean/trim']['output'],'Blue')
        self.assertEqual(view['trace']['card']['ports'][0]['use'],'used')
        self.assertTrue(view['trace']['card']['verified'])
        self.assertEqual(view['states']['card']['output'],'BLUE · Source length 4')
        self.assertEqual(view,self.read(key))
        key = self.e.create(examples.library()[1], {'ready':False}, [])
        self.e.advance(key)
        trace = self.read(key)['trace']
        self.assertEqual(trace['gate']['ports'][0]['use'],'inactive')
        self.assertEqual([s['use'] for s in trace['decision']['ports']],['inactive','used'])

    def test_trace_refuses_drift_and_wrong_attempt(self):
        rid = self.e.create(draft(), {'text':'Blue'}, ['inference'])
        self.e.advance(rid)
        state = self.read(rid)
        self.assertEqual(state['trace']['verify']['criteria'],2)
        self.assertEqual([e['passed'] for e in state['events'] if e['event']=='assessed'],[True,True])
        self.assertNotIn('feedback',str(state['events']))
        self.assertNotIn('token',str(state['events']))
        plan = engine._Plan(state['graph'])
        for field,value in (('version','d'*64),('output',{'answer':'newer'}),('attempts',7)):
            altered = copy.deepcopy(state)
            altered['states']['draft'][field] = value
            info = inspection.trace(altered,plan)
            self.assertFalse(info['draft']['verified'])
            self.assertEqual(info['verify']['ports'][0]['use'],'unavailable')
        state['states']['verify']['attempts'] += 1
        self.assertEqual(inspection.trace(state,plan)['verify']['ports'][0]['use'],'unavailable')

    def test_reverse_scan_has_bounds_and_no_recovery_or_file_name_leak(self):
        pin = next(iter(self.g['packages']))
        info = {'graph':self.g,'pin':pin}
        self.service.request('save',{'graph':self.g})
        self.e.create(self.g,{'title':'hidden'},[])
        (self.e.root/'private-name.head').write_text('missing')
        (self.service.library/'other-private-name.json').write_text('invalid')
        before = self.hashes()
        with patch.object(consumers, '_MAX_GRAPHS',1), patch.object(self.e,'read',side_effect=AssertionError):
            result = self.service.request('consumers',info)
            self.assertEqual(result['instances'],1)
            self.assertEqual(len(result['warnings']),2)
            self.assertNotIn('private-name',str(result))
            self.assertNotIn('hidden',str(result))
        for limit in ('_MAX_RUNS','_MAX_RESPONSE','_MAX_BYTES','_MAX_ENTRIES'):
            with self.subTest(limit=limit), patch.object(consumers,limit,0), self.assertRaises(ValueError):
                self.service.request('consumers',info)
        self.assertEqual(self.hashes(),before)
