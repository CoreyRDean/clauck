"""Material checks use only obvious artificial decoys."""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import builder
import engine
import examples
import graph
import packet
import privacy
import registry


def decoy():
    return 'gh' + 'p_' + 'fixtureOnly' * 3


def nested():
    child = examples.library()[3]
    child['nodes'][1]['label'] = decoy()
    return examples.cycle('Nested', [examples.node('text','Text','input',0),
        examples.node('child','Child','cycle',1,pin=graph.digest(child))],
        [('text','child')], [child])


class Material(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.invoke = Mock()
        self.studio = app.Studio(self.root, self.invoke)
        self.addCleanup(self.studio.stop)

    def test_credential_shapes_and_escaped_json(self):
        for value in (decoy(), {decoy(): 2}, '-----BEGIN ' + 'OPENSSH PRIVATE KEY-----',
                      {'outer':[{'clientSecret':'example'}]},
                      r'{"\u0061pi_key":"artificial"}', json.dumps({'access_token':'abc'}),
                      'https://unused:fictional@example.invalid', 'AUTHORIZATION: Bearer fake',
                      'PASSWORD=fictional', 'A' + 'KIA' + 'X'*16, b'unsupported'):
            with self.subTest(kind=type(value)), self.assertRaises(privacy.Sensitive) as held:
                privacy.screen(value)
            self.assertNotIn('fixtureOnly', str(held.exception))
        privacy.screen(['How to change a password', 'task-0123456789abcdef01234',
                        'ordinary text', {'checksum': 'a'*64, 'tokenCount':15}])

    def test_prevent_unsafe_registration_before_writes(self):
        for g, notice in [(nested(), 'Example'), (examples.library()[3], decoy())]:
            raw = graph.encode(g)
            file = self.root/'example.json'
            file.write_bytes(raw)
            args=SimpleNamespace(authorized_redistribution=True, file=file,
                sha256=packet.sha(raw), name='sample', version=g['version'],
                license=notice, output=self.root/'output')
            with self.assertRaises(registry.RegistryError) as held:
                registry.stage(args)
            self.assertNotIn(decoy(), str(held.exception))
            self.assertFalse(args.output.exists())
            args.commit='0'*40
            args.consumer=args.namespace='sample'
            with self.assertRaises(registry.RegistryError):
                registry.materialize(args, raw, dict(version=g['version'],license=notice), {}, {}, '1'*40, 1)
            self.assertFalse(args.output.exists())

    def test_nested_definition_and_outbound_schema(self):
        for operation, data in [('parse',dict(raw=graph.encode(nested()).decode())),
                                ('save',dict(graph=nested()))]:
            with self.assertRaises(privacy.Sensitive):
                self.studio.request(operation,data)
        self.assertFalse(list(self.studio.library.iterdir()))
        with self.assertRaises(privacy.Sensitive):
            self.studio.infer('ordinary question', {'enum':[decoy()]})
        g=examples.library()[2]
        with self.assertRaises(privacy.Sensitive):
            self.studio.engine.create(g, {'note':decoy()}, ['inference'])
        self.assertFalse(list(self.studio.runs.iterdir()))
        self.invoke.assert_not_called()

    def test_screen_source_request_and_exact_saved_reply(self):
        g=examples.library()[3]
        for source, text in [(nested(),'Rename it'), (g,decoy())]:
            with self.assertRaises(privacy.Sensitive):
                builder.propose(source,text,self.invoke)
        self.invoke.assert_not_called()
        reply = dict(graph=json.dumps(g), summary=decoy(), question='')
        with self.assertRaises(privacy.Sensitive):
            builder.propose(g,'Help',lambda *a:(reply,{}),self.studio.keep_proposal)
        old=dict(source=g,reply=reply,provenance={},format=1)
        with self.assertRaises(privacy.Sensitive):
            self.studio.keep_proposal(copy.deepcopy(old))
        self.assertFalse(list(self.studio.proposals.iterdir()))
        key=graph.digest(old)
        engine._save(self.studio.proposals/(key+'.json'),old)
        with self.assertRaises(privacy.Sensitive):
            self.studio.proposal(key)
        items=self.studio.request('proposals',{})
        self.assertEqual(items['items'],[])
        self.assertNotIn(decoy(), str(items))

    def test_repair_consumes_its_own_preview_only(self):
        g = examples.library()[0]
        data = dict(graph=g,intent='Add a ZIP.',mode='codex')
        view = self.studio.request('build-preview',data)
        with self.assertRaisesRegex(ValueError,'Review the current request'):
            self.studio.request('build',dict(data,repair='files',confirmed=True,
                                             material=view['material'],ticket=view['ticket']))
        self.invoke.assert_not_called()

    def test_direct_builder_requires_opt_in_for_small_settings(self):
        g = examples.library()[2]
        original = g['nodes'][1]['config']['prompt']
        self.assertNotIn(original, builder._preview_input(g, 'Keep it')[0])
        def echo(prompt, schema):
            self.assertNotIn(original, prompt)
            draft = graph.loads(prompt[len(builder.RULES):])['current']
            self.assertIn('retainedConfig', draft['nodes'][1]['config'])
            return dict(graph=graph.encode(draft).decode(), summary='Kept', question=''), {}
        self.assertEqual(builder.propose(g, 'Keep it', echo)['graph'], g)

    def test_bound_preview_omits_settings_and_expires_after_one_use(self):
        g=examples.library()[2]
        original=g['nodes'][1]['config']['prompt']
        data=dict(graph=g,intent='Rename the graph',mode='codex',keep=True)
        preview=lambda: self.studio.request('build-preview',data)
        view=preview()
        self.assertNotIn(original,view['prompt'])
        expanded=self.studio.request('build-preview',dict(data,share=True))
        self.assertIn(original,expanded['prompt'])
        self.assertNotEqual(expanded['material'],view['material'])
        def approved(v):
            return dict(data,confirmed=True,ticket=v['ticket'],material=v['material'])
        for mismatch in (dict(confirmed=1),dict(confirmed=False),dict(intent='Do more'),
                         dict(share=True),dict(keep=False),dict(material='other'),
                         dict(graph=dict(g,name='Other'))):
            with self.assertRaises(ValueError):
                self.studio.request('build',dict(approved(preview()),**mismatch))
        with patch('app.time.monotonic',return_value=5):
            expired=preview()
        with patch('app.time.monotonic',return_value=310),self.assertRaises(ValueError):
            self.studio.request('build',approved(expired))
        with self.assertRaises(ValueError):
            self.studio.request('build',data)
        self.invoke.assert_not_called()
        self.assertFalse(list(self.studio.proposals.iterdir()))
        self.assertFalse(list(self.studio.runs.iterdir()))
        view=preview()
        draft=graph.loads(view['prompt'][len(builder.RULES):])['current']
        draft['name']='Bird diary'
        self.invoke.return_value=(dict(graph=json.dumps(draft),summary='New name',question=''),{})
        result=self.studio.request('build',approved(view))
        self.invoke.assert_called_once()
        self.assertEqual(self.invoke.call_args.args,(view['prompt'],view['schema']))
        self.assertEqual(result['graph'],dict(g,name='Bird diary'))
        recovered=self.studio.proposal(result['receipt'])
        self.assertTrue(recovered['sameInstructions'])
        self.assertEqual(result['graph'],recovered['graph'])
        with self.assertRaises(ValueError):
            self.studio.request('build',approved(view))
        self.invoke.assert_called_once()

    def test_detected_model_output_is_not_saved_or_retried(self):
        self.invoke.return_value=({'season':decoy()},{})
        service=self.studio.engine
        rid=service.create(examples.library()[2], {'note':'A leaf'}, ['inference'])
        for _ in range(2):
            run=service.advance(rid)
            self.assertEqual(run['status'],'uncertain')
            self.assertEqual(run['states']['classify']['error'],'sensitive_material')
            self.assertNotIn(decoy(), str(run))
        self.invoke.assert_called_once()

    def test_selected_document_and_entire_history_have_different_scope(self):
        material={'note':{'title':'Clear','past':decoy()}}
        def select(name, field):
            return packet.documents(material, json.dumps(
                dict(version=1, documents={name:'/note/'+field})))
        _, archive=select('Card.md','title')
        self.assertNotIn(decoy().encode(), archive)
        with self.assertRaises(privacy.Sensitive):
            select('Card.md','past')
        with self.assertRaises(privacy.Sensitive):
            select(decoy()+'.txt','title')
        with self.assertRaises(privacy.Sensitive):
            packet.bundle(material)
        service=self.studio.engine
        rid=service.create(examples.library()[0],{'title':'Clear'},[])
        clean=service.advance(rid)
        packet.evidence(clean)
        altered=copy.deepcopy(clean)
        altered['events'][0]['note']=decoy()
        with self.assertRaises(privacy.Sensitive):
            packet.evidence(altered)
        raw=packet.packet({'history.txt':decoy().encode()})
        with self.assertRaises(privacy.Sensitive):
            self.studio.delivery.intent('a'*32,rid,raw,['local'])
        self.assertFalse(list(self.studio.delivery.root.iterdir()))
