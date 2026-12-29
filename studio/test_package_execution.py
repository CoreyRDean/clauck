"""Offline checks for packaged branches, preserved exits and user decisions."""
from pathlib import Path
import tempfile
import unittest

import cycles
import engine
import graph
from examples import cycle, node


class PackageBranchEquivalence(unittest.TestCase):
    def test_tapped_text_numeric_consumer_and_boolean_terminal(self):
        original = cycle('Summary', [
            node('raw', 'Raw text', 'input', 0),
            node('tidy', 'Trim', 'script', 1, op='trim', arg=''),
            node('size', 'Length', 'script', 2, out='number', op='count', arg=''),
            node('ready', 'Ready', 'script', 2, 320, 'boolean', op='equals', arg='go'),
            node('report', 'Report', 'script', 3, out='object', op='collect', arg=''),
        ], [('raw', 'tidy'), ('tidy', 'size'), ('tidy', 'ready'),
            ('tidy', 'report', 'label'), ('size', 'report', 'characters')])
        before = graph.encode(original)
        package = cycles.extract(original, ['ready', 'size', 'tidy'], 'Measure')
        parent = graph.loads(graph.encode(package['graph']))
        self.assertEqual(graph.interface(original), graph.interface(parent))
        self.assertEqual(package['ports']['outputs'],
                         {'exit_tidy': 'text', 'size': 'number', 'ready': 'boolean'})
        self.assertEqual(package['ports']['type'], 'object')

        wire = next(e for e in parent['edges'] if e['port'] == 'characters')
        self.assertEqual(wire['outlet'], 'size')
        wire['outlet'] = 'ready'
        with self.assertRaisesRegex(ValueError, 'wire type must match output'):
            graph.validate(parent)
        wire['outlet'] = 'size'
        graph.validate(parent)

        with tempfile.TemporaryDirectory() as folder:
            runner = engine.Engine(Path(folder) / 'runs', None)
            for raw, label, count, ready in [('  go ', 'go', 2, True), ('   ', '', 0, False)]:
                with self.subTest(raw=raw):
                    expected = {'ready': ready, 'report': {'label': label, 'characters': count}}
                    for flow in (original, parent):
                        run = runner.advance(runner.create(flow, {'raw': raw}, []))
                        self.assertEqual(run['status'], 'completed')
                        actual = {key: run['states'][key]['output'] for key in expected}
                        # JSON distinguishes false from zero in the empty input case.
                        self.assertEqual(graph.encode(actual), graph.encode(expected))
                        if flow is parent:
                            exits = run['states'][package['id']]['output']
                            expected_exits = {'exit_tidy': label, 'size': count, 'ready': ready}
                            self.assertEqual(graph.encode(exits), graph.encode(expected_exits))
        self.assertEqual(graph.encode(original), before)


class PackageHumanDecision(unittest.TestCase):
    def test_packaged_gate_preserves_candidate_and_decision(self):
        original = cycle('Review a title', [
            node('raw', 'Title', 'input', 0),
            node('clean', 'Trim spaces', 'script', 1, op='trim', arg=''),
            node('gate', 'Review title', 'human', 2, prompt='Use this title?'),
            node('headline', 'Uppercase', 'script', 3, op='upper', arg=''),
        ], [('raw', 'clean'), ('clean', 'gate'), ('gate', 'headline')])
        extracted = cycles.extract(original, ['clean', 'gate'], 'Review')
        packaged = graph.validate(graph.loads(graph.encode(extracted['graph'])))
        self.assertEqual(graph.interface(packaged), graph.interface(original))
        with tempfile.TemporaryDirectory() as folder:
            runner = engine.Engine(Path(folder) / 'runs', None)
            for flow, gate in [(original, 'gate'), (packaged, extracted['id'] + '/gate')]:
                for command in ('approve', 'reject'):
                    with self.subTest(gate=gate, command=command):
                        key = runner.create(flow, {'raw': '  Blue sky  '}, [])
                        waiting = runner.advance(key)
                        state = waiting['states'][gate]
                        self.assertEqual(waiting['status'], 'waiting')
                        self.assertEqual(state['candidate'], 'Blue sky')
                        self.assertNotIn('output', waiting['states']['headline'])
                        token = state['token']
                        stale = ('0' if token[0] != '0' else '1') + token[1:]
                        with self.assertRaises(ValueError):
                            runner.action(key, command, gate, stale)
                        self.assertEqual(runner.read(key), waiting)
                        runner.action(key, command, gate, token)
                        if command == 'approve':
                            runner.advance(key)
                        final = runner.read(key)
                        self.assertNotIn('token', final['states'][gate])
                        decisions = [(e['event'], e['node']) for e in final['events']
                                     if e['event'] in ('approve', 'reject')]
                        self.assertEqual(decisions, [(command, gate)])
                        result = final['states']['headline']
                        if command == 'approve':
                            self.assertEqual(final['status'], 'completed')
                            self.assertEqual(result['output'], 'BLUE SKY')
                        else:
                            self.assertEqual(final['status'], 'rejected')
                            self.assertEqual(result['status'], 'cancelled')
                            self.assertNotIn('output', result)


class BranchRevision(unittest.TestCase):
    def test_failed_review_revises_only_its_target_after_extraction(self):
        flow = cycle('Two drafts', [
            node('source', 'Source', 'input', 0),
            node('side', 'Separate', 'agent', 1, out='object', prompt='Keep.', fields=['aside']),
            node('draft', 'Draft', 'agent', 1, out='object', prompt='Write.', fields=['title']),
            node('judge', 'Check', 'review', 2, out='object', target='draft', criteria=['Clear title']),
            node('title', 'Title', 'script', 3, op='field', arg='title'),
        ], [('source', 'draft'), ('source', 'side'), ('draft', 'judge'), ('judge', 'title')])
        package = cycles.extract(flow, ['draft', 'judge'], 'Reviewed draft')
        for candidate, prefix in [(flow, ''), (package['graph'], package['id'] + '/')]:
            with self.subTest(prefix=prefix), tempfile.TemporaryDirectory() as folder:
                drafts, reviews, other = [], [], []

                def invoke(prompt, schema, cancel):
                    props = schema['properties']
                    if 'aside' in props:
                        other.append(prompt)
                        return {'aside': 'Keep'}, {}
                    if 'title' in props:
                        drafts.append(prompt)
                        return {'title': 'Revised' if len(drafts) > 1 else 'Initial'}, {}
                    reviews.append(prompt)
                    return {'pass': len(reviews) > 1, 'evidence': 'Revised' if len(reviews) > 1 else 'Initial',
                            'feedback': 'Clarify the heading.'}, {}

                service = engine.Engine(Path(folder), invoke)
                rid = service.create(candidate, {'source': 'Sample'}, ['inference'])
                failed = service.advance(rid)
                self.assertEqual(failed['status'], 'failed')
                judge = prefix + 'judge'
                token = failed['states'][judge]['token']
                self.assertNotIn('output', failed['states']['title'])
                self.assertEqual(failed['states']['side']['output'], {'aside': 'Keep'})
                self.assertIn('Initial', reviews[0])
                with self.assertRaises(ValueError):
                    service.action(rid, 'revise', judge, token + 'x')
                self.assertEqual(service.read(rid), failed)
                service.action(rid, 'revise', judge, token)
                done = service.advance(rid)
                self.assertEqual(done['status'], 'completed')
                self.assertEqual((len(drafts), len(reviews), len(other)), (2, 2, 1))
                self.assertIn('Clarify the heading.', drafts[1])
                self.assertIn('Revised', reviews[1])
                self.assertEqual(done['states']['title']['output'], 'Revised')
                self.assertEqual(done['states']['side']['output'], {'aside': 'Keep'})
                self.assertEqual(done['states'][judge]['target_version'],
                                 done['states'][prefix + 'draft']['version'])


class CycleCheckRetry(unittest.TestCase):
    def test_check_at_either_side_of_package_boundary(self):
        source = cycle('Check branch', [
            node('raw', 'Raw', 'input', 0),
            node('clean', 'Clean', 'script', 1, op='trim', arg=''),
            node('verify', 'Check label', 'check', 2, op='contains', arg='M'),
            node('finish', 'Finish', 'script', 3, out='object', op='fixture',
                 arg='{"Mint":{"label":"MINT"}}'),
            node('size', 'Length', 'script', 2, 340, out='number', op='count', arg=''),
        ], [('raw', 'clean'), ('clean', 'verify'), ('verify', 'finish'), ('clean', 'size')])
        for selected in ([], ['clean'], ['clean', 'verify']):
            with self.subTest(selected=selected), tempfile.TemporaryDirectory() as root:
                package = cycles.extract(source, selected, 'Normalize') if selected else None
                flow = package['graph'] if package else source
                check = package['id'] + '/verify' if 'verify' in selected else 'verify'
                service = engine.Engine(root, None)
                rid = service.create(flow, {'raw': ' Sage '}, [])
                run = service.advance(rid)
                completed = run['states']['size']
                self.assertEqual(completed['output'], 4)
                service = engine.Engine(root, None)
                for attempt in range(3):
                    states = run['states']
                    self.assertEqual(run['status'], 'failed')
                    self.assertEqual(states[check]['status'], 'failed')
                    self.assertEqual(states[check]['error'], 'Check label failed')
                    self.assertEqual(states[check]['retries'], attempt)
                    self.assertNotIn('output', states[check])
                    self.assertEqual(states['finish']['status'], 'ready')
                    self.assertNotIn('output', states['finish'])
                    self.assertEqual(states['size'], completed)
                    seq = run['events'][-1]['seq']
                    with self.assertRaisesRegex(ValueError, 'attempt changed'):
                        service.action(rid, 'retry', check, expected=seq - 1)
                    self.assertEqual(service.read(rid), run)
                    if attempt == 2:
                        with self.assertRaisesRegex(ValueError, 'retry limit'):
                            service.action(rid, 'retry', check, expected=seq)
                        self.assertEqual(service.read(rid), run)
                        break
                    service.action(rid, 'retry', check, expected=seq)
                    run = service.advance(rid)
                missing = service.advance(service.create(flow, {'raw': ' Moss '}, []))
                self.assertEqual(missing['status'], 'failed')
                self.assertEqual(missing['states'][check]['output'], 'Moss')
                self.assertEqual(missing['states']['finish']['error'], 'Missing offline fixture')
                self.assertNotIn('output', missing['states']['finish'])
                fresh = service.advance(service.create(flow, {'raw': ' Mint '}, []))
                self.assertEqual(fresh['status'], 'completed')
                self.assertEqual(fresh['states']['finish']['output'], {'label': 'MINT'})
                self.assertEqual(service.read(rid), run)


class NamedReturns(unittest.TestCase):
    def test_named_returns_do_not_repeat_a_decision_or_a_check(self):
        original = cycle('Prepare title', [
            node('raw', 'Raw', 'input', 0),
            node('clean', 'Trim', 'script', 1, op='trim', arg=''),
            node('title', 'Title', 'script', 2, op='upper', arg=''),
            node('gate', 'Approve', 'human', 3, prompt='Publish?'),
            node('verify', 'Check title', 'check', 3, op='nonempty', arg=''),
            node('size', 'Length', 'script', 3, out='number', op='count', arg=''),
            node('tag', 'Tag', 'script', 3, op='lower', arg=''),
        ], [('raw', 'clean'), ('clean', 'title'), ('title', 'gate'), ('title', 'verify'),
            ('title', 'size'), ('title', 'tag')])
        packaged = cycles.extract(original, [n['id'] for n in original['nodes'][1:]], 'Process')
        expected = {'gate': 'BLUE', 'verify': 'BLUE', 'size': 4, 'tag': 'blue'}
        for flow, prefix in [(original, ''), (packaged['graph'], packaged['id'] + '/')]:
            with self.subTest(prefix=prefix), tempfile.TemporaryDirectory() as folder:
                service = engine.Engine(Path(folder), None)
                key = service.create(flow, {'raw': ' Blue '}, [])
                run = service.advance(key)
                gate = prefix + 'gate'
                self.assertEqual(run['status'], 'waiting')
                self.assertEqual([k for k, v in run['states'].items() if v['status'] == 'waiting'], [gate])
                service.action(key, 'approve', gate, run['states'][gate]['token'])
                final = service.advance(key)
                self.assertEqual(final['status'], 'completed')
                self.assertEqual({k: final['states'][k]['output'] for k in expected}, expected)
                self.assertEqual([e['node'] for e in final['events'] if e['event'] == 'approve'], [gate])
                completions = [e['node'] for e in final['events'] if e['event'] == 'completed']
                self.assertEqual(completions.count(prefix + 'verify'), 1)
                if prefix:
                    returns = [n for n in flow['nodes'] if n['id'] in expected]
                    self.assertEqual(len(returns), len(expected))
                    for n in returns:
                        self.assertEqual(n['kind'], 'script')
                        self.assertEqual(n['config'], {'op': 'identity', 'arg': ''})
                    self.assertEqual(final['states'][packaged['id']]['output'], expected)
                    self.assertEqual(len(final['states']), 13)
