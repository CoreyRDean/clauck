"""Exercise the manual form API against disposable Studio journals."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import examples
import graph


class ManualForms(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.studio = self.open_window()
        cycle = examples.compare()
        choose, settings = (n['config'] for n in cycle['nodes'] if n['kind'] == 'human')
        pick = choose['form']['fields'][0]
        choose['form']['fields'].extend([
            dict(pick, id='keep', label='Keep which drafts?', kind='multiple'),
            dict(pick, id='title', label='Title', kind='text', source='/left', options=[]),
            dict(pick, id='data', label='Metadata', kind='object', options=[]),
            dict(pick, id='tags', label='Tags', kind='array', options=[]),
        ])
        for config, ports in ((choose, ['left', 'right']), (settings, ['right'])):
            result = self.studio.request('form', dict(form=config['form'], ports=ports))
            self.assertEqual(result['digest'], graph.digest(config['form']))
            config['form'] = result['form']
        start = self.studio.request('start', dict(graph=cycle, grants=[],
                                    rawInputs=dict(left='Original', right='Second')))
        self.rid = start['id']
        self.studio.wait_for_work()
        self.assertEqual(self.pending(), {'choose', 'settings'})

    def open_window(self):
        window = app.Studio(self.home, self.fail)
        self.addCleanup(window.stop)
        return window

    def pending(self):
        inbox = self.studio.request('inbox', {})
        self.assertEqual(inbox['warnings'], [])
        return {item['node'] for item in inbox['items']}

    def ticket(self, node):
        item = next(i for i in self.studio.request('inbox', {})['items'] if i['node'] == node)
        ref = dict(id=self.rid, node=node, token=item['token'])
        view = self.studio.request('decision', ref)
        return dict(ref, candidate=view['digest'], draftVersion=view['draftVersion'])

    def review(self, ticket, raw):
        data = dict(ticket, raw=raw)
        preview = self.studio.request('preview-answers', data)
        return dict(data, command='respond', answerDigest=preview['digest'])

    def read(self):
        return self.studio.request('read', dict(id=self.rid))

    def test_draft_controls_reject_unrepresentable_values_without_losing_edits(self):
        choice = self.ticket('choose')
        settings = self.ticket('settings')
        unfinished = dict(values=dict(data='{"draft":', keep=[], pick=None), note='Private')
        choice.update(self.studio.request('defer', dict(choice, draft=unfinished)))
        for ticket, values in [(choice, dict(keep=['left', 'left'])),
                               (choice, dict(keep=['missing'])),
                               (choice, dict(pick=['left'])),
                               (choice, dict(title=False)),
                               (settings, dict(includeTitle='false')),
                               (settings, dict(width=True))]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.studio.request('defer', dict(ticket, draft=dict(values=values, note='')))
        self.assertEqual(self.studio.request('decision', choice)['draft'], unfinished)
        self.assertEqual(self.studio.request('decision', settings)['draft'], {})

    def test_concurrent_windows_submit_independent_answers_once(self):
        other = self.open_window()
        answer = self.review(self.ticket('choose'), dict(title='Edited', feedback='First\nSecond',
                             pick='left', keep=['left'], data='{}', tags='[]'))
        style = self.review(self.ticket('settings'), dict(includeTitle=True, width=''))
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(self.studio.request, 'action', answer)
            second = pool.submit(other.request, 'action', style)
            first.result()
            second.result()
        for window in (self.studio, other):
            window.wait_for_work()
        done = self.read()
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(self.pending(), set())
        self.assertCountEqual([e['node'] for e in done['events'] if e['event'] == 'respond'],
                              ['choose', 'settings'])
        self.assertEqual(done['states']['record']['attempts'], 1)
        self.assertIsNone(done['states']['record']['output']['settings']['width'])

    def test_stop_retires_both_tickets(self):
        choice = self.ticket('choose')
        style = self.review(self.ticket('settings'), dict(includeTitle=False, width='42'))
        self.open_window().request('action', dict(id=self.rid, command='cancel'))
        self.assertEqual(self.pending(), set())
        with self.assertRaises(ValueError):
            self.studio.request('decision', choice)
        with self.assertRaises(ValueError):
            self.studio.request('action', style)
        with self.assertRaises(ValueError):
            self.studio.request('action', dict(id=self.rid, command='resume'))
        self.assertEqual(self.read()['status'], 'cancelled')

    def test_answers_survive_restart_and_interrupted_join(self):
        choice = self.ticket('choose')
        settings = self.ticket('settings')
        raw = dict(title='Edited', feedback='', pick='right', keep=['right', 'left'],
                   data='{"count":0,"open":false}', tags='[null,"art",2]')
        draft = dict(values=raw, note='Private')
        saved = self.studio.request('defer', dict(choice, draft=draft))
        self.studio.stop()
        self.studio = self.open_window()
        restored = self.studio.request('decision', choice)
        self.assertEqual(restored['draft'], draft)
        self.assertEqual(restored['candidate']['inputs']['left'], 'Original')
        choice.update(saved)
        answer = self.review(choice, restored['draft']['values'])
        style = self.review(settings, dict(includeTitle=False, width='0.0'))
        before = self.read()
        for changed in [dict(token=settings['token']), dict(candidate=settings['candidate']),
                        dict(raw=dict(raw, title='Unreviewed')), dict(raw=dict(raw, data='{"x":1,"x":2}'))]:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.studio.request('action', dict(answer, **changed))
        self.assertEqual(self.read(), before)
        other = self.open_window()
        other.request('action', style)
        other.wait_for_work()
        self.assertEqual(self.pending(), {'choose'})
        with self.assertRaises(ValueError):
            self.studio.request('action', style)

        # Interrupt the deterministic collector after its dispatch was journaled.
        with patch.object(self.studio.engine, '_execute', side_effect=RuntimeError('lost worker')):
            self.studio.request('action', answer)
            self.studio.wait_for_work()
        held = self.read()
        self.assertEqual(held['states']['record']['status'], 'running')
        self.assertEqual(self.pending(), set())
        self.studio.stop()
        self.studio = self.open_window()
        self.studio.request('recover', dict(id=self.rid, checkpoint=held['needsRecovery']))
        self.studio.request('action', dict(id=self.rid, command='pause'))
        paused = self.read()
        self.assertEqual(paused['status'], 'paused')
        with self.assertRaises(ValueError):
            self.studio.request('action', dict(id=self.rid, command='resume', expected=held['events'][-1]['seq']))
        self.studio.request('action', dict(id=self.rid, command='resume', expected=paused['events'][-1]['seq']))
        self.studio.wait_for_work()
        done = self.read()
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(self.pending(), set())
        self.assertEqual([e['node'] for e in done['events'] if e['event'] == 'respond'], ['settings', 'choose'])
        expected = dict(choose=dict(raw, feedback=None, data=dict(count=0, open=False), tags=[None, 'art', 2]),
                        settings=dict(includeTitle=False, width=0.0))
        self.assertEqual(graph.encode(done['states']['record']['output']), graph.encode(expected))
        self.assertNotIn('Private', str(done))


if __name__ == '__main__':
    unittest.main()
