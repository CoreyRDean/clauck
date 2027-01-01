"""Synthetic archives, private temporary Studio homes and an in-process fake only."""
from copy import deepcopy
import hashlib
import json
import os
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import app
import audit
import engine
from examples import cycle, node
import graph
import initial_evidence
import packet
import ref_grants
import source_checks


def workflow(**extra):
    return cycle('Notes', [
        node('docs', 'Collection', 'input', 0, out='object'),
        node('valid', 'Validate', 'check', 1, out='object', op='sources', arg=''),
        node('draft', 'Draft', 'agent', 2, out='object', fields=['card'], prompt='Draft', **extra),
        node('judge', 'Check', 'review', 3, out='object', target='draft', criteria=['One', 'Two'])
    ], [('docs', 'valid'), ('valid', 'draft'), ('draft', 'judge')])


class InitialEvidence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / 'studio'
        env = patch.dict(os.environ, HOME=str(self.root), CODEX_HOME=str(self.root / 'unused'))
        env.start()
        self.addCleanup(env.stop)
        self.calls, self.readers = [], []
        self.fail_review = False
        self.studio = app.Studio(self.home, invoke=self.invoke)
        self.addCleanup(self.studio.stop)
        self.engine = self.studio.engine
        self.engine.model_ready = lambda: True
        schedule = patch.object(self.studio, 'schedule')
        self.schedule = schedule.start()
        self.addCleanup(schedule.stop)
        self.key = 'a' * 32
        self.g = workflow()
        self.question = '  Use these notes.\r\nCafé\n'
        self.store = ref_grants.Store(self.home)
        self.select()

    def invoke(self, prompt, schema, cancel, reader=None):
        self.calls.append(json.loads(prompt.splitlines()[-1]))
        self.readers.append(reader)
        if 'pass' in schema['properties']:
            ok = not self.fail_review or self.calls[-1]['criterion'] == 'One'
            result = {'pass': ok, 'evidence': 'Mint', 'feedback': 'Good.' if ok else 'Missing research.'}
        else:
            result = {'card': 'Mint'}
        return result, {'synthetic': True, 'callDigest': graph.digest(len(self.calls)),
                        'tools': reader is not None}

    def select(self, sizes=(1,), raw=b'Private synthetic body\nBoth lines matter\nFinal line\n'):
        self.paths, selected = [], []
        for i, size in enumerate(sizes, 1):
            path = self.root / ('private%d.zip' % i)
            self.paths.append(str(path))
            with zipfile.ZipFile(path, 'w') as output:
                output.writestr('omitted.txt', 'not approved')
                for j in range(size):
                    name = 'notes/file%d.md' % j
                    output.writestr(name, raw)
                    selected.append('S%d/%s' % (i, name))
        draft = self.store.prepare(self.paths)
        self.refs = dict(input='docs', token=draft['token'], selected=selected)

    def preview(self, **extra):
        return initial_evidence.preview(self.home, self.g, dict(self.refs, **extra), self.question)

    def args(self, proof=None):
        refs = dict(self.refs, confirmed=True)
        if proof is not None:
            refs['evidenceProof'] = proof
        return dict(graph=self.g, grants=['inference'], references=refs, occurrence=self.key,
                    rawInputs={self.refs['input']: self.question}, callLimit=3)

    def start(self, args):
        return self.studio.request('start', args, local_log=True)

    def test_first_draft_and_each_review_get_the_exact_preview_without_research_claims(self):
        self.select((24, 23))
        info = self.preview()
        self.assertEqual(info, self.preview(confirmed=False))
        self.assertEqual(info['authors'], ['draft'])
        self.assertEqual(info['reviewers'], ['judge'])
        self.assertEqual((info['receiptRows'], info['count'], info['receiptHashes']), (47, 47, 'full'))
        self.assertTrue(info['complete'] and info['controlPassed'])
        self.assertIn(hashlib.sha256(self.question.encode()).hexdigest(), info['text'])
        self.assertIn('final line stayed intact', info['text'])
        self.assertIn('No semantic analysis', info['text'])
        self.assertLessEqual(len(info['text'].encode()), 12000)
        for hidden in (str(self.root), 'private1.zip', 'Private synthetic body', 'omitted.txt'):
            self.assertNotIn(hidden, json.dumps(info))
        self.assertEqual(self.calls, [])
        self.schedule.assert_not_called()
        args = self.args(info['proof'])
        self.assertTrue(self.start(args)['created'])
        self.assertFalse(self.start(args)['created'])
        self.schedule.assert_called_once()
        self.assertEqual(self.calls, [])
        run = self.engine.advance(self.key)
        self.assertEqual(run['status'], 'completed', run['states'])
        self.assertEqual(run['callBudget']['used'], 3)
        self.assertNotIn(info['text'], str(run['inputs']))
        self.assertEqual(self.calls[0]['localCheck'], info['text'])
        for check in self.calls[1:]:
            self.assertEqual(check['sources']['localCheck'], info['text'])
        self.assertTrue(all(r is not None and not r.evidence for r in self.readers))
        self.assertEqual(source_checks.inspect_sources(self.home, run)['count'], 47)
        for path in self.paths:
            Path(path).unlink()
        # The offline runner contains no picker, original files or source measurement code.
        with patch.dict(sys.modules, {'ref_grants': None, 'source_checks': None, 'initial_evidence': None}):
            del sys.modules['initial_evidence']
            packet.evidence(run)
        self.assertFalse(self.start(args)['created'])
        self.assertEqual(len(self.calls), 3)

    def test_halt_reservation_starts_with_the_same_verified_receipt(self):
        self.g['nodes'].extend([node('signal', 'Stop?', 'input', 0, out='boolean'),
                                node('stop', 'Stop', 'halt', 1, out='none', reason='Stop this run.')])
        self.g['edges'].append({'from': 'signal', 'to': 'stop', 'port': 'flag',
                                'type': 'boolean', 'when': 'true'})
        info = self.preview()
        args = self.args(info['proof'])
        args['rawInputs']['signal'] = 'false'
        self.start(args)
        run = self.engine.advance(self.key)
        self.assertTrue(any(e['event'] == 'reserved' and e['node'] == 'draft' for e in run['events']))
        self.assertEqual(self.calls[0]['localCheck'], info['text'])
        packet.evidence(run)
        changed = deepcopy(run)
        changed['states']['draft']['reviewContext'] = 'changed'
        with self.assertRaises(ValueError):
            audit.trace(changed, engine._Plan(self.g))

    def test_agent_instruction_and_receipt_both_fit_full_request(self):
        item = self.studio.request('agent-add', dict(name='large', text='x' * 65536), local_log=True)
        pin = dict(id=item['id'], digest=item['digest'])
        self.g = workflow(access=dict(tools=['list_sources'], instructions=[pin]))
        args = self.args(self.preview()['proof'])
        ticket = self.studio.request('agent-review', dict(graph=self.g), local_log=True)
        args['accessConsent'] = dict(ticket=ticket['ticket'], confirmed=True)
        self.start(args)
        self.engine.agent_grant = self.studio.agent_grants[self.key]
        run = self.engine.advance(self.key)
        self.assertEqual(run['states']['draft']['status'], 'completed')
        self.assertEqual(self.calls[0]['localCheck'], run['events'][0]['initialEvidence']['text'])
        self.assertEqual(len(self.calls), 3)

    def test_no_opt_in_preserves_prompts_and_original_binding(self):
        self.preview()
        args = self.args()
        del args['callLimit']
        self.start(args)
        run = self.engine.advance(self.key)
        self.assertNotIn('initialEvidence', run['events'][0])
        self.assertNotIn('localCheck', self.calls[0])
        for check in self.calls[1:]:
            self.assertNotIn('localCheck', check['sources'])
        packet.evidence(run)

    def test_changes_cannot_consume_a_draft_or_start_a_model(self):
        self.select((2,))
        info = self.preview()
        args = self.args(info['proof'])
        with self.assertRaisesRegex(ValueError, 'manual Studio'):
            self.studio.request('start', args)
        for bad in (dict(args, graph=dict(self.g, name='Other')),
                    dict(args, rawInputs={'docs': self.question.strip()}),
                    dict(args, references=dict(args['references'], selected=self.refs['selected'][:1])),
                    dict(args, references=dict(args['references'], confirmed=False)),
                    self.args('0' * 64)):
            with self.assertRaises(ValueError):
                self.start(bad)
            self.assertEqual(info, self.preview())
        with self.assertRaises(ValueError):
            self.preview(paths=self.paths)
        with self.assertRaises(ValueError):
            self.preview(selected=self.paths)
        Path(self.paths[0]).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.start(args)
        self.assertFalse(self.engine._path(self.key).exists())
        self.schedule.assert_not_called()
        self.assertFalse(self.calls)

    def test_incomplete_controls_are_never_approved(self):
        for count, raw in ((1, b'single line'), (180, b'First line only')):
            self.select((count,), raw)
            info = self.preview()
            self.assertFalse(info['complete'])
            self.assertFalse(info['controlPassed'])
            with self.assertRaisesRegex(ValueError, 'full inventory'):
                self.start(self.args(info['proof']))
            self.assertEqual(self.preview(), info)
        self.schedule.assert_not_called()

    def test_explicit_agent_access_opt_out_and_no_connected_draft(self):
        self.g = workflow(access=dict(tools=[], instructions=[]))
        with self.assertRaisesRegex(ValueError, 'No connected Agent'):
            self.preview()

    def test_large_inventory_is_full_only_on_explicit_initial_approval(self):
        raw = b'Synthetic private data\nAn intact line.\nFin.'
        self.select((900,), raw)
        info = self.preview()
        self.assertTrue(info['complete'])
        self.assertEqual(info['receiptRows'], 900)
        self.assertGreater(info['receiptBytes'], 65536)
        self.assertEqual(info['receiptBytes'], len(info['text'].encode()))
        self.assertEqual(info['promptBytes'], len(graph.encode(info['text'])))
        self.assertEqual(info['text'].count(hashlib.sha256(raw).hexdigest()), 900)
        # A changed preview cannot silently become the new first-turn prompt.
        with patch.object(source_checks, '_initial_receipt', return_value=info['text'] + 'changed'):
            with self.assertRaisesRegex(ValueError, 'Preview'):
                self.start(self.args(info['proof']))
        args = self.args(info['proof'])
        del args['callLimit']
        self.start(args)
        run = self.engine.advance(self.key)
        self.assertEqual(self.calls[0]['localCheck'], info['text'])
        for check in self.calls[1:]:
            self.assertEqual(check['sources']['localCheck'], info['text'])
        packet.evidence(run)
        repair = source_checks.inspect_sources(self.home, run)
        self.assertLessEqual(len(repair['text'].encode()), 12000)
        self.assertEqual(len(repair['inventory']), 900)

    def test_matching_nested_review_and_scoped_agent_tools_only(self):
        self.select((850,))
        child = workflow(access=dict(tools=['list_sources'], instructions=[]))
        self.g = cycle('Parent', [
            node('docs', 'Collection', 'input', 0, out='object'),
            node('stage', 'Notes', 'cycle', 1, out='object', pin=graph.digest(child)),
            node('other', 'Opted out', 'agent', 1, out='object', fields=['card'], prompt='Other',
                 access=dict(tools=[], instructions=[])),
            node('reader', 'Independent', 'agent', 1, out='object', fields=['card'], prompt='Separate'),
            node('note', 'Unrelated', 'input', 0),
        ], [('docs', 'stage'), ('docs', 'other'), ('note', 'reader')], [child])
        info = self.preview()
        self.assertGreater(info['receiptBytes'], 65536)
        self.assertEqual(info['authors'], ['stage/draft'])
        self.assertEqual(info['reviewers'], ['stage/judge'])
        args = self.args(info['proof'])
        args['rawInputs']['note'] = 'Independent'
        args['callLimit'] = 5
        with self.assertRaises(ValueError):
            self.start(args)
        review = self.studio.request('agent-review', dict(graph=self.g), local_log=True)
        args['accessConsent'] = dict(ticket=review['ticket'], confirmed=True)
        self.start(args)
        self.engine.agent_grant = self.studio.agent_grants[self.key]
        run = self.engine.advance(self.key)
        self.assertEqual(run['status'], 'completed', run['states'])
        self.assertEqual(sum('localCheck' in data for data in self.calls), 1)
        for data, reader in zip(self.calls, self.readers):
            if 'criterion' in data:
                self.assertEqual(data['sources']['localCheck'], info['text'])
            elif 'localCheck' in data:
                self.assertEqual([tool['name'] for tool in reader.tools], ['list_sources'])
            elif 'docs' in data['inputs']:
                self.assertIsNone(reader)
        packet.evidence(run)

    def test_replayed_selection_needs_fresh_consent_and_prior_scope(self):
        self.select((1, 1))
        self.refs['selected'] = self.refs['selected'][1:]
        self.start(self.args())
        first = self.engine.peek(self.key)
        replay = self.store.replay(self.key, first['reference'], 1, draft=True)
        self.key = 'b' * 32
        self.refs['token'] = replay['token']
        with self.assertRaises(ValueError):
            self.preview(selected=['S1/notes/file0.md'])
        info = self.preview()
        self.assertIn('S2/notes/file0.md', info['text'])
        self.start(self.args(info['proof']))
        packet.evidence(self.engine.advance(self.key))
        self.assertEqual(first, self.engine.peek(first['id']))

    def test_cap_and_receipt_integrity(self):
        args = self.args(self.preview()['proof'])
        args['callLimit'] = 0
        self.start(args)
        run = self.engine.advance(self.key)
        self.assertEqual(run['callBudget']['used'], 0)
        self.assertFalse(self.calls)
        changed = deepcopy(run)
        changed['events'][0]['initialEvidence']['text'] += 'false'
        with self.assertRaises(ValueError):
            engine._binding(changed)
        with self.assertRaises(ValueError):
            self.start(self.args())

    def test_failed_review_is_still_failed_and_revisions_do_not_inherit_the_check(self):
        args = self.args(self.preview()['proof'])
        args['callLimit'] = 6
        self.start(args)
        self.fail_review = True
        run = self.engine.advance(self.key)
        self.assertEqual(run['status'], 'failed')
        self.assertTrue(run['states']['judge']['denied'])
        self.engine.action(self.key, 'revise', 'judge', run['states']['judge']['token'], 'Research this.')
        self.fail_review = False
        final = self.engine.advance(self.key)
        self.assertNotIn('localCheck', self.calls[3])
        for check in self.calls[4:]:
            self.assertNotIn('localCheck', check['sources'])
        packet.evidence(final)


if __name__ == '__main__':
    unittest.main()
