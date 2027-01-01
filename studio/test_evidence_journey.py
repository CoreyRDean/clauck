"""A complete, synthetic investigation. Never contact a real provider, website or repository."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

import agent_access
import agent_files
import agent_search
import app
import audit
import engine
import evidence_git
import evidence_requests
import evidence_scope
import evidence_session
import evidence_url
import graph
import packet
from examples import node, cycle


URL = 'https://github.com/example/fictional-buoy'
ASK = f'Deep public review of {URL}. Use dev or open PRs, exclude main.'
TERMS = ('harbor rules', 'buoy design', 'harbor map', 'buoy width')
POLICY = dict(files=True, web=True, calls=8, kib=64)
MAIN = b'GATE_WIDTH = 12. Wide barges fit.'
DEV = ('Fog on channel.\n'*610 + 'GATE_WIDTH = 4. The wide barge is unsafe.\n' + 'Tide notes.\n'*900).encode()


def checkout(path):
    """Loose, invented objects with HEAD on the branch the operator excluded."""
    objects = path / '.git' / 'objects'
    refs = objects.parent / 'refs' / 'heads'
    refs.mkdir(parents=True)
    (objects.parent / 'HEAD').write_text('ref: refs/heads/main\n')

    def obj(kind, payload):
        raw = (kind + ' ' + str(len(payload))).encode() + b'\0' + payload
        key = hashlib.sha1(raw).hexdigest()
        folder = objects / key[:2]
        folder.mkdir(parents=True, exist_ok=True)
        (folder/key[2:]).write_bytes(zlib.compress(raw))
        return key

    result = {}
    for name, blob in [('main', MAIN), ('dev', DEV)]:
        tree = obj('tree', b'100644 lock.md\0' + bytes.fromhex(obj('blob', blob)))
        actor = b'Fiction <example@example.invalid> 1700000000 +0000\n'
        result[name] = obj('commit', b'tree ' + tree.encode() + b'\nauthor ' + actor + b'committer ' + actor + b'\nTest\n')
        (refs / name).write_text(result[name] + '\n')
    (path/'lock.md').write_bytes(MAIN)
    return result


def definition():
    form = dict(version=1, mode='manual', instructions='', fields=[
        dict(id='where', label='Further evidence', kind='paragraph', required=True, help='', source='', options=[])])
    return cycle('Harbor plan', [
        node('brief', 'Ship selection', 'input', 0),
        node('other', 'Independent harbor note', 'script', 1, 425, op='upper', arg=''),
        node('keep', 'Keep independent note', 'human', 2, 655, prompt='Confirm the note.'),
        node('leads', 'Public leads', 'agent', 1, out='object', prompt='Look for public leads.', fields=['lead']),
        node('checkin', 'More sources', 'human', 2, 425, out='object', form=form, prompt='Review sources.'),
        node('decide', 'Recommend a vessel', 'agent', 2, out='object', fields=['choice'],
             prompt='Use exact clearance when available. Cite each original. Label any guess.',
             access=dict(tools=[], instructions=[])),
        node('judge', 'Verify clearance', 'review', 3, out='object', target='decide',
             criteria=['Inspect the recommended width against the evidence.']),
        node('accept', 'Accept this exact recommendation', 'human', 4, out='object', target='decide',
             prompt='Check the exact width.')
    ], [('brief','leads'), ('brief','other'), ('other','keep'), ('leads','checkin'), ('leads','decide'),
        ('decide','judge'), ('judge','accept')])


class Model:
    """A deterministic stand-in. Checks the actual prompt, not a preferred branch."""
    def __init__(self):
        self.calls = []
        self.omit = False

    def __call__(self, prompt, schema, cancel, reader=None):
        payload = json.loads(prompt.splitlines()[-1])
        self.calls.append(payload)
        info = dict(synthetic=True, tools=reader is not None, callDigest=graph.digest(len(self.calls)))
        evidence = payload.get('evidencePacket', [])
        if 'lead' in schema['properties']:
            with patch.object(agent_search, 'search', side_effect=[dict(text='12 m according to snippet'),
                     ValueError('unavailable'), dict(text='copied snippet'), dict(text='unknown')]) as broker:
                rows = [json.loads(reader.call('search_web', dict(query=q))) for q in TERMS]
                assert broker.call_count == 4 and 'error' in rows[1]
            return dict(lead=rows[0]['text']), info
        sources = [r for r in evidence if r.get('passage')]
        narrow = any('GATE_WIDTH = 4.' in r['passage']['quote'] for r in sources)
        if 'pass' in schema['properties']:
            choice = payload['artifact']['choice']
            ok = (narrow and 'Narrow' in choice) or ('Unverified' in choice and not narrow)
            return {'pass':ok, 'evidence':choice, 'feedback':'Width matches the quoted limit.' if narrow else
                    'The suggestion is provisional. No primary clearance evidence.'}, info
        assert reader is None
        text = 'Narrow vessel, 4 m' if narrow else 'Unverified wide barge, 12 m'
        return dict(choice=text if self.omit else ' '.join([text] + [r['citation'] for r in sources])), info


def start(host, *, reserve=False):
    g = definition()
    hint = evidence_requests.hints([ASK])['suggestions'][0]
    changes = [dict(target='decide', origin=hint['origin'], stage='requested')] if reserve else None
    key, _ = host.engine.create_once(g, dict(brief=ASK), ['inference'], 'a'*32, call_limit=14, source_requests=changes)
    run = host.engine.peek(key)
    host.engine.agent_grant = host.agent_grants[key] = agent_access.Grant(host.home, run)
    host.engine.work_grant = host.work_grants[key] = agent_files.Grant(host.home, run, POLICY, terms=TERMS)
    return key, host.engine.advance(key)


def spec(address, kind='repo', *, depth='deep', required=True):
    return dict(kind=kind, locator=str(address), ref='dev' if kind=='repo' else '',
                excluded=['main'] if kind=='repo' else [], depth=depth, required=required)


class Journey(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / 'Harbor'
        self.ids = checkout(self.repo)
        self.model = Model()
        self.host = app.Studio(self.root/'window', self.model)
        self.addCleanup(self.host.stop)
        self.engine = self.host.engine
        self.key = 'a'*32

    def ev(self, verb='view', **kwargs):
        return self.host.request('source-desk', dict(id=self.key, verb=verb, **kwargs), local_log=True)

    def read(self):
        return self.engine.peek(self.key)

    def answer(self):
        state = self.read()['states']['checkin']
        return self.engine.action(self.key, 'respond', node='checkin', token=state['token'],
                                  answers=dict(where='Local checkout at ' + str(self.repo)),
                                  candidate=graph.digest(state['candidate']))

    def propose(self, source='', purpose='inspect', selected=None):
        return self.ev('propose', seq=len(self.read()['events']), target='decide', source=source,
                       purpose=purpose, spec=(spec(self.repo) if selected is None and purpose=='inspect' else selected))

    def open(self, offer):
        return self.ev('open', ticket=offer['ticket'], confirmed=True)

    def read_at(self, current, phrase='', name='lock.md', size=250):
        return self.ev('locate', ticket=current['ticket'], name=name, term=phrase, offset=0, size=size)

    def apply(self, offer, stage='checked', reason=''):
        return self.ev('apply', ticket=offer['ticket'], stage=stage, reason=reason,
                       claim='Can an 8 m barge enter?' if stage in ('checked','conflict') else '', confirmed=True)

    def confirm_note(self):
        return self.engine.action(self.key, 'approve', 'keep', self.read()['states']['keep']['token'])

    def accept(self):
        gate = self.read()['states']['accept']
        return self.engine.action(self.key, 'approve', 'accept', gate['token'])

    def test_late_checkout_replaces_recommendation_and_exact_approval(self):
        _, run = start(self.host)
        self.assertEqual(run['status'], 'waiting', run['states'])
        self.assertIn('Unverified wide', run['states']['decide']['output']['choice'])
        acceptance = run['states']['accept']
        old = self.accept()
        self.assertEqual(old['status'], 'waiting')
        with patch.object(evidence_git, 'inventory', side_effect=AssertionError('mention is not consent')):
            self.answer()
            evidence = self.ev()
            self.assertEqual(len(evidence['suggestions']), 2)
            self.assertEqual(evidence['activity']['web'], dict(attempted=4, succeeded=3, failed=1))
            self.assertEqual(evidence['activity']['selected'], 0)
            self.assertEqual(evidence['activity']['originals']['attempted'], 0)
            self.assertEqual(evidence['activity']['files']['attempted'], 0)
            offer = self.propose()
        self.assertEqual([a['key'] for a in offer['impact']['approvals']], ['accept'])
        self.assertIn('other', offer['impact']['retained'])
        opened = self.open(offer)
        self.assertEqual(opened['version'], self.ids['dev'])
        first = self.read_at(opened)
        self.assertNotIn('GATE_WIDTH', first['passage']['quote'])
        middle = self.read_at(first, 'GATE_WIDTH', '')
        p = middle['passage']
        self.assertGreater(p['start'], 0)
        self.assertLess(p['end'], len(DEV))
        self.assertEqual(p['quote'].encode(), DEV[p['start']:p['end']])
        self.assertIn('GATE_WIDTH = 4.', p['quote'])
        self.assertNotIn('12.', p['quote'])
        self.assertEqual(len(self.model.calls), 3)
        applied = self.apply(middle)
        self.assertEqual(applied['status'], 'ready')
        self.assertEqual(self.read()['states']['other'], old['states']['other'])
        self.assertEqual(self.read()['states']['leads'], old['states']['leads'])
        self.assertEqual(self.read()['events'][:len(old['events'])], old['events'])
        with self.assertRaises(ValueError):
            self.apply(middle)
        self.assertEqual(old['states']['keep'], self.read()['states']['keep'])
        self.confirm_note()
        current = self.engine.advance(self.key)
        self.assertEqual(current['status'], 'waiting', current['states'])
        self.assertIn('Narrow vessel', current['states']['decide']['output']['choice'])
        self.assertEqual(self.model.calls[-1]['evidencePacket'], self.model.calls[-2]['evidencePacket'])
        # Compare the current claim with the current passage in the operator window.
        args = dict(id=self.key, node='accept', token=current['states']['accept']['token'])
        self.assertNotIn('comparisons', self.host.request('decision', args))
        local = self.host.request('decision', args, local_log=True)
        comparison, = local['comparisons']
        self.assertEqual(comparison['output'], current['states']['decide']['version'])
        self.assertIn('Narrow vessel', comparison['cited'][0]['text'])
        self.assertIn('GATE_WIDTH = 4.', comparison['passage']['quote'])
        self.assertNotIn('explanation', comparison)
        self.assertNotIn(str(self.repo), str(comparison))
        self.assertEqual(len(self.model.calls), 5)
        with self.assertRaises(ValueError):
            self.host.request('decision', dict(args, token=acceptance['token']), local_log=True)
        with self.assertRaises(ValueError):
            self.engine.action(self.key, 'approve', 'accept', acceptance['token'])
        finished = self.accept()
        self.assertEqual(finished['status'], 'completed')
        self.assertEqual(finished['states']['accept']['output'], finished['states']['decide']['output'])
        packet.evidence(finished)
        item = self.ev()['sources'][0]
        self.assertTrue(item['cited'] and item['reviews'][0]['checks'][0]['passed'])
        self.assertEqual(item['decisions'][0]['version'], finished['states']['accept']['version'])
        self.assertEqual(item['version'], self.ids['dev'])
        self.assertEqual((self.repo/'lock.md').read_bytes(), MAIN)
        with self.assertRaises(ValueError):
            self.propose()
        bad = copy.deepcopy(finished)
        next(e for e in bad['events'] if e['event']==evidence_scope.EVENT)['passage']['quote'] = 'other'
        with self.assertRaises(ValueError):
            packet.evidence(bad)

    def test_unavailable_conflict_and_recovery(self):
        _, run = start(self.host, reserve=True)
        self.assertEqual(run['status'], 'waiting', run['states'])
        self.assertEqual(run['states']['other']['status'], 'completed')
        self.assertEqual(len(self.model.calls), 1)
        self.answer()
        self.confirm_note()
        row = self.ev()['sources'][0]
        self.assertTrue(row['unresolved'])
        key = row['source']
        self.apply(self.propose(key, 'declined'), 'declined', 'Access denied')
        self.assertEqual(self.engine.advance(self.key)['status'], 'waiting')
        self.assertEqual(len(self.model.calls), 1)
        missing = self.propose(key,selected=spec(self.root/'absent'))
        with self.assertRaises(ValueError):
            self.open(missing)
        self.assertEqual(self.ev()['history'][-1]['step'], 'failed')
        self.assertEqual(self.read()['states']['decide']['attempts'], 0)
        with self.assertRaises(ValueError):
            self.propose(key, selected=dict(spec(self.repo), ref='main'))
        with self.assertRaises(ValueError):
            self.propose(key, selected=dict(spec(self.repo), excluded=[]))
        offer = self.propose(key)
        with patch.object(evidence_git, 'inventory', side_effect=KeyboardInterrupt()):
            with self.assertRaises(KeyboardInterrupt):
                self.open(offer)
        self.host.sources = evidence_session.Desk()
        self.assertEqual(self.ev()['history'][-1]['step'], 'opening')
        with self.assertRaises(ValueError):
            self.open(offer)
        self.assertEqual(self.engine.advance(self.key)['status'], 'waiting')
        middle = self.read_at(self.open(self.propose(key)), 'GATE_WIDTH')
        self.apply(middle, 'conflict', 'The search snippet says 12.')
        self.assertEqual(self.engine.advance(self.key)['status'], 'waiting')
        self.assertEqual(len(self.model.calls), 1)
        self.apply(self.propose(key, 'resolve'), 'resolve', 'This commit controls. The search concerned another branch.')
        self.assertEqual(self.engine.advance(self.key)['status'], 'waiting')
        done = self.accept()
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['states']['other'], run['states']['other'])
        packet.evidence(done)

    def test_corrected_source_keeps_pending_revision_and_verifies_every_passage(self):
        _, first = start(self.host)
        self.answer()
        self.confirm_note()
        instructions = 'Inspect the checkout at ' + str(self.repo) + ' before making a recommendation.'
        hints = self.ev('hints', node='accept', values=instructions, revision=True)
        offered, = hints['suggestions']
        self.assertEqual(offered['ref'], '')
        self.assertEqual(offered['choices'], ['dev'])
        self.assertEqual(offered['excluded'], ['main'])
        req = dict(origin=offered['origin'], target='decide', stage='requested')
        old = first['states']['accept']
        self.engine.action(self.key, 'revise', 'accept', old['token'], note=instructions, source_requests=[req])
        waiting = self.engine.advance(self.key)
        self.assertEqual(waiting['status'], 'waiting')
        self.assertEqual(waiting['states']['other'], first['states']['other'])
        self.assertEqual(len(self.model.calls), 3)
        row, = self.ev()['sources']
        name = row['source']
        self.apply(self.read_at(self.open(self.propose(name)), 'Fog'))
        self.model.omit = True
        failed = self.engine.advance(self.key)
        author = failed['states']['decide']
        self.assertEqual(author['status'], 'failed')
        self.assertIn('required source citation', author['error'])
        self.assertEqual(self.model.calls[-1]['feedback'][-1]['note'], instructions)
        self.assertEqual(len(self.model.calls), 4)
        proof = self.read_at(self.open(self.propose(name)), 'gate_width')
        p = proof['passage']
        self.assertEqual(DEV[p['hitStart']:p['hitEnd']], b'GATE_WIDTH')
        self.apply(proof)
        self.assertEqual(self.read()['states']['decide']['feedback'], author['feedback'])
        self.model.omit = False
        self.engine.advance(self.key)
        self.assertEqual(self.model.calls[-2]['feedback'][-1]['note'], instructions)
        self.assertEqual(len(self.model.calls), 6)
        with self.assertRaises(ValueError):
            self.engine.action(self.key, 'approve', 'accept', old['token'])
        result = self.accept()
        self.assertEqual(result['status'], 'completed')
        self.assertIn('Narrow vessel', result['states']['accept']['output']['choice'])
        self.assertEqual(result['states']['decide']['revisions'], 1)
        self.assertEqual(result['states']['leads'], first['states']['leads'])
        packet.evidence(result)
        bad = copy.deepcopy(result)
        bad['states']['decide']['feedback'] = []
        with self.assertRaises(ValueError):
            audit.trace(bad, engine._Plan.for_run(bad))

    def test_rechecked_same_quote_keeps_the_approval_and_downstream_revision(self):
        start(self.host)
        self.answer()
        self.confirm_note()
        update = self.apply(self.read_at(self.open(self.propose()), 'gate_width'))
        run = self.engine.advance(self.key)
        before = run['states']['accept']
        count = len(self.model.calls)
        proof = self.read_at(self.open(self.propose(update['source'])), 'gate_width')
        with self.assertRaisesRegex(ValueError, 'same evidence'):
            self.apply(proof, reason='Just looked at it again')
        self.assertEqual(self.engine.advance(self.key)['states']['accept'], before)
        self.assertEqual(len(self.model.calls), count)
        note = 'Compare transport options after checking ' + str(self.repo/'alternative.md')
        origin = self.ev('hints', node='accept', values=note, revision=True)['suggestions'][0]['origin']
        self.engine.action(self.key, 'revise', 'accept', before['token'], note=note,
            source_requests=[dict(origin=origin, target='decide', stage='requested')])
        waiting = self.engine.advance(self.key)
        correction = waiting['states']['decide']['feedback']
        self.assertEqual(correction[-1]['note'], note)
        upstream = self.ev('propose', seq=len(waiting['events']), target='leads', source='',
                           purpose='inspect', spec=spec('Check width independently.', 'text', required=False))
        self.apply(self.read_at(self.open(upstream), 'width', name=''))
        self.assertEqual(self.read()['states']['decide']['feedback'], correction)
        held = self.engine.advance(self.key)
        self.assertEqual(held['states']['decide']['status'], 'ready')
        self.assertEqual(held['states']['decide']['revisions'], 1)
        self.assertEqual(held['states']['keep'], run['states']['keep'])
        self.answer()
        held_source, = [s for s in self.ev()['sources'] if s['stage']=='requested']
        self.apply(self.read_at(self.open(self.propose(held_source['source'])), 'gate_width'))
        self.engine.advance(self.key)
        self.assertEqual(self.model.calls[-2]['feedback'][-1]['note'], note)
        packet.evidence(self.accept())

    def test_lightweight_text_has_shorter_budget_and_repeated_text_is_not_independent(self):
        start(self.host, reserve=True)
        self.confirm_note()
        self.answer()
        key = self.ev()['sources'][0]['source']
        value = 'Café — GATE_WIDTH = 4. Local text can be duplicated.'
        entry = spec(value, 'text', depth='light', required=False)
        chosen = self.open(self.propose(selected=entry))
        name = chosen['entries'][0]['name']
        with self.assertRaises(ValueError):
            self.read_at(chosen, 'GATE_WIDTH', name='')
        chosen = self.open(self.propose(selected=entry))
        for left in (2, 1, 0):
            chosen = self.read_at(chosen, 'GATE_WIDTH', name=name, size=16)
            self.assertEqual(chosen['remaining'], left)
            p = chosen['passage']
            self.assertIn('GATE_WIDTH', p['quote'])
            self.assertEqual(value.encode()[p['hitStart']:p['hitEnd']], b'GATE_WIDTH')
        self.apply(chosen)
        self.apply(self.read_at(self.open(self.propose(selected=entry)), 'GATE_WIDTH', name=name))
        first, other = [r for r in self.ev()['sources'] if r.get('passage')]
        self.assertIn(first['source'], other['shared'])
        self.assertTrue(other['unresolved'] is False)
        self.assertEqual(self.engine.advance(self.key)['status'], 'waiting')
        self.assertEqual(len(self.model.calls), 1)
        self.apply(self.propose(key, 'exception'), 'exception', 'Use a provisional result for a tabletop exercise.')
        self.engine.advance(self.key)
        self.assertIn('exception', [r['state'] for r in self.model.calls[-2]['evidencePacket']])
        self.assertNotIn('tabletop', str(self.model.calls))
        self.assertIn('exception', [r['stage'] for r in self.ev()['sources']])
        ticket = dict(id=self.key, node='accept', token=self.read()['states']['accept']['token'])
        rows = self.host.request('decision', ticket, local_log=True)['comparisons']
        self.assertEqual({r['source'] for r in rows}, {key, first['source'], other['source']})
        self.assertNotIn('tabletop', str(rows))
        self.assertTrue(all(r['shared'] for r in rows if r['stage'] == 'checked'))
        self.assertFalse(next(r['passage'] for r in rows if r['source'] == key))
        packet.evidence(self.accept())

    def test_checkin_source_holds_only_consumer_and_no_approval_note_is_disclosed(self):
        g = definition()
        g['edges'].append({'from':'checkin', 'to':'decide', 'port':'details', 'type':'object', 'when':'always'})
        with patch(__name__+'.definition', return_value=g):
            _, first = start(self.host)
        form = first['states']['checkin']
        answers = dict(where='Checkout at ' + str(self.repo))
        hint, = self.ev('hints',node='checkin',values=answers)['suggestions']
        reserve = [dict(origin=hint['origin'], target='decide', stage='requested')]
        self.engine.action(self.key, 'respond', 'checkin', form['token'], answers=answers,
                          candidate=graph.digest(form['candidate']), note='Private /do-not-read-note',
                          source_requests=reserve)
        self.confirm_note()
        run = self.engine.advance(self.key)
        self.assertEqual(run['states']['decide']['attempts'], 0)
        self.assertEqual(len(self.model.calls), 1)
        card, = self.ev()['sources']
        self.assertEqual(card['locator'], str(self.repo))
        self.assertNotIn('do-not-read-note', str(self.ev()))
        self.apply(self.read_at(self.open(self.propose(card['source'])), 'GATE_WIDTH'))
        self.engine.advance(self.key)
        self.assertNotIn('do-not-read-note', str(self.model.calls))
        packet.evidence(self.accept())
