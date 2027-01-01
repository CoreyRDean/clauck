"""Explicit top-level starts. No credentials, services, browser or model clients."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import api_call
import app
import audit
import bridge
import builder
import dynamic_cycle
import engine
from examples import node, cycle
import graph
import inspection
import packet
import portable
import rehearsal
import schedules


def author(**changes):
    config = dict(prompt='Write a single label.', fields=['title'], startOnRun=True,
                  access=dict(tools=[], instructions=[]))
    return node('author', 'Draft', 'agent', 0, out='object', **dict(config, **changes))


def sample(**changes):
    config = dict(method='GET', url='https://catalog.example.test/titles', headers={}, body='', auth='',
                  fields={'title': dict(path='/name', type='text')}, timeout=10, maxBytes=1024,
                  mock=True, sample=dict(status=200, body=dict(name='Local')), startOnRun=True)
    return node('fetch', 'Fixed sample', 'api', 0, out='object', **dict(config, **changes))


class Starts(unittest.TestCase):
    def setUp(self):
        for key in ('socket.socket', 'socket.getaddrinfo', 'api_call._https'):
            guard = patch(key, side_effect=AssertionError('No external requests'))
            guard.start()
            self.addCleanup(guard.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []

        def fake(prompt, schema, cancel, reader=None):
            self.calls.append((prompt, schema, reader))
            if 'pass' in schema['properties']:
                return {'pass':True,'evidence':'Mocked','feedback':'Clear'}, dict(simulated=True)
            return dict(title='Mocked'), dict(simulated=True)

        self.studio = app.Studio(Path(folder.name), invoke=fake)
        self.studio.engine.model_ready = lambda: True
        self.addCleanup(self.studio.stop)

    def local(self, op, **data):
        return self.studio.request(op, data, local_log=True)

    def approve(self, g):
        return dict(confirmed=True, ticket=self.local('agent-review', graph=g)['ticket'])

    def start(self, g, **changes):
        data = dict(graph=g, inputs={}, grants=['inference'], callLimit=1, accessConsent=self.approve(g))
        data.update(changes)
        key = self.local('start', **data)['id']
        self.studio.wait_for_work()
        self.assertFalse(self.studio.errors)
        return self.studio.engine.read(key)

    def replay(self, run):
        audit.trace(run, engine._Plan.for_run(run))
        raw = packet.evidence(run)
        self.assertEqual(packet.verify(raw, packet.sha(raw))['journal.json'], graph.encode(run))

    def test_no_wire_is_not_an_opt_in(self):
        legacy = cycle('Wired', [node('title','Title','input',0), node(
            'author','Draft','agent',1,out='object',prompt='Write.',fields=['title'])], [('title','author')])
        self.assertEqual(graph.validate(graph.loads(graph.encode(legacy))), legacy)
        legacy['edges'].clear()
        with self.assertRaisesRegex(ValueError, 'connect an input'):
            graph.validate(legacy)
        for step in (author(), sample()):
            for bad in (False, 1, 'true', {}, None):
                step['config']['startOnRun'] = bad
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    cycle('No coercion', [step], [])
            step['config']['startOnRun'] = True
            with self.assertRaisesRegex(ValueError, 'incoming wire'):
                cycle('Ambiguous', [node('text','Text','input',0), step], [('text',step['id'])])
        for step in (node('x','Fill','input',0,startOnRun=True),
                     node('x','Human','human',0,prompt='Approve?',startOnRun=True),
                     node('x','Trim','script',0,op='trim',arg='',startOnRun=True)):
            with self.assertRaisesRegex(ValueError, 'start on run'):
                cycle('Other', [step], [])
        self.assertFalse(self.calls)

    def test_no_inherited_access_needs_or_implicit_inputs(self):
        for change in (dict(access=None), dict(access=dict(tools=['read_source'],instructions=[])),
                       dict(access=dict(tools=[],instructions=[dict(id='studio/local',digest='a'*64)])),
                       dict(needs=dict(search_web='required')), dict(prompt=''),
                       dict(prompt='Use {input}.'), dict(prompt='Read {{data.title}}.')):
            step = author(**change)
            if step['config']['access'] is None:
                del step['config']['access']
            with self.subTest(change=change), self.assertRaises(ValueError):
                cycle('Not self-contained', [step], [])
        cycle('Literal JSON', [author(prompt='Write {"title": "Example"}')], [])
        self.assertFalse(self.calls)

    def test_api_fixed_only(self):
        self.assertEqual(self.local('api-config', node=sample(), ports={}), dict(ok=True))
        for change in (dict(mock=False), dict(auth='bearer'), dict(body='input',method='POST'),
                       dict(url='https://catalog.example.test/{id}'), dict(headers={'X-Note':'{id}'}),
                       dict(url='https://catalog.example.test/{oops'), dict(maxBytes=1),
                       dict(sample=dict(status=200,body={})), dict(startOnRun=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                api_call.validate(sample(**change), {})
            with self.assertRaises(ValueError):
                cycle('Invalid sample', [sample(**change)], [])
        with self.assertRaises(ValueError):
            api_call.preview(sample(), {'extra':'unexpected'})
        self.assertFalse(self.calls)

    def test_nested_and_generated_starts_including_zero_pass(self):
        for step in (author(), sample()):
            child = cycle('Child', [node('seed','Supplied','input',0), step,
                                   node('join','Both','script',2,out='object',op='collect',arg='')],
                          [('seed','join'), (step['id'],'join')])
            with self.assertRaisesRegex(ValueError, 'Generated'):
                dynamic_cycle._checked(child)
            for kind, extra in (('cycle',{}), ('repeat',dict(limit=0)), ('repeat',dict(limit=1))):
                with self.subTest(kind=kind,extra=extra), self.assertRaisesRegex(ValueError,'top-level'):
                    cycle('Outer',[node('user','Seed','input',0),
                                   node('work','Child',kind,1,out='object',pin=graph.digest(child),**extra)],
                          [('user','work')],[child])
        self.assertFalse(self.calls)

    def test_child_selection_and_builder_reuse_before_any_call(self):
        root = cycle('Outer', [node('seed','Seed','input',0)], [])
        for step in (author(), sample()):
            for inputs in ([], [node('user','Seed','input',0)]):
                child = cycle('Standalone ' + step['id'] + str(len(inputs)), inputs + [step], [])
                pin = self.local('save', graph=child)['digest']
                self.assertEqual(self.local('pin', graph=child)['digest'], pin)
                with self.assertRaisesRegex(ValueError, 'top-level'):
                    self.local('pin', graph=child, child=True)
                with self.assertRaisesRegex(ValueError, 'top-level'):
                    self.local('build-preview', mode='codex', graph=root, reuse=pin, intent='Use this Cycle')
                with self.assertRaisesRegex(ValueError, 'top-level'):
                    self.local('extract-preview', graph=child, selected=[step['id']], name='Nested')
                self.assertEqual(self.studio.versions.read(pin), child)
        self.assertFalse(self.calls)

    def test_child_version_cannot_introduce_an_independent_start(self):
        child = cycle('Clean', [node('user','Seed','input',0),
                                node('trim','Trim','script',1,op='trim',arg='')], [('user','trim')])
        pin = self.local('save', graph=child)['digest']
        self.assertEqual(self.local('pin', graph=child, child=True)['digest'], pin)
        parent = cycle('Outer', [node('user','Seed','input',0),
                                  node('step','Step','repeat',1,pin=pin,limit=0)], [('user','step')], [child])
        updated = dict(child, version='1.0.1', nodes=child['nodes'] + [sample()])
        next_pin = self.local('version-save', previous=child, graph=updated)['digest']
        with self.assertRaisesRegex(ValueError, 'top-level'):
            self.local('update-preview', graph=parent, id='step', pin=next_pin)
        self.assertEqual(self.studio.versions.read(next_pin), updated)
        self.assertFalse(self.calls)

    def test_local_zero_input_and_offline_evidence(self):
        g = cycle('Standalone',[sample(),node('pick','Read','script',1,op='field',arg='title')],
                  [('fetch','pick')])
        self.assertEqual(inspection.parse_inputs(g, {}), {})
        self.assertEqual(inspection.summary(g)['turns'], 0)
        self.assertEqual(rehearsal.preview(g, {})['status'], 'simulated')
        self.assertEqual(portable.run(g, {}, ephemeral=True)[1]['outputs'], {'pick':'Local'})
        key = self.local('start',graph=g,rawInputs={},grants=[])['id']
        self.studio.wait_for_work()
        run = self.studio.engine.read(key)
        self.assertEqual(run['status'],'completed')
        self.assertEqual(run['states']['fetch']['versions'],{})
        self.assertEqual(run['states']['pick']['output'],'Local')
        self.replay(run)
        self.assertFalse(self.calls)

    def test_mixed_run_only_passes_connected_values(self):
        g = cycle('Combined', [author(), sample(), node('supplied','Input','input',0,required=True),
                               node('both','Join','script',1,out='object',op='collect',arg='')],
                  [('author','both'),('fetch','both'),('supplied','both')])
        self.assertEqual(inspection.summary(g)['turns'],1)
        plan = engine._Plan(g)
        self.assertEqual(engine.work_agents(plan), set())
        self.assertFalse(engine.allows_references(plan.nodes['author']))
        for values in ({}, {'supplied':''}, {'supplied':'private','author':'unexpected'}):
            with self.assertRaises(ValueError):
                self.start(g, inputs=values)
        self.assertFalse(self.calls)
        run = self.start(g, inputs={'supplied':'private'})
        self.assertEqual(run['status'],'completed')
        self.assertEqual(run['states']['both']['output'], dict(supplied='private',
                         author=dict(title='Mocked'), fetch=dict(ok=True,status=200,title='Local')))
        self.assertEqual(run['states']['author']['versions'],{})
        self.assertEqual(run['callBudget']['used'],1)
        (prompt, _, reader), = self.calls
        self.assertIsNone(reader)
        self.assertNotIn('private',prompt)
        self.assertNotIn('Local',prompt)
        self.assertIn('"inputs":{}',prompt)
        self.replay(run)

    def test_no_grant_stale_consent_and_zero_attempts(self):
        g = cycle('Prompt',[author()],[])
        self.assertEqual(rehearsal.preview(g,{})['status'],'blocked')
        report = rehearsal.preview(g,{},samples={'author':{'title':'Sample'}})
        self.assertEqual(report['status'],'simulated')
        for args in (dict(grants=[]), dict(inputs={'seed':''}), dict(accessConsent=None)):
            with self.assertRaises(ValueError):
                self.start(g, **args)
        with self.assertRaises(ValueError):
            portable.run(g, {}, ephemeral=True)
        with self.assertRaisesRegex(ValueError,'manual run'):
            schedules._configuration(dict(id='name',revision=1,graph=g,rule=dict(type='manual'),
                                          inputs={},confirmed=True,step=False,grants=['inference'],callLimit=1),0)
        consent = self.approve(g)
        g['nodes'][0]['config']['prompt'] = 'Draft another title.'
        with self.assertRaises(ValueError):
            self.start(g, accessConsent=consent)
        paused = self.start(g, callLimit=0)
        self.assertEqual(paused['status'],'limited')
        self.assertEqual(paused['callBudget']['used'],0)
        self.assertFalse(self.calls)
        run = self.start(g)
        self.assertEqual(run['states']['author']['output'],{'title':'Mocked'})
        self.assertEqual(run['inputs'],{})
        self.replay(run)
        self.assertEqual(len(self.calls),1)

    def test_builder_preserves_explicit_starts(self):
        fixed = cycle('Sample',[sample()],[])
        source = cycle('Original',[node('brief','Brief','input',0)],[])
        def offer(base, proposed):
            def fake(prompt, schema):
                reply = dict(graph=graph.encode(proposed).decode(), summary='Fixed sample', question='')
                return reply, dict(simulated=True, outputDigest=graph.digest(reply))
            return builder.propose(base, 'Change the label', fake, share=True)
        for before, after in ((source, fixed),(fixed, source)):
            with self.assertRaisesRegex(ValueError,'Start on run'):
                offer(before, after)
        changed = deepcopy(fixed)
        changed['nodes'][0]['label'] = 'Changed label'
        self.assertEqual(offer(fixed,changed)['graph'],changed)
        self.assertFalse(self.calls)

    def test_review_then_human_revision_binds_the_new_attempt(self):
        g = cycle('Gates', [author(),node('review','Reviewer','review',1,out='object',target='author',
                                          criteria=['Is the label clear?']),
                            node('accept','Accept','human',2,out='object',target='author',prompt='Accept?')],
                  [('author','review'), ('review','accept')])
        run = self.start(g, callLimit=4)
        self.assertEqual(run['status'],'waiting')
        service = self.studio.engine
        key = run['id']
        first = run['states']['accept']['token']
        self.local('action', id=key, command='revise', node='accept', token=first, note='Review the label.')
        self.studio.wait_for_work()
        again = service.read(key)
        self.assertEqual(again['status'],'waiting')
        self.assertEqual(again['states']['author']['versions'],{})
        self.assertEqual(again['callBudget']['used'],4)
        self.assertNotEqual(again['states']['author']['version'],run['states']['author']['version'])
        self.assertEqual(again['states']['review']['target_version'],again['states']['author']['version'])
        with self.assertRaises(ValueError):
            service.action(key,'approve','accept',first)
        self.local('action', id=key, command='approve', node='accept', token=again['states']['accept']['token'])
        self.studio.wait_for_work()
        done = service.read(key)
        self.assertEqual(done['status'],'completed')
        self.replay(done)

    def test_offline_bridge_restart_exact_binding(self):
        g = cycle('Offline', [sample()], [])
        prompt = cycle('Manual', [author()], [])
        request = dict(occurrence='c'*32, graph=g, inputs={}, grants=[])
        for actor in ('cli','mcp'):
            session = bridge.Session(self.studio.home, actor=actor)
            session.studio = self.studio
            with self.assertRaisesRegex(ValueError, 'Agent access'):
                session.call('start',dict(request,graph=prompt,grants=['inference'],callLimit=1))
            started = session.call('start', request)
            self.assertEqual(started['created'], actor=='cli')
            done = self.studio.engine.read(started['id'])
            self.assertEqual(done['status'],'completed')
            self.replay(done)
            other = cycle('Offline', [sample(url='https://changed.example.test/')], [])
            with self.assertRaises(ValueError):
                session.call('start',dict(request,graph=other))
        self.assertFalse(self.calls)
