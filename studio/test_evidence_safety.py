"""Offline regression checks for per-run evidence decisions. No network or provider."""
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import audit
import engine
import evidence_reader
import evidence_requests as requests
import evidence_scope as scope
import evidence_session
import graph
from examples import cycle, node


def workflow():
    return cycle('Decision', [node('brief', 'Brief', 'input', 0),
        node('decide', 'Decide', 'agent', 1, out='object', fields=['choice'], prompt='Cite the item.')],
        [('brief', 'decide')])


def spec(text, kind='text', ref='', excluded=()):
    return dict(locator=text, kind=kind, depth='deep', required=True, ref=ref, excluded=list(excluded))


class Safety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.calls = []
        self.desk = evidence_session.Desk()
        self.engine = engine.Engine(Path(tmp.name), self.model)
        self.studio = SimpleNamespace(engine=self.engine, stopping=False, selecting=False,
            mutex=threading.Lock(), active=set(), errors={}, inbox=SimpleNamespace(cache={}),
            turns=SimpleNamespace(for_run=lambda _: None))
        self.id = self.engine.create(workflow(), dict(brief='Test'), ['inference'], call_limit=6)

    def model(self, prompt, schema, cancel):
        payload = json.loads(prompt.splitlines()[-1])
        self.calls.append(payload)
        marker = payload['evidencePacket'][0]['citation']
        return dict(choice='Prefer the safer option ' + marker), dict(synthetic=True, tools=False)

    def read(self):
        return self.engine.peek(self.id)

    def desk_call(self, verb, **fields):
        return self.desk.handle(self.studio, dict(verb=verb, id=self.id, **fields))

    def propose(self, purpose='inspect', source=None):
        return self.desk_call('propose', purpose=purpose, target='decide', seq=len(self.read()['events']),
                              source='', spec=source or spec('Evidence excerpt'))

    def open(self):
        return self.desk_call('open', ticket=self.propose()['ticket'], confirmed=True)

    def locate(self, preview):
        return self.desk_call('locate', ticket=preview['ticket'], name='Pasted text', term='', offset=0, size=512)

    def apply(self, preview, stage='checked'):
        return self.desk_call('apply', ticket=preview['ticket'], stage=stage, confirmed=True,
                              claim='Check this' if stage=='checked' else '', reason='Private explanation')

    def other_decision(self):
        self.apply(self.propose('requested', spec('/mock/other.txt', 'file')), 'requested')

    def test_stale_ticket_before_lookup_consumed_without_read(self):
        preview = self.open()
        self.other_decision()
        with patch.object(evidence_reader, 'locate', side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, 'run changed'):
                self.locate(preview)
            with self.assertRaisesRegex(ValueError, 'expired'):
                self.locate(preview)
        self.assertEqual(len(scope.latest(self.read())), 1)
        self.assertFalse(self.calls)

    def test_late_receipt_cannot_rebase_preview(self):
        preview = self.open()
        locate = evidence_reader.locate
        def changed(*args):
            self.other_decision()
            return locate(*args)
        with patch.object(evidence_reader, 'locate', changed):
            with self.assertRaisesRegex(ValueError, 'run changed'):
                self.locate(preview)
        run = self.read()
        self.assertEqual(run['events'][-1]['step'], 'inspected')
        self.assertEqual(scope.holds(run), {'decide'})
        self.assertFalse(self.calls)

    def test_unrelated_decision_before_apply_never_rereads(self):
        preview = self.locate(self.open())
        self.other_decision()
        with patch.object(evidence_reader, 'verify', side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, 'run changed'):
                self.apply(preview)

    def test_no_duplicate_dispatch_after_policy_refusal(self):
        class Blocked(Exception):
            attempted = False
            code = 'service_policy'
        with patch.object(self.engine, 'invoke', side_effect=Blocked()):
            run = self.engine.advance(self.id)
        self.assertEqual(run['states']['decide']['error'], 'service_policy')
        with self.assertRaisesRegex(ValueError, 'provider blocked'):
            self.propose()
        self.assertEqual(self.read(), run)

    def test_operator_amendment_cannot_omit_required_citation(self):
        self.apply(self.locate(self.open()))
        run = self.engine.advance(self.id)
        plan = engine._Plan.for_run(run)
        audit.trace(run, plan)
        self.assertNotIn('Private explanation', json.dumps(self.calls))
        prior = run['states']['decide']
        out = engine.corrected(self.id, 'decide', plan.nodes['decide'], prior, dict(choice='No marker.'), '')
        list(engine._invalidate(run, 'decide', {'decide'}))
        run['states']['decide'] = out
        engine._event(run, 'amend', 'decide', actor='local operator', graph=run['digest'], note='',
                      status=run['status'], previousVersion=prior['version'], version=out['version'],
                      correction=graph.digest(out))
        with self.assertRaisesRegex(ValueError, 'citation'):
            audit.trace(run, plan)

    def test_checked_location_matches_inspected_receipt(self):
        self.apply(self.locate(self.open()))
        run = self.read()
        event = run['events'][-1]
        event['passage']['location'] = 'Uninspected.txt'
        event['binding'] = scope.commitment(run, event)
        with self.assertRaisesRegex(ValueError, 'history'):
            scope.verify(run, engine._Plan.for_run(run))

    def test_late_source_scope_wins_over_earlier_mentions(self):
        for brief in ('Folder /fixture/demo', ' '.join('/fixture/Q%d.txt' % i for i in range(12))):
            k = self.engine.create(workflow(), dict(brief=brief), ['inference'])
            run = self.engine.peek(k)
            plan = engine._Plan.for_run(run)
            answer = 'Use repo /fixture/demo on dev, exclude main'
            known = requests.hints(answer, context=requests.owner(run, plan))['suggestions']
            change = dict(origin=known[0]['origin'], target='decide', stage='requested')
            requests.reserve(run, plan, [change], known=known, after='brief')
            row, = scope.latest(run).values()
            self.assertEqual((row['kind'], row['ref'], row['excluded']), ('repo', 'dev', ['main']))
            self.assertEqual(scope.holds(run), {'decide'})
            self.assertFalse(self.calls)

    def test_same_origin_must_keep_exclusions(self):
        self.apply(self.propose('requested', spec('/mock/demo', 'repo', 'dev', ['main'])), 'requested')
        with patch.object(evidence_reader, 'inventory', side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, 'earlier exclusions'):
                self.propose(source=spec('/mock/demo', 'repo', 'main'))

    def test_launch_reservations_do_not_include_later_requests(self):
        brief = 'Use /mock/scope.txt'
        changes = [dict(origin=requests.origin('/mock/scope.txt'), target='decide', stage='requested')]
        self.id, _ = self.engine.create_once(workflow(), dict(brief=brief), ['inference'], 'c'*32,
                                              source_requests=changes)
        self.other_decision()
        self.assertEqual(requests.launch_requests(self.read()), changes)
        self.assertFalse(self.calls)


    def test_pending_request_can_be_clarified_but_checked_passage_requires_review(self):
        path = '/fixture/demo'
        change = dict(origin=requests.origin(path), target='decide', stage='requested')
        self.id, _ = self.engine.create_once(workflow(), dict(brief='Folder ' + path), ['inference'],
                                              'd'*32, source_requests=[change])
        run = self.read()
        plan = engine._Plan.for_run(run)
        known = requests.hints('Use repo ' + path + ' on dev, exclude main',
                               context=requests.owner(run, plan))['suggestions']
        requests.reserve(run, plan, [change], known=known, after='brief')
        row, = scope.latest(run).values()
        self.assertEqual(row['prior'], run['events'][1]['binding'])
        self.assertEqual((row['kind'], row['ref'], row['excluded']), ('repo', 'dev', ['main']))
        with self.assertRaises(ValueError):
            requests.reserve(run, plan, [change], known=[dict(known[0], excluded=[])], after='brief')
        self.apply(self.locate(self.open()))
        saved = self.read()
        text = next(r for r in scope.latest(saved).values() if r['stage']=='checked')
        replacement = dict(known[0], origin=text['origin'])
        with self.assertRaisesRegex(ValueError, 'already'):
            requests.reserve(saved, plan, [dict(change, origin=text['origin'])], known=[replacement], after='brief')
