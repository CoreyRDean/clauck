"""A large example must do real local work and never imply an approval or an AI result."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import app
import engine
import examples
import graph
import inspection
import packet
import rehearsal
import showcase

# These portable examples deliberately require no executable code.
PORTABLE_KINDS = {'input', 'agent', 'review', 'human', 'cycle', 'repeat', 'script', 'loop', 'check'}

SAMPLES = Path(__file__).resolve().parents[1] / 'examples' / 'studio'


def sample(name):
    return graph.loads((SAMPLES / (name + '.json')).read_bytes())


class Festival(unittest.TestCase):
    def setUp(self):
        self.cycle, self.sample = showcase.example()
        self.inputs = sample('inputs/festival-dispatch')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.trap = Mock(side_effect=AssertionError('No provider in the offline example'))
        self.addCleanup(self.trap.assert_not_called)

    def test_discovery_and_portable_graphs(self):
        host = app.Studio(self.home, self.trap)
        self.addCleanup(host.stop)
        rows = host.request('graph-list', {})['items']
        entry, = [row for row in rows if row['name'] == showcase.NAME]
        self.assertEqual(entry['sample']['inputs'], self.inputs)
        self.assertEqual(host.request('graph-read', dict(pin=entry['pin']))['graph'], self.cycle)
        self.assertEqual(sample('festival-dispatch'), self.cycle)
        self.assertEqual(sample('festival-dispatch-ai'), showcase.festival(editorial=True))
        self.assertEqual(graph.effects(self.cycle), [])
        plan = inspection.summary(self.cycle)
        self.assertEqual((len(self.cycle['nodes']), plan['expanded'], plan['turns']), (78, 246, 0))
        self.assertEqual(plan['inputAliases'], [])
        self.assertFalse(list(host.runs.iterdir()))
        graphs = [self.cycle, *self.cycle['packages'].values()]
        nodes = [n for g in graphs for n in g['nodes']]
        self.assertFalse(graph.has_program(self.cycle))
        self.assertEqual({n['kind'] for n in nodes}, PORTABLE_KINDS)
        self.assertEqual({n['out'] for n in nodes}, set(graph.TYPES))
        for g in graphs:
            for i, n in enumerate(g['nodes']):
                for m in g['nodes'][:i]:
                    self.assertTrue(abs(n['x']-m['x']) >= 240 or abs(n['y']-m['y']) >= 160)
        bundled = [(g, meta) for g, meta in examples.entries() if g['name'].startswith(showcase.NAME)]
        self.assertEqual(bundled, [(self.cycle, self.sample), showcase.example(editorial=True)])
        ai, = [row for row in rows if row['name'] == sample('festival-dispatch-ai')['name']]
        self.assertIn('3 model attempts', ai['sample']['summary'])
        self.assertIn('Codex', ai['sample']['summary'])
        self.assertNotIn(sample('festival-dispatch-parallel-ai')['name'], [row['name'] for row in rows])

    def test_offline_cards_switch_all_venues_and_require_a_real_approval_when_requested(self):
        service = engine.Engine(self.home, self.trap)
        for rain in (False, True):
            rid = service.create(self.cycle, dict(self.inputs, rain=rain, ask=rain), [], call_limit=0)
            run = service.advance(rid)
            if rain:
                self.assertEqual(run['status'], 'waiting')
                self.assertNotIn('output', run['states']['packet'])
                service.action(rid, 'approve', 'approval', run['states']['approval']['token'])
                run = service.advance(rid)
            else:
                self.assertEqual(run['states']['approval']['status'], 'skipped')
            self.assertEqual(run['status'], 'completed')
            self.assertEqual(run['callBudget']['used'], 0)
            states = run['states']
            result = states['packet']['output']
            docs = result['documents']
            self.assertEqual(docs['Festival.txt'], self.inputs['festival'])
            cards = docs['Crew-cards.md']
            self.assertEqual(cards.count('□'), 96)
            for team, shift, dry, wet, task, roles in showcase.STATIONS:
                self.assertEqual(cards.count(f'## {team} · {shift} · {wet if rain else dry}\n{task}'), 4)
                self.assertNotIn(dry if rain else wet, cards)
                self.assertEqual(states[team.lower()+'Card/count']['output'], len(roles))
            self.assertEqual(states['ticketsCopies:2/pair']['output'].count('## Tickets'), 4)
            final = next(n for n in self.cycle['nodes'] if n['id']=='packet')
            _, raw = packet.documents(dict(heading=docs['Festival.txt'], sheets=cards), final['config']['arg'])
            self.assertEqual(packet.verify(raw, result['sha256'])['Crew-cards.md'], cards.encode())

    def test_edited_roster_stops_at_the_exact_child(self):
        venue = next(n for n in self.cycle['nodes'] if n['id']=='booksVenue')
        places = graph.loads(venue['config']['arg'])
        places['outdoor']['roles'] = []
        venue['config']['arg'] = graph.encode(places).decode()
        result = rehearsal.preview(self.cycle, self.inputs)
        steps = {s['id']: s for s in result['steps']}
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(steps['booksCard']['status'], 'blocked')
        self.assertIn('Check the roster', steps['booksCard']['reason'])
        self.assertNotIn('output', steps['packet'])
        self.assertEqual(steps['ticketsCheck']['status'], 'completed')

    def test_ai_is_opt_in_and_a_rehearsal_reply_cannot_pass_review(self):
        ai = sample('festival-dispatch-ai')
        self.assertEqual(graph.effects(ai), ['inference'])
        self.assertEqual(inspection.summary(ai)['turns'], 3)
        service = engine.Engine(self.home, self.trap)
        with self.assertRaisesRegex(ValueError, 'grants'):
            service.create(ai, self.inputs, [])
        report = rehearsal.preview(ai, self.inputs, samples={'edit': {'heading': 'Willow Festival'}})
        rows = {s['id']: s for s in report['steps']}
        self.assertEqual(rows['edit']['status'], 'simulated')
        self.assertEqual(rows['critic']['status'], 'blocked')
        self.assertEqual(report['status'], 'blocked')
        self.assertNotIn('output', rows['packet'])
        heading = next(n for n in self.cycle['nodes'] if n['id']=='heading')
        heading['config']['limit'] = 1
        self.assertEqual(graph.effects(graph.validate(self.cycle)), ['inference'])
        self.assertEqual(inspection.summary(self.cycle)['turns'], 3)

    def test_parallel_download_runs_exactly_twelve_agent_review_pairs_then_waits(self):
        g = sample('festival-dispatch-parallel-ai')
        inputs = sample('inputs/festival-dispatch-parallel-ai')
        self.assertEqual(g, showcase.parallel_ai())
        self.assertEqual({n['kind'] for n in g['nodes']}, PORTABLE_KINDS)
        plan = inspection.summary(graph.validate(g))
        self.assertEqual((len(g['nodes']), len(g['edges']), plan['expanded'], plan['turns']), (113,136,249,24))
        self.assertEqual(len(plan['gates']), 1)
        self.assertFalse(plan['inputAliases'])

        def answer(prompt, schema, cancel):
            self.assertLess(len(prompt.encode()), 65536)
            request = graph.loads(prompt.splitlines()[-1])
            if 'artifact' in request:
                station = request['sources']['inputs']['station']
                cue = request['artifact']['cue']
                supported = all(station[k] in cue for k in ('team', 'shift', 'task', 'venue'))
                return {'pass': supported, 'evidence': station['venue'],
                        'feedback': 'Compared the four source fields.'}, {'simulated': True}
            station = request['inputs']['station']
            cue = '{team}: {task} at {venue} by {shift}.'.format(**station)
            return {'cue': cue}, {'simulated': True}

        replies = Mock(side_effect=answer)
        service = engine.Engine(self.home, replies)
        with self.assertRaisesRegex(ValueError, 'grants'):
            service.create(g, inputs, [])
        replies.assert_not_called()
        rid = service.create(g, inputs, ['inference'], call_limit=24)
        run = service.advance(rid)
        self.assertEqual(run['status'], 'waiting')
        self.assertNotIn('output', run['states']['packet'])
        self.assertEqual(run['callBudget']['used'], 24)
        gate = run['states']['approval']
        for team, shift, dry, wet, task, roles in showcase.STATIONS:
            for key in ('Draft', 'Review', 'Check', 'Source', 'Boxes'):
                self.assertEqual(run['states'][team.lower()+key]['status'], 'completed')
            cue = f'{team}: {task} at {dry} by {shift}.'
            self.assertEqual(gate['candidate'].count(cue), 4)
        with self.assertRaisesRegex(ValueError, 'stale'):
            service.action(rid, 'approve', 'approval', 'obsolete')
        service.action(rid, 'approve', 'approval', gate['token'])
        final = service.advance(rid)
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(replies.call_count, 24)
        self.assertEqual(final['states']['packet']['output']['documents']['Crew-cards.md'], gate['candidate'])
