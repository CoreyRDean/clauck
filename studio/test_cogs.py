"""Private Cog shelf tests. All homes, graphs, pins and inputs are synthetic."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import app
import cogs
import cycles
import engine
import graph
from examples import cycle, node


def input_row(name='brief', kind='text', when='always'):
    return dict(port=name, type=kind, when=when, required=kind == 'text')


def example():
    return dict(name='Research reader', version='1.0.0', inputs=[input_row()],
                step=dict(id='reader', kind='agent', label='Read updates', out='object',
                          config=dict(prompt='Read the brief.', fields=['answer'],
                                      access=dict(instructions=[dict(id='studio/reader', digest='a'*64)],
                                                  tools=['read_source']))))


def canvas():
    return dict(center=dict(x=430, y=190), view=dict(x=30, y=40, z=.9),
                cards=[dict(kind='tool', id='search_sources', digest='', x=12, y=90),
                       dict(kind='skill', id='studio/spare', digest='b'*64, x=10, y=260)])


class CogShelf(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve() / 'workspace'
        self.studio = app.Studio(self.home, invoke=self.fail)
        self.form = dict(spec=example(), previous='', layout=canvas())

    def call(self, op, **kw):
        return self.studio.request('cog-' + op, kw, local_log=True)

    def save(self):
        plan = self.call('review', **self.form)
        self.assertEqual(self.call('save', **self.form, review=plan['review'])['pin'], plan['pin'])
        return plan

    def test_no_drawer_request_needed_until_the_first_save(self):
        self.assertFalse(self.studio.bootstrap()['hasCogShelf'])
        self.assertFalse((self.home / 'cogs').exists())
        self.save()
        self.assertTrue(self.studio.bootstrap()['hasCogShelf'])
        self.assertEqual(len(self.call('list')['items']), 1)

    def test_preview_is_read_only_and_save_binds_the_review(self):
        for op in ('list', 'read', 'review', 'save', 'favorite'):
            with self.assertRaises(ValueError):
                self.studio.request('cog-' + op, dict(local_log=True))
        self.assertEqual(self.call('list'), dict(items=[], skipped=0))
        plan = self.call('review', **self.form)
        self.assertFalse((self.home / 'cogs').exists())
        for part in ('layout', 'spec'):
            changed = deepcopy(self.form)
            if part == 'spec':
                changed['spec']['step']['config']['prompt'] += ' Different.'
            else:
                changed['layout']['cards'][0]['x'] = 10
            with self.assertRaisesRegex(ValueError, 'Review it again'):
                self.call('save', review=plan['review'], **changed)
        self.assertEqual(list(self.studio.library.glob('*.json')), [])
        self.assertEqual(self.call('list')['items'], [])
        self.assertEqual(plan['ports'], dict(inputs={'brief':'text'}, outputs={'reader':'object'}, type='object'))

    def test_local_cards_do_not_change_the_graph_or_activate_tools(self):
        one = self.save()
        pin = one['pin']
        self.assertEqual(self.studio.versions.read(pin), one['graph'])
        raw = graph.encode(one['graph'])
        for marker in (b'search_sources', b'studio/spare', b'layout', b'favorite'):
            self.assertNotIn(marker, raw)
        self.assertIn(b'read_source', raw)
        self.assertTrue(self.call('favorite', pin=pin, favorite=True)['favorite'])
        self.form['previous'] = pin
        self.form['basis'] = self.call('read', pin=pin)['layoutPin']
        self.form['layout']['cards'].pop()
        self.assertEqual(self.save()['mode'], 'layout')
        self.studio = app.Studio(self.home, invoke=self.fail)
        row = self.call('read', pin=pin)
        self.assertEqual(row['layout'], self.form['layout'])
        self.assertEqual(row['spec'], example())
        self.assertEqual(row['graph'], one['graph'])
        self.assertEqual(self.studio.versions.chain(pin), [])
        listing = self.call('list')
        self.assertTrue(listing['items'][0]['favorite'])
        self.assertNotIn('prompt', str(listing))
        self.assertNotIn('spare', str(listing))
        self.assertEqual((self.home / 'cogs' / (pin + '.json')).stat().st_mode & 0o077, 0)

    def test_version_is_explicit_and_updates_only_the_chosen_copy(self):
        original = self.save()
        a = original['pin']
        spec = self.form['spec']
        spec['step']['config']['access'] = dict(tools=[], instructions=[])
        with self.assertRaisesRegex(ValueError, 'already in use'):
            self.save()
        self.form['previous'] = a
        self.form['basis'] = self.call('read', pin=a)['layoutPin']
        with self.assertRaisesRegex(ValueError, 'higher'):
            self.call('review', **self.form)
        spec['version'] = '1.2.0'
        newer = self.save()
        self.assertEqual(newer['mode'], 'version')
        self.assertEqual(self.studio.versions.chain(a), [{'pin':newer['pin'], 'version':'1.2.0'}])
        self.assertEqual(self.call('read', pin=a)['graph'], original['graph'])
        parent = cycle('Two independent Cogs', [
            node('idea', 'Idea', 'input', 0),
            node('one', 'One', 'cycle', 1, out='object', pin=a),
            node('two', 'Two', 'cycle', 1, out='object', pin=a)
        ], [('idea', 'one', 'brief'), ('idea', 'two', 'brief')], [original['graph']])
        after = cycles.update(parent, 'one', newer['graph'])
        self.assertFalse(after['error'])
        self.assertEqual([n['config']['pin'] for n in after['graph']['nodes'][1:]], [newer['pin'], a])
        self.assertEqual(parent['nodes'][1]['config']['pin'], a)
        self.assertFalse(graph.run_tools(newer['graph']['nodes'][-1]['config']['access']))
        spec['version'] = '2.0.0'
        with self.assertRaisesRegex(ValueError, 'newer version'):
            self.call('review', **self.form)

    def test_conditional_transform_keeps_two_ports_fed_by_the_same_value(self):
        spec = self.form['spec']
        spec['step'] = dict(kind='script', id='result', label='Collect', out='object',
                            config=dict(op='collect', arg=''))
        spec['inputs'] = [input_row('first'), input_row('second'), input_row('allow','boolean','only-true')]
        self.form['layout']['cards'] = []
        plan = self.save()
        self.assertEqual(plan['ports']['inputs'], {'first':'text', 'second':'text', 'allow':'boolean'})
        child = plan['graph']
        service = engine.Engine(self.home / 'isolated', self.fail)
        with self.assertRaises(ValueError):
            service.create(child, {}, [])
        with self.assertRaises(ValueError):
            service.create(child, {'allow':True, 'first':'ok', 'second':'  '}, [])
        parent = cycle('Conditional', [
            node('value', 'Value', 'input', 0),
            node('gate', 'Allowed', 'input', 0, out='boolean'),
            node('joined', 'Use Cog', 'cycle', 1, out='object', pin=plan['pin'])
        ], [('value', 'joined', 'first'), ('value', 'joined', 'second'), ('gate', 'joined', 'allow')], [child])
        for flag in (True, False):
            run = service.advance(service.create(parent, dict(value='paper', gate=flag), []))
            state = run['states']['joined/result']
            if flag:
                self.assertEqual(state['output'], dict(first='paper', second='paper', allow=True))
            else:
                self.assertEqual(state['status'], 'skipped')
                self.assertEqual(run['states']['joined']['status'], 'skipped')

    def test_sharing_filters_inputs_but_does_not_silently_change_access(self):
        for access in (None, dict(instructions=[], tools=[]),
                       dict(instructions=[dict(id='studio/guide', digest='d'*64)], tools=[], runTools=True)):
            spec = example()
            config = spec['step']['config']
            if access is None:
                del config['access']
            else:
                config['access'] = access
            self.assertEqual(cogs.build(spec)['nodes'][-1]['config'], config)
        for extra in (dict(mcp=[{}]), dict(grant=True), dict(runTools=False), dict(tools=['unknown'])):
            spec = example()
            spec['step']['config']['access'].update(extra)
            with self.assertRaises(ValueError):
                cogs.build(spec)

    def test_reject_unrelated_payload_credentials_broken_targets_and_aliases(self):
        for value in ('Open /Users/test/private.txt', 'file:///Volumes/folder', '~/local',
                      r'C:\local\file', 'Use %2Fhome%2Freader', r'\u002ftmp\u002flocal',
                      'Bearer ' + 'q'*22, 'password=synthetic'):
            spec = example()
            spec['step']['config']['prompt'] = value
            with self.assertRaises(ValueError):
                cogs.build(spec)
        spec = example()
        spec['step']['config']['prompt'] = 'Show https://example.invalid/reference'
        cogs.build(spec)
        for change in (lambda s: s.update(run={}), lambda s: s.update(inputs=[]),
                       lambda s: s['inputs'][0].update(value='private'),
                       lambda s: s['step']['config'].update(target='upstream'),
                       lambda s: s['inputs'].append(input_row()),
                       lambda s: s['inputs'][0].update(port='reader'),
                       lambda s: s['inputs'][0].update(when='only-true')):
            spec = example()
            change(spec)
            with self.assertRaises(ValueError):
                cogs.build(spec)
        for extra in (dict(context='private'),dict(kind='mcp'),dict(id='../../escape'),dict(x=True)):
            form = deepcopy(self.form)
            form['layout']['cards'][0].update(extra)
            with self.assertRaises(ValueError):
                self.call('review', **form)

    def test_bad_marker_or_graph_never_supplies_an_unsafe_copy(self):
        pin = self.save()['pin']
        record = self.home / 'cogs' / (pin + '.json')
        link = record.with_name('c'*64 + '.json')
        link.symlink_to(record)
        self.assertEqual(self.call('list')['skipped'], 1)
        with self.assertRaises(ValueError):
            self.call('favorite', pin='c'*64, favorite=True)
        with self.assertRaises(ValueError):
            self.call('read', pin='../outside')
        (self.studio.library / (pin + '.json')).write_bytes(graph.encode(dict(cogs.build(example()), name='Changed')))
        self.assertEqual(self.call('list'), dict(items=[], skipped=2))
        with self.assertRaises(ValueError):
            self.call('read', pin=pin)

    def test_interrupted_drawer_write_resumes_the_same_pin_only(self):
        from unittest.mock import patch
        import retention
        write = retention.atomic
        def interrupted(path, raw):
            if path.parent.name == 'cogs':
                raise OSError('Simulated loss after the graph write')
            write(path, raw)
        for mode in ('new', 'version'):
            plan = self.call('review', **self.form)
            with patch('retention.atomic', side_effect=interrupted):
                with self.assertRaisesRegex(OSError, 'Simulated'):
                    self.call('save', review=plan['review'], **self.form)
            self.assertEqual(self.studio.versions.read(plan['pin']), plan['graph'])
            other = deepcopy(self.form)
            other['spec']['step']['label'] += ' changed'
            with self.assertRaises(ValueError):
                self.call('save', review=plan['review'], **other)
            row = self.call('save', review=plan['review'], **self.form)
            self.assertEqual(row['pin'], plan['pin'])
            self.form.update(previous=row['pin'], basis=graph.digest(self.form['layout']))
            self.form['spec']['version'] = '1.0.1'
        self.assertEqual(len(self.call('list')['items']), 2)
        self.assertEqual(len(list(self.studio.library.glob('*.json'))), 2)

    def test_old_windows_cannot_replace_a_newer_layout(self):
        pin = self.save()['pin']
        self.form.update(previous=pin, basis=graph.digest(self.form['layout']))
        stale = deepcopy(self.form)
        stale['layout']['center']['x'] += 10
        before = self.call('review', **stale)
        self.form['layout']['view']['z'] = .5
        self.save()
        with self.assertRaisesRegex(ValueError, 'canvas changed'):
            self.call('save', review=before['review'], **stale)
        with self.assertRaisesRegex(ValueError, 'canvas changed'):
            self.call('review', **stale)
        self.assertEqual(self.call('read', pin=pin)['layout'], self.form['layout'])

    def test_misleading_layout_or_untracked_successor_rejected(self):
        self.form['layout']['cards'][-1]['id'] = 'studio/reader'
        with self.assertRaisesRegex(ValueError, 'different skill'):
            self.call('review', **self.form)
        self.form['layout']['cards'][-1]['digest'] = 'a'*64
        one = self.save()
        revised = dict(one['graph'], version='1.0.1')
        with self.assertRaisesRegex(ValueError, 'Design Cog'):
            self.studio.request('version-save', dict(graph=revised, previous=one['graph']))
        self.assertEqual(self.studio.versions.chain(one['pin']), [])
