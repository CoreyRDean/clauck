"""Executable branch extraction, version lineage and independent exit tests."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import app
import builder
import cycles
import engine
import examples
from examples import cycle, node
import graph
import packet


def step(key, op='identity', kind='text', arg=''):
    return node(key, key, 'script', 1, out=kind, op=op, arg=arg)


def branch():
    return cycle('Branches', [
        node('flag', 'Ready?', 'input', 0, out='boolean'),
        node('text', 'Text', 'input', 0),
        node('wait', 'Confirm', 'human', 1, out='boolean', prompt='Confirm?'),
        step('clean', 'trim'), step('sent', kind='boolean'), step('length', 'count', 'number'),
    ], [('flag', 'wait', 'ready', 'true'), ('text', 'clean'), ('wait', 'sent'), ('clean', 'length')])


class Extract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.e = engine.Engine(self.home / 'test', None)

    def exercise(self, g, **values):
        key = self.e.create(g, values, [])
        return self.e.advance(key)

    def replay(self, r):
        raw = packet.evidence(r)
        self.assertEqual(packet.evidence(graph.loads(packet.verify(raw, packet.sha(raw))['journal.json'])), raw)

    def test_multiple_inputs_selected_outlet_does_not_wait_or_inherit_decision(self):
        g = branch()
        before = graph.encode(g)
        a = cycles.extract(g, ['clean', 'wait'], 'Parallel')
        self.assertEqual(before, graph.encode(g))
        self.assertEqual(a['ports']['inputs'], {'flag': 'boolean', 'text': 'text'})
        self.assertEqual(a['ports']['outputs'], {'wait': 'boolean', 'clean': 'text'})
        parent = graph.validate(graph.loads(graph.encode(a['graph'])))
        for flow, prefix in [(g, ''), (parent, 'cycle/')]:
            r = self.exercise(flow, flag=True, text=' abc ')
            self.assertEqual(r['status'], 'waiting')
            self.assertEqual(r['states']['length']['output'], 3)
            self.assertEqual(r['states']['sent']['status'], 'ready')
            self.assertNotIn(prefix+'wait', engine._Plan(flow).contributors(r['states'], 'length'))
            self.e.action(r['id'], 'approve', prefix+'wait', r['states'][prefix+'wait']['token'])
            r = self.e.advance(r['id'])
            self.assertEqual(r['status'], 'completed')
            self.assertIs(r['states']['sent']['output'], True)
            self.replay(r)
        self.assertEqual(r['states']['cycle']['output'], {'clean': 'abc', 'wait': True})
        r = self.exercise(parent, flag=False, text=' xyz ')
        self.assertEqual(r['states']['cycle']['output'], {'clean': 'xyz'})
        self.assertEqual(r['states']['sent']['status'], 'skipped')
        self.assertEqual(r['states']['length']['output'], 3)
        self.replay(r)

    def test_nested_selection_reuses_named_exit_and_aggregates_active_keys(self):
        original = examples.library()[0]
        self.assertEqual(original['name'], 'Title workshop')
        pair = cycles.extract(original, ['headline', 'length'], 'Stats')
        self.assertEqual(len(pair['ports']['inputs']), 1)
        last = cycles.extract(pair['graph'], ['card'], 'Finish')
        self.assertEqual(len(last['ports']['inputs']), 2)
        again = cycles.extract(last['graph'], ['cycle'], 'Wrapper')
        expected = self.exercise(original, title=' hi ')['states']['card']['output']
        run = self.exercise(again['graph'], title=' hi ')
        self.assertEqual(run['states'][last['id']]['output'], expected)
        self.replay(run)
        prompt = builder.preview(again['graph'], 'Explain a wire', False, False)['prompt']
        self.assertIn('outputPorts', prompt)
        self.assertIn('inputPorts', prompt)

    def test_tap_intermediate_and_deduplicate_by_source(self):
        g = examples.library()[0]
        result = cycles.extract(g, ['clean','headline'], 'Partial')
        self.assertEqual(result['ports']['outputs'], {'exit_clean':'text','headline':'text'})
        self.assertEqual(len(result['graph']['packages']), 1)
        r = self.exercise(result['graph'], title='  Straße ')
        self.assertEqual(r['states']['cycle']['output'], {'headline':'STRASSE','exit_clean':'Straße'})
        self.assertEqual(r['states']['length']['output'], 6)
        self.replay(r)
        entire = cycles.extract(g, [n['id'] for n in g['nodes']], 'Full')
        self.assertEqual([n['id'] for n in entire['graph']['nodes']], ['title','cycle'])
        self.assertEqual(entire['graph']['edges'][0]['port'], 'title')
        self.assertEqual(self.exercise(entire['graph'], title=' abc ')['states']['cycle']['output'],
                         self.exercise(g, title=' abc ')['states']['card']['output'])

    def test_keep_partial_terminal_and_detect_aggregate_or_positional_changes(self):
        g = cycle('Original', [node('input','Input','input',0),step('a'),step('b'),step('c')],
                  [('input','a'),('input','b'),('b','c')])
        part = cycles.extract(g, ['a','b'], 'Part')
        self.assertEqual(graph.interface(part['graph']),graph.interface(g))
        run = self.exercise(part['graph'],input='hello')
        self.assertEqual([run['states'][k]['output'] for k in ('a','c')],['hello','hello'])
        self.replay(run)
        whole = cycles.extract(g,['a','b','c'],'Whole')
        child = whole['graph']['packages'][whole['pin']]
        consumer = cycle('All', [node('s','S','input',0),
            node('sub','Sub','cycle',1,out='object',pin=whole['pin']),step('use',kind='object')],
            [('s','sub'),('sub','use')],[child])
        next_child = deepcopy(child)
        next_child['version']='2.0.0'
        for n in next_child['nodes']:
            if n['id'] in ['input','a']:
                n['id']+='New'
        for e in next_child['edges']:
            if e['from']=='input':
                e['from']='inputNew'
            if e['to']=='a':
                e['to']='aNew'
        proposal = cycles.update(consumer,'sub',next_child)
        self.assertFalse(proposal['error'])
        self.assertEqual(len(proposal['changes']),2)

    def test_routes_and_required_conditions_remain_on_destination(self):
        g = cycle('Conditions', [
            node('ok','Allow', 'input', 0, out='boolean'), node('body','Body','input',0),
            step('joined','collect','object'), step('hold',kind='boolean'), step('use','collect','object')
        ], [('ok','joined','required','only-true'), ('body','joined'),
            ('ok','hold','no','false'), ('joined','use'), ('hold','use')])
        a = cycles.extract(g, ['joined','hold'], 'Options')
        for value in (True,False):
            first = self.exercise(g, ok=value, body='body')
            second = self.exercise(a['graph'], ok=value, body='body')
            self.assertEqual(first['states']['use']['output'], second['states']['use']['output'])
            self.assertEqual(second['states']['cycle']['output'], first['states']['use']['output'])
            self.replay(second)
        a['graph']['edges'][0]['when'] = 'only-true'
        with self.assertRaisesRegex(ValueError, 'required condition'):
            graph.validate(a['graph'])

    def test_all_skipped_and_source_order(self):
        g = cycle('Conditions', [
            step('later',kind='boolean'), step('one',kind='boolean'), step('two',kind='boolean'),
            node('flag','Flag','input',0,out='boolean')
        ], [('one','later'),('flag','one','x','true'),('flag','two','y','true')])
        a = cycles.extract(g,['one','two'],'Both')
        self.assertEqual(len(a['ports']['inputs']),1)
        r = self.exercise(a['graph'],flag=False)
        self.assertEqual(r['states']['cycle']['status'],'skipped')
        self.assertEqual(r['states']['later']['status'],'skipped')
        self.replay(r)

    def test_unsafe_cuts_unknown_ports_and_repeat_rejected(self):
        g = examples.library()[0]
        for keys, msg in [(['clean','card'],'intervening'),(['title'],'at least one'),
                          (['card','card'],'distinct'),(['absent'],'distinct')]:
            with self.assertRaisesRegex(ValueError, msg):
                cycles.extract(g, keys, 'Subgraph')
        parent = cycles.extract(branch(), ['wait','clean'], 'Parallel')['graph']
        for change in ('miss','wrong','bogus','source','repeat'):
            current = deepcopy(parent)
            if change == 'miss':
                del current['edges'][0]
            if change == 'wrong':
                current['edges'][1]['port'] = 'unknown'
            if change == 'bogus':
                current['edges'][-1]['outlet'] = 'gone'
            if change == 'source':
                current['edges'][0]['outlet'] = 'something'
            if change == 'repeat':
                n = next(n for n in current['nodes'] if n['kind']=='cycle')
                n['kind'] = 'repeat'
                n['config']['limit'] = 0
            with self.subTest(change=change), self.assertRaises(ValueError):
                graph.validate(current)

    def test_review_revision_and_gate_travel_together(self):
        g = cycle('Authoring', [
            node('source','Source','input',0),
            node('draft','Draft','agent',1,out='object',prompt='Write',fields=['title']),
            node('judge','Read','review',2,out='object',criteria=['Title'],target='draft'),
            node('gate','Confirm','human',3,out='object',prompt='Confirm',target='draft'),
            step('title','field',arg='title')
        ], [('source','draft'),('draft','judge'),('judge','gate'),('gate','title')])
        for keys in [['draft'],['judge'],['draft','judge']]:
            with self.assertRaisesRegex(ValueError,'revision target'):
                cycles.extract(g,keys,'Chunk')
        result = cycles.extract(g,['draft','judge','gate'],'Checked')
        calls = []

        def model(prompt, schema, cancel=None):
            calls.append(prompt)
            value = ({'pass':True,'evidence':'quote','feedback':'Synthetic'}
                     if 'pass' in schema['properties'] else {'title':'quote'})
            return value, dict(synthetic=True,callDigest=graph.digest(len(calls)))
        service = engine.Engine(self.home/'test2', model)
        key = service.create(result['graph'], dict(source='Draft'), ['inference'])
        pending = service.advance(key)
        token = pending['states']['cycle/gate']['token']
        service.action(key,'revise','cycle/gate',token,'Try again')
        second = service.advance(key)
        with self.assertRaises(ValueError):
            service.action(key,'approve','cycle/gate',token)
        service.action(key,'approve','cycle/gate',second['states']['cycle/gate']['token'])
        done = service.advance(key)
        self.assertEqual(done['states']['title']['output'],'quote')
        self.assertEqual(len(calls),4)
        self.replay(done)

    def test_known_shape_checked_both_directions_and_per_binding(self):
        g = cycle('Fields', [
            node('a','In','input',0),
            node('b','Write','agent',1,out='object',prompt='Name',fields=['title']),
            step('c',kind='object'),step('d','field',arg='title')
        ], [('a','b'),('b','c'),('c','d')])
        for keys in [['b','c'], ['c'], ['c','d']]:
            parent = cycles.extract(g,keys,'Slice')['graph']
            if 'd' not in keys:
                next(n for n in parent['nodes'] if n['id']=='d')['config']['arg']='missing'
            else:
                next(n for n in parent['nodes'] if n['id']=='b')['config']['fields']=['missing']
            with self.assertRaisesRegex(ValueError,'no such upstream field'):
                graph.validate(parent)

    def test_builder_repairs_a_named_exit_only_against_supplied_target(self):
        made = cycles.extract(examples.library()[0], ['headline','length'], 'Kit')
        parent = made['graph']
        child = deepcopy(parent['packages'][made['pin']])
        child['version'] = '2.0.0'
        next(n for n in child['nodes'] if n['id']=='length')['id']='size'
        next(e for e in child['edges'] if e['to']=='length')['to']='size'
        update = dict(id=made['id'],child=child)
        draft = cycles.update(parent, made['id'], child)['graph']
        draft['packages'] = {}
        card = next(n for n in draft['nodes'] if n['id']=='card')
        card['config'] = dict(retainedConfig=graph.digest(card['config']))
        records = []
        def propose(prompt,schema):
            self.assertIn('requiredUpdate',prompt)
            self.assertIn('size',prompt)
            return dict(graph=graph.encode(draft).decode(),summary='Rewire',question=''), dict(simulated=True)
        with self.assertRaisesRegex(ValueError,'missing output'):
            builder.propose(parent,'Repair',propose,update=update)
        next(e for e in draft['edges'] if e.get('outlet')=='length')['outlet']='size'
        result = builder.propose(parent,'Repair',propose,records.append,update=update)
        self.assertEqual(builder.reopen(records[0])['graph'],result['graph'])
        self.assertIn(graph.digest(child),result['graph']['packages'])
        self.assertEqual(self.exercise(result['graph'],title=' Tea ')['states']['card']['output'],
                         self.exercise(parent,title=' Tea ')['states']['card']['output'])

    def test_copy_is_separate_preserves_pins_and_never_advances_source(self):
        g = dict(examples.library()[0],name='Garden',version='2.1.0')
        host = app.Studio(self.home/'studio', initial=g)
        self.addCleanup(host.stop)
        pin = host.request('save',dict(graph=g))['digest']
        before = (host.library/(pin+'.json')).read_bytes()
        for name in ('Garden','garden','Ｇarden',' Garden ', 'Title workshop','',True):
            with self.assertRaises(ValueError):
                host.request('copy-graph',dict(graph=g,name=name,version='1.0.0'))
        created = host.request('copy-graph',dict(graph=g,name='Café',version='1.0.0'))
        self.assertEqual(created['graph'],dict(g,name='Café',version='1.0.0'))
        self.assertEqual(graph.digest(created['graph']),created['digest'])
        with self.assertRaisesRegex(ValueError,'already in use'):
            host.request('copy-graph',dict(graph=g,name='CAFE\u0301',version='2.0.0'))
        self.assertEqual((host.library/(pin+'.json')).read_bytes(),before)
        self.assertEqual(host.versions.chain(pin),[])
        new = app.Studio(host.home)
        self.addCleanup(new.stop)
        data = new.bootstrap()
        self.assertEqual(len(data['graphSources']), len(data['graphs']))
        self.assertEqual(new.versions.read(created['digest']),created['graph'])
        self.assertEqual(new.versions.read(pin),g)

    def test_separate_windows_cannot_both_reserve_the_same_copy_name(self):
        import concurrent.futures
        hosts = [app.Studio(self.home/'studio') for _ in range(2)]
        for host in hosts:
            self.addCleanup(host.stop)
        def compete(i):
            try:
                hosts[i].request('copy-graph',dict(graph=examples.library()[i],name='New workshop',version='1.0.0'))
                return True
            except ValueError as exc:
                self.assertIn('already in use',str(exc))
                return False
        with concurrent.futures.ThreadPoolExecutor(2) as jobs:
            self.assertEqual(sum(jobs.map(compete, [0,1])), 1)
        self.assertEqual(len(hosts[0].saved_graphs([])),1)

    def test_save_then_explicit_successor_compare_conflict_and_reopen(self):
        host = app.Studio(self.home/'studio')
        self.addCleanup(host.stop)
        g = examples.library()[0]
        args = dict(graph=g,selected=['headline','length'],name='Parallel')
        result = host.request('extract-preview',args)
        self.assertEqual(list(host.library.iterdir()),[])
        with self.assertRaisesRegex(ValueError, 'Preview'):
            host.request('extract-save',dict(args,preview='0'*64))
        made = host.request('extract-save',dict(args,preview=result['preview']))
        pin = made['pin']
        child = host.versions.read(pin)
        next_g = deepcopy(child)
        next_g['version']='1.0.1'
        next_g['nodes'][1]['label']='Revised'
        params = dict(previous=child,graph=next_g)
        saved = host.request('version-save', params)
        self.assertEqual(host.request('version-save',params),saved)
        self.assertEqual(host.versions.read(pin),child)
        self.assertEqual(host.versions.chain(pin),[dict(version='1.0.1',pin=saved['digest'])])
        with self.assertRaisesRegex(ValueError, 'already exists'):
            host.request('version-save',dict(previous=child,graph=dict(next_g,version='1.0.2')))
        options = dict(graph=made['graph'],id=made['id'],pin=saved['digest'])
        self.assertFalse(host.request('update-preview',options)['error'])
        self.assertIn(pin, made['graph']['packages'])
        changed = deepcopy(next_g)
        changed['version']='2.0.0'
        old = next(n for n in changed['nodes'] if n['id']=='length')
        old['id']='different'
        next(e for e in changed['edges'] if e['to']=='length')['to']='different'
        latest = host.request('version-save',dict(previous=next_g,graph=changed))
        other = app.Studio(self.home/'studio')
        self.addCleanup(other.stop)
        report = other.request('updates',dict(pins=[pin]))
        self.assertEqual(report['updates'][pin][-1]['pin'],latest['digest'])
        preview = other.request('update-preview',dict(options,pin=latest['digest']))
        self.assertIn('missing output',preview['error'])
        self.assertIn('removed',preview['conflicts'][0]['message'])
        self.assertEqual(made['graph'],result['graph'])
        with self.assertRaises(ValueError):
            other.request('validate',dict(graph=preview['graph']))
        with self.assertRaises(ValueError):
            other.request('updates',dict(pins=['../cycle']))
        with self.assertRaises(ValueError):
            other.request('version-save',dict(previous=changed,graph=child))
        host.request('save',dict(graph=dict(changed,version='9.0.0')))
        with self.assertRaisesRegex(ValueError,'exact pin'):
            other.request('update-preview',dict(options,pin=graph.digest(dict(changed,version='9.0.0'))))


if __name__ == '__main__':
    unittest.main()
