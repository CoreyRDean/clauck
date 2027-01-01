"""Populated private setup, local versions, selected reader and denied control. Synthetic files only."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import examples
from examples import node
import graph
import initial_evidence
import packet
import ref_grants
from test_run_guidance import fixture as pinned

BRIEF = '  Check the landing width.\nCompare the options. ☂  '
TOOLS = list(graph.REFERENCE_TOOLS)


def workflow():
    nodes = [
        node('docs', 'Brief and files', 'input', 0, out='object'),
        node('verify', 'Verify file inventory', 'check', 1, out='object', op='sources', arg=''),
        node('research', 'Find prior evidence', 'agent', 2, out='object', fields=['memo'],
             prompt='Provide preliminary notes.'),
        node('decide', 'Compare fairly, recommend or stop', 'agent', 3, out='object', fields=['option'],
             prompt='Compare the available evidence.', access=dict(instructions=[], tools=[])),
        node('judge', 'Check the recommendation', 'review', 4, out='object', target='decide',
             criteria=['Require support from originals.']),
        node('result', 'Show outcome', 'script', 5, op='field', arg='option')]
    nodes += [node('copy%d' % i, 'Preserve outcome', 'script', i % 10, op='identity', arg='')
              for i in range(52)]
    g = examples.cycle('Source comparison', nodes, [(a['id'], b['id']) for a, b in zip(nodes, nodes[1:])])
    return graph.validate(g)


def folders(root, *, large=False):
    paths, selected = [], []
    for i in range(6):
        folder = root / ('Example%d' % i)
        folder.mkdir()
        paths.append(str(folder))
        for j in range(189 - int(i >= 4) if large else 1):
            name = 'item%03d.md' % j
            (folder / name).write_text('Start\n' + ('Ramp width 4 m.' if (i,j) == (5,0) else 'Trees nearby.') + '\nEnd\n')
            selected.append('S%d/%s' % (i+1, name))
        for j in range(424 + int(i < 3) if large else 1):
            (folder / ('excluded%d.png' % j)).write_bytes(b'fake')
    return paths, selected


class Comparison(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.calls = []
        self.host = app.Studio(self.root / 'studio', invoke=self.provider)
        self.addCleanup(self.host.stop)
        self.host.engine.model_ready = lambda: True
        self.g = workflow()
        self.store = ref_grants.Store(self.host.home)
        self.paths, selected = folders(self.root)
        self.refs = dict(token=self.store.prepare(self.paths)['token'], selected=selected, confirmed=True, input='docs')
        self.change = dict(path=[], node='decide', tools=TOOLS)
        self.data = dict(graph=self.g, base=graph.digest(self.g), changes=[self.change], mode='run',
                         confirm=None, selection=dict(references=self.refs, question=BRIEF, receipt=True))

    def provider(self, prompt, schema, cancel=None, reader=None, **kw):
        fields = schema['properties']
        self.calls.append(tuple(fields))
        meta = dict(callDigest=graph.digest(len(self.calls)), synthetic=True, tools=reader is not None)
        if 'memo' in fields:
            return {'memo':'Provisional.'}, meta
        if 'option' in fields:
            self.decision_reader = reader
            value = json.loads(reader.call('read_source', {'id':'S6/item000.md'}))['text'] if reader else 'Unknown'
            return {'option':value}, meta
        return {'pass':True, 'evidence':'Ramp width' if self.decision_reader else 'Unknown', 'feedback':'OK'}, meta

    def op(self, **kw):
        return self.host.request('resource-plan', dict(self.data, **kw), local_log=True)

    def checked_save(self, **kw):
        with patch.object(self.host, 'save_graph', side_effect=AssertionError('Unexpected save')), \
             patch.object(self.host.versions, 'record', side_effect=AssertionError('Unexpected link')):
            response = self.host.request('resource-check-save', dict(self.data, **kw), local_log=True)
        self.assertNotIn('saved', response)
        self.assertNotIn('applied', response)
        self.assertFalse(self.calls)
        return response

    def test_recheck_distinguishes_missing_interrupted_complete_and_changed_selection(self):
        import os
        self.host.save_graph(self.g)
        preview = self.op(mode='save')
        request = dict(mode='save', confirm=preview['comparison'])
        self.assertEqual(self.checked_save(**request), dict(preview, versionState='missing'))
        real_link = os.link

        def interrupted(src, dst, *args, **kwargs):
            if Path(dst).parent == self.host.versions.root:
                raise OSError('Simulated interruption')
            return real_link(src, dst, *args, **kwargs)

        with patch('os.link', side_effect=interrupted), self.assertRaises((OSError, ValueError)):
            self.op(**request)
        self.assertEqual(self.checked_save(**request), dict(preview, versionState='unlinked'))
        self.assertEqual(self.host.versions.chain(preview['original']), [])
        self.assertTrue(self.op(**request)['saved'])
        self.assertEqual(self.checked_save(**request), dict(preview, versionState='linked'))
        for change in [dict(confirm=None), dict(confirm='x'), dict(mode='run'), dict(selection=None),
                       dict(changes=[]), dict(base='0' * 64)]:
            with self.assertRaises(ValueError):
                self.checked_save(**dict(request, **change))
        (Path(self.paths[0]) / 'item000.md').write_text('Start\nchanged\nEnd\n')
        with self.assertRaises(ValueError):
            self.checked_save(**request)
        self.assertEqual([v['pin'] for v in self.host.versions.chain(preview['original'])], [preview['digest']])

    def test_check_save_rejects_different_link_or_unsafe_or_incomplete_files(self):
        preview = self.op(mode='save', selection=None)
        request = dict(mode='save', confirm=preview['comparison'], selection=None)
        self.op(**request)
        self.assertEqual(self.checked_save(**request)['versionState'], 'linked')
        versions = self.host.versions
        a, b = preview['original'], preview['digest']
        link = versions.root / (a + '.json')
        for path in [link, versions.library / (b + '.json'), versions.library / (a + '.json')]:
            original = path.read_bytes()
            backup = self.root / 'backup'
            path.rename(backup)
            if path != link:
                with self.assertRaises(ValueError):
                    self.checked_save(**request)
            path.symlink_to(backup)
            with self.assertRaises(ValueError):
                self.checked_save(**request)
            path.unlink()
            path.write_bytes(graph.encode(dict(previous=a, next=a)) if path == link else graph.encode({}))
            with self.assertRaises(ValueError):
                self.checked_save(**request)
            self.assertEqual(backup.read_bytes(), original)
            backup.replace(path)
        self.assertEqual(self.checked_save(**request)['versionState'], 'linked')
        self.assertEqual(len(self.host.saved_graphs([])), 2)

    def test_reader_capacity_only_describes_explicit_original_tools(self):
        import ref_tools
        files = {'S1/file%d.md' % i: b'example' for i in range(1132)}
        reader = ref_tools.Reader(files)
        reader.restrict(['list_sources', 'read_source'])
        report = ref_tools.listing_budget(len(files))
        self.assertEqual(report, dict(minimumCalls=71, calls=12, kib=32))
        self.assertEqual(ref_tools.listing_budget(16)['minimumCalls'], 1)
        self.assertEqual(ref_tools.listing_budget(17)['minimumCalls'], 2)
        # Even with a full page per call, this reader cannot list all IDs.
        offset = 0
        for _ in range(report['calls']):
            page = json.loads(reader.call('list_sources', dict(offset=offset, limit=16)))
            offset = page['next']
        self.assertLess(offset, len(files))
        with self.assertRaisesRegex(ValueError, 'budget exhausted'):
            reader.call('list_sources', dict(offset=offset))
        out = self.op()
        self.assertEqual(out['originals']['explicitBudget'], ref_tools.listing_budget(len(self.refs['selected'])))
        self.assertIsNone(self.op(selection=None)['originals'])
        self.assertEqual(self.host.saved_graphs([]), [])
        self.assertFalse(self.calls)

    def test_opaque_refresh_and_recheck_on_commit(self):
        out = self.op(mode='save')
        p = Path(self.paths[0])
        (p / 'item000.md').write_text('Start\nchanged\nEnd\n')
        (p / 'new.md').write_text('Never selected')
        (Path(self.paths[2]) / 'item000.md').unlink()
        with self.assertRaises(ValueError):
            self.op(mode='save', confirm=out['comparison'])
        self.assertEqual(self.op()['originals']['status'], 'changed')
        result = self.host.request('reference-refresh', dict(token=self.refs['token'],
                                   selected=self.refs['selected']), local_log=True)
        self.assertEqual([d['id'] for d in result['differences']], ['S1/item000.md','S3/item000.md'])
        self.assertIsNone(result['differences'][-1]['after'])
        self.assertEqual(result['retained'], [i for i in self.refs['selected'] if i != 'S3/item000.md'])
        self.assertNotIn(str(self.root),json.dumps(result))
        self.assertEqual(self.host.saved_graphs([]), [])
        self.assertFalse(self.calls)

    def test_version_and_sibling(self):
        original = pinned()
        pin = original['nodes'][1]['config']['pin']
        data = dict(graph=original, base=graph.digest(original), mode='save', selection=None,
                    changes=[dict(node='author',path=['left'],prompt='Check supplied passages.')])
        changed = self.op(**data)
        self.assertEqual(self.host.saved_graphs([]), [])
        self.assertEqual(changed['graph']['nodes'][2]['config']['pin'], pin)
        self.assertEqual(changed['graph']['packages'][pin], original['packages'][pin])
        self.assertNotEqual(changed['graph']['nodes'][1]['config']['pin'], pin)
        self.assertTrue(self.op(**data, confirm=changed['comparison'])['saved'])
        self.assertEqual({graph.digest(g) for g in self.host.saved_graphs([])}, {graph.digest(original),changed['digest']})
        self.assertFalse(self.calls)

    def test_bulk_changes_fork_one_instance_once(self):
        child = examples.cycle('Pair', [
            node('text', 'Brief', 'input', 0),
            node('first', 'First', 'agent', 1, out='object', fields=['draft'], prompt='Draft'),
            node('second', 'Second', 'agent', 2, out='object', fields=['draft'], prompt='Review'),
            node('body', 'Body', 'script', 3, op='field', arg='draft'),
            node('approve', 'Confirm', 'human', 4, prompt='Keep this?')],
            [('text','first'), ('first','second'), ('second','body'), ('body','approve')])
        pin = graph.digest(child)
        original = examples.cycle('Pairs', [node('text', 'Brief', 'input', 0),
                                           node('left', 'Left', 'cycle', 1, pin=pin),
                                           node('right', 'Right', 'cycle', 2, pin=pin)],
                                  [('text','left'), ('left','right')], [child])
        changes = [dict(path=['left'], node=name, prompt=name+' changed') for name in ('first','second')]
        options = dict(graph=original, base=graph.digest(original), changes=changes, selection=None, mode='save')
        preview = self.op(**options)
        draft = preview['graph']
        left = draft['nodes'][1]['config']['pin']
        self.assertNotEqual(left, pin)
        self.assertEqual(draft['nodes'][2]['config']['pin'], pin)
        self.assertEqual(draft['packages'][pin], child)
        fork = draft['packages'][left]
        self.assertEqual(fork['version'], '1.0.1')
        self.assertEqual(fork['nodes'][-1], child['nodes'][-1])
        self.assertEqual(fork['edges'], child['edges'])
        self.assertEqual([n['config']['prompt'] for n in fork['nodes'][1:3]], ['first changed','second changed'])
        self.assertEqual([f for row in preview['changes'] for f in row['forks']],
                         [dict(id='left', before=pin, after=left)])
        self.assertEqual(self.host.saved_graphs([]), [])
        with self.assertRaises(ValueError):
            self.op(**dict(options,changes=changes[:1],confirm=preview['comparison']))
        self.assertEqual(self.host.saved_graphs([]), [])
        saved = self.op(**dict(options,confirm=preview['comparison']))
        self.assertEqual(saved['graph'], draft)
        self.assertTrue(saved['saved'])
        self.assertFalse(self.calls)

    def test_local_choice_only_can_keep_run_tools_with_pinned_guidance(self):
        import agent_catalog
        row = agent_catalog.add(self.host.home, 'review', 'Look for signal.')
        pin = dict(id=row['id'], digest=row['digest'])
        edit = dict(path=[], node='research', instructions=[pin], tools=TOOLS, runTools=True)
        opts = dict(graph=self.g, base=graph.digest(self.g), selection=None, mode='proposal', changes=[edit])
        comparison = self.op(**opts)
        self.assertNotIn('Look for signal.', str(comparison))
        self.assertIsNone(comparison['changes'][0]['before'])
        self.assertTrue(comparison['changes'][0]['after']['runTools'])
        with self.assertRaises(ValueError):
            self.op(**dict(opts, changes=[dict(edit, runTools=False)], confirm=comparison['comparison']))
        applied = self.op(**dict(opts, confirm=comparison['comparison']))
        self.assertTrue(applied['applied'])
        self.assertEqual(applied['changes'][0]['after'], dict(instructions=[pin], tools=TOOLS, runTools=True))
        for mode in ['run','save']:
            with self.assertRaises(ValueError):
                self.op(**dict(opts, mode=mode))
        for bad in [dict(edit, runTools=1), dict(edit, useDefaults=True), dict(edit, instructions=[])]:
            with self.assertRaises(ValueError):
                self.op(**dict(opts, changes=[bad]))
        self.assertFalse(self.calls)
        self.assertFalse(self.host.agent_reviews)
        self.assertFalse(self.host.saved_graphs([]))

    def test_local_guidance_changes_between_compare_and_proposal_confirmation(self):
        import agent_catalog
        g = deepcopy(self.g)
        agent_catalog.add(self.host.home, 'study', 'Check the chosen source.')
        key = 'studio/study'
        file = self.host.home / 'agent-skills' / 'study.md'
        import hashlib
        chosen = dict(id=key, digest=hashlib.sha256(file.read_bytes()).hexdigest())
        options = dict(graph=g, base=graph.digest(g), selection=None, mode='proposal',
                       changes=[dict(path=[], node='decide', instructions=[chosen])])
        preview = self.op(**options)
        self.assertNotIn('Check the chosen source.', str(preview))
        file.write_text('A different instruction.')
        with self.assertRaisesRegex(ValueError, 'unavailable or changed'):
            self.op(**dict(options, confirm=preview['comparison']))
        file.unlink()
        with self.assertRaisesRegex(ValueError, 'unavailable or changed'):
            self.op(**dict(options, confirm=preview['comparison']))
        self.assertEqual(self.g, g)
        self.assertFalse(self.calls)
        self.assertFalse(self.host.agent_reviews)
        self.assertFalse(self.host.saved_graphs([]))

    def test_stale_guidance_repaired_without_granting_a_reader(self):
        g = deepcopy(self.g)
        original = dict(id='studio/brief', digest='a'*64)
        chosen = dict(original,digest='b'*64)
        g['nodes'][3]['config']['access']['instructions'] = [original]
        baseline = deepcopy(g)
        options = dict(graph=g, base=graph.digest(g), selection=None,
                       changes=[dict(path=[], node='decide', instructions=[chosen])])
        with patch('agent_access._load',return_value=[]) as check:
            preview = self.op(**options)
            check.assert_called_once_with(self.host.home,dict(tools=[],instructions=[chosen]))
            check.side_effect = ValueError('Guidance changed')
            with self.assertRaisesRegex(ValueError,'Guidance changed'):
                self.op(**dict(options,confirm=preview['comparison']))
            check.side_effect = None
            ready = self.op(**dict(options,confirm=preview['comparison']))
        access = ready['graph']['nodes'][3]['config']['access']
        self.assertEqual(access,dict(tools=[],instructions=[chosen]))
        self.assertEqual(ready['previousRecipients'], ready['recipients'])
        self.assertEqual(g,baseline)
        self.assertFalse(self.calls)
        self.assertFalse(self.host.agent_reviews)
        self.assertFalse(self.host.saved_graphs([]))

    def test_no_authority_or_hidden_changes(self):
        with self.assertRaises(ValueError):
            self.host.request('resource-plan', self.data)
        out = self.op()
        cases = [dict(confirm=out['comparison'], mode='save'), dict(base='old'),
                 dict(changes=[dict(self.change, mcp=[])]), dict(changes=[dict(self.change, node='judge')]),
                 dict(changes=[dict(self.change, tools=['web_search'])]), dict(changes=[self.change,self.change]),
                 dict(changes=[dict(self.change,node='research')]),
                 dict(selection=dict(self.data['selection'],references=dict(self.refs,confirmed=False))),
                 dict(confirm=out['comparison'], selection=None)]
        for kw in cases:
            with self.assertRaises(ValueError):
                self.op(**kw)
        self.assertFalse(self.calls)
        self.assertFalse(self.host.agent_reviews)
        self.assertEqual(self.g, workflow())
        self.assertEqual(self.host.saved_graphs([]), [])

    def _reader(self, change, allow):
        old = initial_evidence.preview(self.host.home, self.g, self.refs, BRIEF)
        result = self.op(changes=[change])
        check = result['originals']['receipt']
        self.assertEqual(old['text'],check['text'])
        self.assertNotEqual(old['proof'],check['proof'])
        self.assertEqual('decide' in check['authors'], allow)
        self.assertEqual('decide' in result['recipients'], allow)
        self.assertEqual(result['plan']['turns'], result['previousTurns'])
        self.assertFalse(self.calls)
        self.assertFalse(self.host.agent_reviews)
        g = self.op(changes=[change],confirm=result['comparison'])['graph']
        self.assertEqual(g['nodes'][4:],self.g['nodes'][4:])
        self.assertEqual(g['edges'],self.g['edges'])
        key = 'd'*32
        run = dict(graph=g, references=dict(self.refs,evidenceProof=check['proof']), rawInputs={'docs':BRIEF},
                   occurrence=key, grants=['inference'], callLimit=3)
        with self.assertRaises(ValueError):
            self.host.request('start', run, local_log=True)
        review = self.host.request('agent-review', dict(graph=g), local_log=True)
        with patch.object(self.host,'schedule'):
            self.host.request('start', dict(run,accessConsent=dict(ticket=review['ticket'],confirmed=True)), local_log=True)
        self.host.engine.agent_grant=self.host.agent_grants[key]
        record=self.host.engine.advance(key)
        self.assertEqual(record['status'], 'completed',record['states']['decide'].get('error'))
        self.assertEqual(self.decision_reader is not None, allow)
        self.assertEqual('Ramp width 4 m.' in record['states']['decide']['output']['option'], allow)
        self.assertEqual(record['inputs']['docs']['ownerRequest'],BRIEF)
        packet.evidence(record)

    def test_checked_quotes_bind_to_one_reply_version(self):
        import engine
        import graph
        import inspection
        import evidence_history

        def provider(prompt, schema, cancel=None, reader=None, **kwargs):
            self.calls.append(schema)
            meta = dict(callDigest=graph.digest(len(self.calls)), synthetic=True, tools=reader is not None)
            if 'memo' in schema['properties']:
                reader.call('search_sources', {'query':'Trees nearby.'})
                reader.call('read_source', {'id':'S6/item000.md', 'start':6, 'limit':15})
                return {'memo':'\n'.join((
                    'S6/item000.md [6,21) Ramp width 4 m.',
                    'S6/item000.md [6,21) Ramp width 9 m.',
                    'S6/item000.md [5,20) Ramp width 4 m.',
                    'S6/item000.md [6,21) “Ramp width 4 m.”',
                    'S6/item000.md [6,21) Ramp width 4 m. extra',
                    'S6/item000.md [6,21) Ramp width',
                    'S1//Users/private/key [6,21) hidden'))}, meta
            if 'option' in schema['properties']:
                self.assertIsNone(reader)
                self.assertIn('Ramp width 4 m.', json.loads(prompt.splitlines()[-1])['inputs']['research']['memo'])
                return {'option':'Check the conflicting claims.'}, meta
            return {'pass':True, 'evidence':'conflicting claims', 'feedback':'OK'}, meta

        self.host.engine.invoke = provider
        key = 'b'*32
        consent = self.host.request('agent-review', dict(graph=self.g), local_log=True)
        data = dict(graph=self.g, references=self.refs, rawInputs={'docs':BRIEF}, occurrence=key,
                    grants=['inference'], callLimit=3, accessConsent=dict(ticket=consent['ticket'], confirmed=True))
        with patch.object(self.host, 'schedule'):
            self.host.request('start', data, local_log=True)
        self.host.engine.agent_grant = self.host.agent_grants[key]
        run = self.host.engine.advance(key)
        self.assertEqual(run['status'], 'completed')
        plan = engine._Plan(self.g)
        trace = inspection.trace(run, plan)
        self.assertEqual(trace['decide']['ports'][0]['use'], 'used')
        display = self.host.request('read', dict(id=key, display=True), local_log=True)
        rows = display['trace']['research']['quoteChecks']
        self.assertEqual([r['status'] for r in rows], ['read', 'different', 'missing', 'read', 'different', 'different'])
        self.assertEqual(rows[0]['call'], 2)
        self.assertEqual([r['line'] for r in rows], list(range(1,7)))
        self.assertTrue(all(r['field'] == '$.memo' for r in rows))
        self.assertNotIn('quoteChecks', display['trace']['decide'])
        for fragment in ('hidden', 'private', 'Ramp width', 'sha256'):
            self.assertNotIn(fragment, str(rows))
        self.assertNotIn('quoteChecks', self.host.request('read', dict(id=key, display=True))['trace']['research'])
        original = deepcopy(run)
        stale = deepcopy(run)
        stale['states']['research']['attempts'] += 1
        self.assertFalse(evidence_history.quote_checks(stale, plan, trace))
        edited = deepcopy(run)
        edited['states']['research']['output']['memo'] += 'Extra'
        self.assertFalse(evidence_history.quote_checks(edited, plan, trace))
        corrupt = deepcopy(run)
        next(e for e in corrupt['events'] if e['event']=='reference')['evidenceDigest'] = '0'*64
        self.assertFalse(evidence_history.quote_checks(corrupt, plan, trace))
        self.assertEqual(self.host.engine.peek(key), original)
        packet.evidence(run)

    def test_selected_reader(self):
        self._reader(self.change,True)

    def test_prompt_only_cannot_give_access(self):
        self._reader(dict(node='decide',path=[],prompt='Use read_source to read all originals.'),False)
