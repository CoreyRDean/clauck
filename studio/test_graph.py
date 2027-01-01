import json
import tempfile
import unittest
from pathlib import Path

import builder
import examples
import graph
import intake
import legacy


class Contracts(unittest.TestCase):
    def test_import(self):
        data = (b'---\r\ncron: "* * * * *"\r\nproducers:\r\n  - a\r\n  - b\r\n'
                b'external_triggers:\r\n  - {type: command_succeeds, run: exit}\r\n'
                b'unmodeled: true\r\n---\r\n$(exit)')
        report = legacy.inspect_job(data)
        self.assertEqual(report['producers'], ['  - a', '  - b'])
        self.assertEqual(len(report['triggers']), 2)
        self.assertIn('unmodeled', str(report['diagnostics']))
        self.assertEqual(legacy.restore(report), data)
        with self.assertRaises(ValueError):
            legacy.restore(dict(report, disabled=False))
        with self.assertRaises(ValueError):
            graph.validate(report)

    def test_clip(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'sources'
            folder.mkdir()
            f = folder / 'draft.md'
            f.write_bytes(b'First\r\nMiddle\r\nLast')
            inv = Path(tmp) / 'inventory'
            inv.write_text(json.dumps(intake.scan(folder)[0]))
            pin = intake.sha(inv.read_bytes())
            self.assertEqual(intake.capture(folder, inv, pin)[0]['text'].encode(), f.read_bytes())
            for bad in ('First\r\nLast', 'First\r\nMuddle\r\nLast'):
                f.write_bytes(bad.encode())
                with self.assertRaises(ValueError):
                    intake.capture(folder, inv, pin)
            inv.write_text(json.dumps(intake.scan(folder)[0]))
            with self.assertRaises(ValueError):
                intake.capture(folder, inv, pin)

    def test_boundary(self):
        for raw in ['{"a":1,"a":1}', '[NaN]', '[1e900]']:
            with self.assertRaises(ValueError):
                graph.loads(raw)
        for n in (True, -1, 257, 1.0, '3'):
            with self.assertRaises(ValueError):
                self.loop(n)
        for n in (0, 25, 26, 256):
            g = self.loop(n)
            self.assertEqual(graph.compute(g['nodes'][1], {'a': 'v'}), 'v' + '!'*n)

    def loop(self, limit):
        return examples.cycle('L', [examples.node('a','A','input',0),
            examples.node('b','B','loop',1, op='append',arg='!',until='',limit=limit)], [('a','b')])

    def test_instructions_error_names_the_editor_field(self):
        for kind, config in [('human', {}), ('agent', dict(out='object', fields=['title']))]:
            step = examples.node('title', 'Check title', kind, 1, prompt='Check the title.', **config)
            g = examples.cycle('Titles', [examples.node('source', 'Source', 'input', 0), step],
                               [('source', 'title')])
            for value in ('', ' \t\n', None, 1):
                with self.subTest(kind=kind, value=value):
                    step['config']['prompt'] = value
                    with self.assertRaisesRegex(ValueError, r'^title: Enter text in the Instructions field\.$'):
                        graph.validate(g)
            step['config']['prompt'] = 'Check the title.'
            graph.validate(g)

    def test_bad_graph(self):
        for mutate in [
            lambda g: g.update(format=True),
            lambda g: g['edges'].append(dict(g['edges'][0])),
            lambda g: g['edges'][0].update(type='boolean'),
            lambda g: g['edges'][0].update(when='true'),
            lambda g: g['edges'][0].update({'from':'card'}),
            lambda g: next(iter(g['packages'].values())).update(name='swap'),
            lambda g: g['nodes'][1].update(config={'pin':'bad'}),
            lambda g: g['nodes'][2]['config'].update(op='exec'),
            lambda g: g['nodes'][2]['config'].update(extra='unexpected'),
        ]:
            g = examples.library()[0]
            mutate(g)
            with self.assertRaises(ValueError):
                graph.validate(g)

    def test_proposal(self):
        g = examples.library()[0]
        def invoke(prompt, schema):
            self.assertIn('Change title', prompt)
            return dict(graph=json.dumps(dict(g, packages={}, name='New')),
                        summary='rename', question=''), {}
        self.assertEqual(builder.propose(g, 'Change title', invoke, share=True)['graph'], dict(g, name='New'))
        self.assertNotEqual(g['name'], 'New')


class ScriptEditor(unittest.TestCase):
    def check(self, op, value, **ports):
        return graph.script_config(dict(op=op, arg=json.dumps(value), ports=ports))['out']

    def test_visual_program_contract(self):
        steps = [dict(let='length', op='count', args=['title'], type='number')]
        program = dict(version=1, steps=steps, result='length')
        self.assertEqual(self.check('program',program,title='text'),'number')
        steps[0]['type'] = 'text'
        with self.assertRaises(ValueError):
            self.check('program',program,title='text')
        steps[0].update(type='number', op='literal', args=[9007199254740993])
        self.assertEqual(self.check('program',program,title='text'),'number')
        with self.assertRaises(ValueError):
            self.check('program',program, length='number')

    def test_zip_sources_and_check_only(self):
        from unittest.mock import patch
        with patch('packet.packet', side_effect=AssertionError), patch('graph.compute', side_effect=AssertionError):
            files = {'Card.md':'/info/card','Facts.json':'/info'}
            self.assertEqual(self.check('documents',dict(version=1,documents=files),info='object'),'object')
            self.assertEqual(self.check('fixture',{'hello':{'word':'hi'}},title='text'),'object')
            for bad in ({'Card.md':'/info'}, {'Card.md':'/missing'}, {'Manifest.json':'/info'},
                        {'card.md':'/info/card','Card.md':'/info/card'}, {'../Bad.md':'/info/card'}):
                with self.assertRaises(ValueError):
                    self.check('documents',dict(version=1,documents=bad),info='object')
            with self.assertRaises(ValueError):
                self.check('documents',dict(version=1,documents=files),info='text')

    def test_invalid_commands_duplicates_and_fields(self):
        for value in ({}, {'op':'fixture','arg':'{}','ports':{}},
                      {'op':'fixture','arg':'{"x":{},"x":{}}','ports':{'name':'text'}},
                      {'op':'fixture','arg':'{}','ports':{'name':'text'},'effects':[]},
                      {'op':'fixture','arg':'{}','ports':{'name':'unknown'}},
                      {'op':'shell','arg':'','ports':{'name':'text'}},
                      {'op':'program','arg':'{"version":1,"steps":[false],"result":"x"}','ports':{'x':'text'}}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                graph.script_config(value)


class Programs(unittest.TestCase):
    def run_script(self, steps):
        arg = json.dumps(dict(version=1, steps=steps, result='card'))
        g = examples.cycle('Program', [
            examples.node('title', 'Title', 'input', 0),
            examples.node('card', 'Card', 'script', 1, out='object', op='program', arg=arg)
        ], [('title','card')])
        return graph.compute(g['nodes'][1], {'title':'  Example  '})

    def test_structured(self):
        self.assertEqual(self.run_script([
            dict(let='clean', op='trim', args=['title'], type='text'),
            dict(let='length', op='count', args=['clean'], type='number'),
            dict(let='card', op='record', args=['clean','length'], type='object')
        ]), {'clean':'Example', 'length':7})

    def test_template_uses_final_size(self):
        n=examples.node('result','Long text','script',0,op='template',arg='{a}'+'{b}'*100_000)
        value='a'*1_800_000
        self.assertEqual(graph.compute(n,{'a':value,'b':''}),value)
        with self.assertRaisesRegex(ValueError,'too large'):
            graph.compute(n,{'a':value,'b':'xyz'})

    def test_replay_addition_order_is_explicit(self):
        import program
        raw = json.dumps(dict(version=1,steps=[
            dict(let='total',op='add',args=['a','b','c'],type='number')], result='total'))
        self.assertEqual(program.execute(raw,{'a':1e16,'b':1.0,'c':-1e16},'number'),0.0)

    def test_reject_non_finite_constraints_and_values(self):
        import structured
        for value in (float('inf'),float('-inf'),float('nan')):
            self.assertFalse(structured.matches(value,{'type':'number'}))
            for keyword in ('minimum','maximum','enum','const'):
                child = {'type':'number',keyword:[value] if keyword=='enum' else value}
                with self.assertRaises(ValueError):
                    structured.validate(dict(type='object',properties={'num':child},
                                             required=['num'],additionalProperties=False))

    def test_no_abbreviated_private_export_flag(self):
        import packet, sys, io
        from unittest.mock import patch
        with patch.object(sys,'argv',['verify','run','--output','generated','--confirm']), \
             patch.object(sys,'stderr',new_callable=io.StringIO) as err:
            with self.assertRaises(SystemExit):
                packet.main()
        self.assertIn('unrecognized arguments',err.getvalue())

    def test_forbidden(self):
        for op in ('exec','shell','read','import','eval','add'):
            with self.assertRaises(ValueError):
                self.run_script([dict(let='card', op=op, args=['title'], type='object')])


class Packages(unittest.TestCase):
    def test_nested_fuel_and_independent_pins(self):
        def child(n):
            return examples.cycle('Strip', [
                examples.node('raw','Raw','input',0),
                examples.node('loop','Loop','loop',1,op='trim',arg='',limit=n,until='')
            ], [('raw','loop')])
        def parent(children):
            return examples.cycle('Set', [examples.node('start','Start','input',0)] + [
                examples.node('c'+str(i),'Strip','cycle',1,pin=graph.digest(c))
                for i,c in enumerate(children)
            ], [('start','c'+str(i)) for i in range(len(children))],children)
        parent([child(25)]*10)
        with self.assertRaisesRegex(ValueError,'iterations'):
            parent([child(25)]*11)
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            parent([child(1),child(2)])
        old,new=child(1),dict(child(2),version='1.0.1')
        g=parent([old,new])
        self.assertEqual(g['nodes'][1]['config']['pin'],graph.digest(old))
        self.assertEqual(g['nodes'][2]['config']['pin'],graph.digest(new))
