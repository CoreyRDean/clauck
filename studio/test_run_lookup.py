"""Offline selection tests. Each simulated operator decision belongs to one local run."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import engine
import examples
from examples import node, cycle
import graph
import run_lookup


class Lookup(unittest.TestCase):
    key = 'review/approve'
    value = 'FRI-204'
    text = 'Seed swap has moved to Room 7. Starts at 10 am.'

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        invoke = Mock(side_effect=AssertionError('No provider expected'))
        self.addCleanup(invoke.assert_not_called)
        self.host = app.Studio(Path(home.name), invoke)
        self.addCleanup(self.host.stop)
        self.e = self.host.engine

    def submit(self, g, inputs, decision='approve', key=None):
        rid = self.e.create(g, inputs, [])
        r = self.e.advance(rid)
        if decision:
            gate = key or self.key
            self.e.action(rid, decision, gate, r['states'][gate]['token'], expected=r['events'][-1]['seq'])
            r = self.e.advance(rid)
        return r

    def weekly(self, room='7', decision='approve', booking=None):
        return self.submit(examples.weekly_notice(), dict(booking=booking or self.value,
                           original=' ' + room + ' ', draft=room), decision)

    def search(self, **extra):
        data = {'value': self.value, **extra}
        return self.host.request('find-input', data, local_log=True)

    def select(self, row, **extra):
        return self.search(**{'checkpoint': row['checkpoint'], 'id': row['id'], **extra})

    def files(self):
        return {p.name: p.read_bytes() for p in self.host.runs.iterdir() if p.is_file()}

    def test_return_to_exact_result_after_restart(self):
        old = self.weekly('4', 'reject')
        target = self.weekly()
        pending = self.weekly('7', None)
        other = self.weekly('9', booking='SAT-101')
        self.host.stop()
        self.host = app.Studio(self.host.home, Mock(side_effect=AssertionError('No provider expected')))
        self.addCleanup(self.host.stop)
        before = self.files()
        matches = {row['id']: row for row in self.search()['matches']}
        self.assertEqual(set(matches), {old['id'], target['id'], pending['id']})
        self.assertNotIn(other['id'], matches)
        approved = matches[target['id']]
        self.assertEqual(self.select(approved)['text'], self.text)
        def read(r, local=True, display=True):
            return self.host.request('read', dict(id=r['id'], display=display), local_log=local)
        for row in old, pending:
            self.assertFalse(matches[row['id']]['approval'])
            self.assertNotIn('resultApprovals', read(row))
        self.assertNotIn('resultApprovals', read(target, local=False))
        self.assertNotIn('resultApprovals', read(target, display=False))
        view = read(target)
        proof, = view['resultApprovals']
        output, = view['finalOutputs']
        self.assertEqual(proof['output'], output['node'])
        self.assertEqual(proof['outputVersion'], view['states'][output['node']]['version'])
        self.assertEqual(view['states'][proof['output']]['output'], self.text)
        self.assertNotIn(self.text, str(proof))
        for key in ('seq', 'node', 'version', 'field'):
            self.assertEqual(proof[key], approved['approval'][key])
        self.assertEqual(self.files(), before)

    def test_result_has_no_approval_without_current_unambiguous_proof(self):
        r = self.weekly()
        import run_outputs
        r['finalOutputs'] = run_outputs.index(r)
        proof, = run_lookup.result_approvals(r)
        for change in ('missing', 'foreign', 'duplicate', 'stale', 'modified', 'checkpoint', 'baseline', 'mixed'):
            with self.subTest(change=change):
                bad = deepcopy(r)
                event = bad['events'][proof['seq'] - 1]
                if change == 'missing':
                    event['event'] = 'answer'
                if change == 'foreign':
                    event['actor'] = 'another operator'
                if change == 'duplicate':
                    bad['events'].append(event)
                if change == 'stale':
                    bad['states'][proof['node']]['version'] = 'a' * 64
                if change == 'modified':
                    bad['states'][proof['output']]['output'] = self.text + ' '
                if change == 'checkpoint':
                    bad['needsRecovery'] = True
                if change == 'baseline':
                    bad['needsBaseline'] = 'untracked'
                if change == 'mixed':
                    bad['finalOutputs'].append(bad['finalOutputs'][0])
                self.assertEqual(run_lookup.result_approvals(bad), [])

    def test_one_approval_two_other_decisions(self):
        rejected = self.weekly('4', 'reject')
        pending = self.weekly('5', None)
        approved = self.weekly()
        self.weekly(booking='SAT-101')
        before = self.files()
        with patch.object(graph, 'compute', side_effect=AssertionError('Do not rerun')):
            summary = self.search()
            self.assertFalse(summary['incomplete'])
            rows = {m['id']: m for m in summary['matches']}
            self.assertEqual(set(rows), {r['id'] for r in [rejected, pending, approved]})
            self.assertNotIn(self.text, str(summary))
            for r in rejected, pending:
                self.assertIsNone(rows[r['id']]['approval'])
                with self.assertRaises(ValueError):
                    self.select(rows[r['id']])
            found = rows[approved['id']]
            self.assertEqual(found['inputs'], ['Booking ID'])
            self.assertFalse(found['exception'])
            result = self.select(found)
            self.assertEqual(result.pop('text'), self.text)
            self.assertEqual(result, found['approval'])
            self.assertEqual(result['node'], self.key)
            self.assertEqual(result['field'], 'notice')
            self.assertEqual(result['version'], approved['states'][self.key]['version'])
            self.assertEqual(approved['events'][result['seq'] - 1]['event'], 'approve')
        self.assertEqual(self.files(), before)

    def test_collision_never_picks_a_winner_even_for_matching_text(self):
        runs = [self.weekly(room) for room in ['4', '7', '7']]
        matches = self.search()['matches']
        self.assertEqual(len(matches), 3)
        expected = {r['id']: r['states']['review']['output'] for r in runs}
        self.assertEqual({m['id']: self.select(m)['text'] for m in matches}, expected)
        self.assertEqual(len({m['approval']['version'] for m in matches}), 3)
        for changes in [dict(value='other'), dict(checkpoint=''), dict(checkpoint=matches[1]['checkpoint']),
                        dict(id='../outside'), dict(id=matches[1]['id'])]:
            with self.assertRaisesRegex(ValueError, 'Search again'):
                self.select(matches[0], **changes)

    def test_exact_no_trimming_casefolding_or_substring(self):
        self.weekly()
        for v in ['FRI', 'fri-204', ' FRI-204', 'FRI-204 ', 'FRI-204\n', '7. Starts', self.text]:
            self.assertEqual(self.search(value=v), {'matches': [], 'incomplete': False})
        self.assertEqual(self.search(value=' 7 ')['matches'][0]['inputs'], ['Room on the booking'])
        special = '春の会\n👩🏽‍🌾 <seven>  '
        self.weekly(booking=special)
        self.assertEqual(self.search(value=special)['matches'][0]['inputs'], ['Booking ID'])

    def test_local_only_exact_request_shape(self):
        for d in [{'value': self.value}, {'local_log': True, 'value': self.value}]:
            with self.assertRaises(ValueError):
                self.host.request('find-input', d)
        for d in [{'value': ''}, {'value': 1}, {'value': []}, {'value': '  '},
                  {'value': 'x' * (graph.LIMIT + 1)}, {'checkpoint': ''}, {'id': ''}, {'auto': True}]:
            with self.assertRaises(ValueError):
                self.search(**d)

    def test_booked_room_and_proposed_room_are_required_and_compared(self):
        g = examples.weekly_notice()
        self.assertEqual(graph.effects(g), [])
        for which in ['booking', 'draft', 'original']:
            inputs = dict(booking=self.value, original='4', draft='4')
            del inputs[which]
            with self.assertRaises(ValueError):
                self.e.create(g, inputs, [])
            with self.assertRaises(ValueError):
                self.e.create(g, {**inputs, which: ' '}, [])
        r = self.submit(g, dict(booking=self.value, original='4', draft='7'), None)
        self.assertEqual(r['status'], 'failed')
        self.assertNotIn('token', r['states'][self.key])
        waiting = self.weekly('4', None)
        self.assertEqual(waiting['status'], 'waiting')
        self.assertEqual(waiting['states'][self.key]['candidate']['booking'], self.value)
        self.assertTrue(all(not m['approval'] for m in self.search()['matches']))

    def test_only_direct_or_verbatim_handoffs_count(self):
        for op in [None, 'identity', 'upper']:
            steps = [node('source', 'Name', 'input', 0),
                     node('accept', 'Check the spelling', 'human', 1, prompt='Accept this?')]
            wires = [('source', 'accept')]
            if op:
                steps.append(node('copy', 'Copy', 'script', 2, op=op, arg=''))
                wires.append(('accept', 'copy'))
            r = self.submit(cycle('Copy a name', steps, wires), {'source': self.value}, key='accept')
            row = next(m for m in self.search()['matches'] if m['id'] == r['id'])
            if op == 'upper':  # Even this identical output was recomputed after the decision.
                self.assertIsNone(row['approval'])
            else:
                self.assertIsNone(row['approval']['field'])
                self.assertEqual(self.select(row)['text'], self.value)

    def test_disconnected_match_cannot_label_an_unrelated_result(self):
        g = cycle('Other input', [node('name', 'Name', 'input', 0),
            node('other', 'Other', 'input', 0, 300),
            node('accept', 'Accept name', 'human', 1, prompt='Approve?')], [('name', 'accept')])
        self.submit(g, dict(name='One', other=self.value), key='accept')
        self.assertIsNone(self.search()['matches'][0]['approval'])
        self.assertTrue(self.search(value='One')['matches'][0]['approval'])

    def test_unreadable_changed_and_missing_are_never_clean_misses(self):
        r = self.weekly()
        m = self.search()['matches'][0]
        path = self.host.runs / (r['id'] + '.json')
        with engine._lock(path.with_suffix('.lock')):
            self.assertEqual(self.search(), {'matches': [], 'incomplete': True})
            with self.assertRaises(ValueError):
                self.select(m)
        raw = path.read_bytes()
        for bad in [b'{}', raw[:-3], b'x' * 8000001]:
            path.write_bytes(bad)
            self.assertEqual(self.search(), {'matches': [], 'incomplete': True})
            with self.assertRaises(ValueError):
                self.select(m)
            self.assertEqual(path.read_bytes(), bad)
        path.unlink()
        self.assertEqual(self.search(), {'matches': [], 'incomplete': True})
        path.write_bytes(raw)
        self.assertEqual(self.select(m)['text'], self.text)
        (self.host.runs / ('e' * 32 + '.json')).symlink_to(path)
        self.assertEqual(self.search(), {'matches': [m], 'incomplete': True})

    def test_approval_needs_actual_local_event_version_and_history(self):
        original = self.weekly()
        for k, value in [('actor', 'unknown'), ('event', 'respond'), ('graph', 'future'),
                         ('node', 'review'), ('version', 'stale'), ('seq', 1)]:
            r = deepcopy(original)
            event = next(e for e in r['events'] if e['event'] == 'approve')
            event[k] = value
            self.assertIsNone(run_lookup._approval(r, {'booking'}))
        r = deepcopy(original)
        r['states'][self.key]['versions'] = {}
        with self.assertRaises(ValueError):
            run_lookup._approval(r, {'booking'})
        r = deepcopy(original)
        r['events'].append(dict(r['events'][-1], event='review-exception'))
        with patch.object(run_lookup.rerun_node, '_snapshot', return_value=(r, 'test')):
            self.assertTrue(self.search()['matches'][0]['exception'])

    child = '8' * 32

    def form(self, run, **changes):
        display = self.host.request('read', dict(id=run['id'], display=True), local_log=True)
        self.assertTrue(display['correctInputs'])
        return dict(id=run['id'], changes=changes, checkpoint=display['forkCheckpoint'])

    def edit(self, data, save=False):
        return self.host.request('fork-stage' if save else 'fork-preview', data, local_log=True)

    def correct(self, run, **changes):
        args = self.form(run, **changes)
        plan = self.edit(args)
        req = dict(args, occurrence=self.child, preview=plan['preview'])
        self.assertEqual(self.edit(req, True), dict(id=self.child, created=True))
        return plan, req

    def test_correct_one_record_approve_exact_copy_after_restart(self):
        prior = self.weekly()
        before = self.files()
        key = self.key
        with patch.object(graph, 'compute', side_effect=AssertionError('Preview cannot run the job')):
            plan, submit = self.correct(prior, original='4', draft='4')
            self.assertEqual(plan['unchanged'], ['booking'])
            self.assertEqual(plan['decisions'], [key])
            self.assertEqual(plan['changed'][0], dict(key='original', label='Room on the booking',
                                                     before=' 7 ', after='4'))
            self.assertEqual(plan['recorded'][0]['version'], prior['states']['booking']['version'])
            self.assertEqual(self.e.peek(self.child)['status'], 'ready')
            linked = self.host.request('read', dict(id=self.child, display=True), local_log=True)
            self.assertEqual(linked['forkParent']['changed'], ['original', 'draft'])
            self.assertEqual(linked['forkParent']['preview'], plan['preview'])
            self.assertNotIn('correctInputs', linked)
            self.assertNotIn('forkParent', self.host.request('read', dict(id=self.child,display=True)))
            self.assertEqual(linked['graph']['packages'], prior['graph']['packages'])
            self.assertFalse(linked['grants'])
        pending = self.e.advance(self.child)
        self.assertEqual(pending['status'], 'waiting')
        self.assertEqual(pending['states'][key]['candidate']['notice'], self.text.replace('7', '4'))
        self.assertEqual(pending['states']['review/copy']['attempts'], 0)
        with self.assertRaisesRegex(ValueError, 'stale gate token'):
            self.e.action(self.child, 'approve', key, prior['states'][key]['version'])
        rows = {m['id']:m for m in self.search()['matches']}
        self.assertIsNone(rows[self.child]['approval'])
        self.assertNotIn('correction', rows[prior['id']])
        self.assertEqual(rows[self.child]['correction'], dict(id=prior['id'], changed=['original','draft'],
                                                            labels=['Room on the booking','Proposed room']))
        new = engine.Engine(self.e.root, self.host.engine.invoke)
        new.action(self.child, 'approve', key, pending['states'][key]['token'])
        done = new.advance(self.child)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(self.edit(submit, True), dict(id=self.child,created=False))
        self.assertEqual(graph.digest(new.peek(self.child)), graph.digest(done))
        self.assertFalse(self.search()['incomplete'])
        rows = {m['id']:m for m in self.search()['matches']}
        self.assertEqual(self.select(rows[prior['id']])['text'], self.text)
        self.assertEqual(self.select(rows[self.child])['text'], self.text.replace('7', '4'))
        self.assertEqual({k:v for k,v in self.files().items() if k in before}, before)

    def test_one_wrong_entry_fails_at_the_existing_check(self):
        prior = self.weekly()
        preview, _ = self.correct(prior, draft='4')
        self.assertEqual({x['source'] for x in preview['recorded']}, {'booking','room'})
        self.assertNotIn('original', preview['rerun'])
        done = self.e.advance(self.child)
        self.assertEqual(done['states']['match']['status'], 'failed')
        self.assertEqual(done['states'][self.key]['attempts'], 0)
        self.assertNotIn('original', done['states'])
        self.assertIsNone(next(m for m in self.search()['matches'] if m['id']==self.child)['approval'])

    def test_selective_correction_removes_optional_premise_and_keeps_independent_approval(self):
        g = cycle('Prompt and caption', [
            node('ask','Goal','input',0,required=True),
            node('extra','Constraint','input',0,300),
            node('caption','Caption','input',0,500),
            node('text','Prompt','script',1,op='template',arg='Write {ask}. {extra}'),
            node('accept','Accept prompt','human',2,prompt='Use this prompt?'),
            node('other','Keep caption','human',1,500,prompt='Keep the caption?')
        ], [('ask','text'),('extra','text'),('text','accept'),('caption','other')])
        rid = self.e.create(g,dict(ask='a notice',extra='Use a rhyme.',caption='Friday'),[])
        old = self.e.advance(rid)
        old_token = None
        for _ in range(2):
            k = next(k for k,s in old['states'].items() if s['status']=='waiting')
            if k == 'accept':
                old_token = old['states'][k]['token']
            self.e.action(rid,'approve',k,old['states'][k]['token'])
            old = self.e.advance(rid)
        self.assertEqual(old['status'],'completed')
        preview, _ = self.correct(old,ask='a reminder',extra='')
        self.assertEqual(preview['keptDecisions'], ['other'])
        self.assertEqual(preview['decisions'], ['accept'])
        run = self.e.advance(self.child)
        self.assertEqual(set(run['states']), {'ask','extra','text','accept'})
        self.assertEqual(run['states']['accept']['candidate'],'Write a reminder. ')
        self.assertTrue(old_token)
        with self.assertRaisesRegex(ValueError, 'stale gate token'):
            self.e.action(self.child,'approve','accept',old_token)
        self.assertEqual(self.e.peek(rid), old)

    def test_stale_or_forged_correction_writes_nothing(self):
        old = self.weekly()
        req = self.form(old, draft='4')
        preview = self.edit(req)
        save = dict(req, preview=preview['preview'], occurrence=self.child)
        before = self.files()
        with self.assertRaisesRegex(ValueError,'inspector'):
            self.host.request('fork-stage',save)
        for bad in [dict(changes=c) for c in ({}, None, ['draft'], {'draft':'7'}, {'draft':None},
                    {'draft':' '}, {'draft':'5'}, {'room':'4'}, {'review/approve':'ok'})] + [
                dict(template=None),dict(node='@inputs'),dict(grants=[]),dict(checkpoint='0'*64),
                dict(preview='0'*64),dict(occurrence=old['id'])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.edit(dict(save,**bad),True)
        self.assertEqual(self.files(),before)

    def test_corrected_lookup_requires_verified_local_link(self):
        old = self.weekly()
        _, request = self.correct(old, draft='4',original='4')
        run = self.e.advance(self.child)
        self.e.action(self.child,'approve',self.key,run['states'][self.key]['token'])
        self.e.advance(self.child)
        row = next(m for m in self.search()['matches'] if m['id']==self.child)
        self.assertEqual(self.select(row)['text'],self.text.replace('7','4'))
        link = self.e._path(self.child).with_suffix('.fork')
        self.assertNotIn(self.value.encode(),link.read_bytes())
        self.assertNotIn(b'original',link.read_bytes())
        good = link.read_bytes()
        link.write_bytes(graph.encode([self.child,old['id'],'@inputs','f'*64]))
        self.assertTrue(self.search()['incomplete'])
        with self.assertRaises(ValueError):
            self.select(row)
        link.write_bytes(good)
        self.e._path(old['id']).rename(self.e.root/'absent')
        with self.assertRaises(ValueError):
            self.select(row)
        with self.assertRaises(ValueError):
            self.edit(request,True)
        self.assertTrue(self.search()['incomplete'])
        view = self.host.request('read',dict(id=self.child,display=True),local_log=True)
        self.assertIn('forkWarning', view)
        self.assertNotIn('forkParent', view)

    def test_rejection_then_approval_one_lookup_and_two_competing_corrections(self):
        old = self.weekly('4', 'reject')
        preserved = self.files()
        plan, _ = self.correct(old, original='7', draft='7')
        self.assertEqual(plan['stopped'], [self.key])
        child = self.child
        pending = self.e.advance(child)
        self.e.action(child,'approve',self.key,pending['states'][self.key]['token'])
        first = self.e.advance(child)
        other = self.weekly('7', None)
        self.weekly('9', booking='SAT-105')
        self.assertEqual(first['states'][self.key]['output'], other['states'][self.key]['candidate'])
        rows = {r['id']:r for r in self.search()['matches']}
        self.assertEqual(set(rows), {old['id'], child, other['id']})
        self.assertEqual([k for k,r in rows.items() if r['approval']], [child])
        self.assertEqual(rows[child]['correction']['id'], old['id'])
        self.assertEqual(self.select(rows[child])['text'], self.text)
        self.child = '9'*32
        self.correct(old, original='9', draft='9')
        newer = self.e.advance(self.child)
        self.e.action(self.child,'approve',self.key,newer['states'][self.key]['token'])
        self.e.advance(self.child)
        matches = self.search()['matches']
        corrections = {r['id']:self.select(r)['text'] for r in matches if r['approval']
                       and r['correction']['id'] == old['id']}
        self.assertEqual(corrections, {child:self.text, self.child:self.text.replace('7','9')})
        self.assertEqual(self.e.peek(other['id']),other)
        self.assertEqual(self.e.peek(child),first)
        self.assertEqual({k:v for k,v in self.files().items() if k in preserved},preserved)

    def test_mismatch_requires_an_edit_that_reaches_the_failed_comparison(self):
        old = self.submit(examples.weekly_notice(), dict(booking=self.value, original='7', draft='4'), None)
        before = self.files()
        with self.assertRaisesRegex(ValueError, 'reaches the stopped step'):
            self.edit(self.form(old,booking='FRI-205'))
        self.assertEqual(before, self.files())
        plan, _ = self.correct(old, draft='7')
        self.assertEqual(plan['stopped'], ['match'])
        self.assertEqual(plan['decisions'], [self.key])
        run = self.e.advance(self.child)
        self.assertEqual(run['states']['match']['status'], 'completed')
        self.assertEqual(run['states'][self.key]['candidate']['notice'], self.text)
        self.assertEqual(run['status'], 'waiting')
        self.assertEqual(self.e.peek(old['id']), old)

    def test_uncertain_history_changed_original_and_missing_evidence_do_not_offer_correction(self):
        from rerun_node import correctable
        old = self.weekly('4', 'reject')
        self.assertTrue(correctable(old))
        for extra in (dict(grants=['inference']),dict(status='uncertain'),dict(reference={}),
                      dict(needsRecovery=True),dict(callHold={}),dict(needsBaseline=True)):
            self.assertFalse(correctable(dict(old, **extra)))
        for modify in [
            lambda r:r['states'][self.key].update(candidate={'notice':'changed'}),
            lambda r:r['states'][self.key].update(retries=1),
            lambda r:r['states']['review/copy'].update(attempts=1),
            lambda r:r['events'][-1].update(actor='stranger'),
            lambda r:r['events'][-1].update(status='uncertain'),
            lambda r:r['states']['notice'].update(output='other notice'),
        ]:
            sample = deepcopy(old)
            modify(sample)
            self.assertFalse(correctable(sample))
        failed = self.submit(examples.weekly_notice(),dict(booking=self.value,original='4',draft='7'),None)
        self.assertTrue(correctable(failed))
        failed['events'][-2]['provenance'] = {'attempted':True}
        self.assertFalse(correctable(failed))

    def test_keep_required_input_and_handoff_without_inherited_approval(self):
        old = self.weekly()
        req = self.form(old, booking='FRI-205')
        with self.assertRaisesRegex(ValueError,'top-level'):
            self.edit(dict(id=old['id'], node='@inputs', template=None,checkpoint=req['checkpoint']))
        plan, _ = self.correct(old,booking='FRI-205')
        self.assertEqual([r['source'] for r in plan['recorded']], ['notice'])
        first = self.e.advance(self.child)
        self.assertEqual(first['states'][self.key]['candidate'], dict(booking='FRI-205', notice=self.text))
        self.assertEqual(first['status'], 'waiting')
        self.assertEqual(first['graph']['packages'],old['graph']['packages'])
        self.assertTrue(graph.input_nodes(first['graph'])['booking']['config']['required'])
        self.assertFalse(self.search(value='FRI-205')['matches'][0]['approval'])
        self.assertEqual([m['id'] for m in self.search()['matches']], [old['id']])

    def test_partial_child_is_never_replayed_as_a_whole(self):
        nested = cycle('Two independent readers', [
            node('a','First','input',0),node('b','Second','input',0,300),
            node('approve','Second only','human',1,300,prompt='Confirm the second?'),
            node('together','Both','script',2,op='join',arg=' ')
        ],[('b','approve'),('a','together'),('approve','together')])
        parent = cycle('Two sources',[
            node('one','One','input',0),node('two','Two','input',0,300),
            node('pair','Both','cycle',1,pin=graph.digest(nested))
        ],[('one','pair','a'),('two','pair','b')],[nested])
        old = self.submit(parent,dict(one='First',two='Second'),key='pair/approve')
        with self.assertRaisesRegex(ValueError,'Part of a nested Cycle'):
            self.edit(self.form(old,one='Altered'))
        plan, _ = self.correct(old,one='New',two='Also new')
        self.assertEqual(plan['decisions'], ['pair/approve'])
        self.assertEqual(self.e.advance(self.child)['status'], 'waiting')


    def test_interruption_before_creation_reuses_only_the_prepared_correction(self):
        old = self.weekly('4', 'reject')
        req = self.form(old, original='7', draft='7')
        preview = self.edit(req)
        save = dict(req, occurrence=self.child, preview=preview['preview'])
        with patch.object(self.e, 'create_once', side_effect=OSError('synthetic interruption')):
            with self.assertRaises(OSError):
                self.edit(save, True)
        path = self.e._path(self.child)
        self.assertFalse(path.exists())
        self.assertTrue(path.with_suffix('.fork').exists())
        other = self.form(old, original='8', draft='8')
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            self.edit(dict(other, occurrence=self.child, preview=self.edit(other)['preview']), True)
        self.assertEqual(self.edit(save, True), dict(id=self.child, created=True))
        self.assertEqual(self.edit(save, True), dict(id=self.child, created=False))
        self.assertEqual(self.e.peek(self.child)['status'], 'ready')
        self.assertEqual(self.e.peek(old['id']), old)


if __name__ == '__main__':
    unittest.main()
