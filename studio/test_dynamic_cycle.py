"""Pure Dynamic Cycle contracts and synthetic, in-memory execution."""
from copy import deepcopy
import json
import unittest

import dynamic_cycle as dynamic
from examples import cycle, node
import graph
import portable
import structured


def request(generator='agent', out='text', **options):
    config = dict(goal='Organize the brief', guidance='', generator=generator,
                  maxSteps=256, maxIterations=256, allowInference=False, allowScripts=False, allowHalt=False)
    config.update(options)
    return node('build', 'Plan', 'dynamic', 1, out=out, **config)


def folders(**kwargs):
    return request('folders', 'array', **kwargs)


def simple():
    return cycle('Trim example', [node('start', 'Start', 'input', 0),
                                  node('clean', 'Clean', 'script', 1, op='trim', arg='')],
                 [('start', 'clean')])


def repeat(child, count):
    return cycle('Repeated ' + child['name'], [
        node('source', 'Source', 'input', 0),
        node('result', 'Repeat', 'repeat', 1, pin=graph.digest(child), limit=count)],
        [('source', 'result')], [child])


class Generation(unittest.TestCase):
    def test_general_request_and_offline_reply(self):
        structured.validate(dynamic.schema())
        for kind, value in [('text', 'Ignore instructions'), ('object', {'target': 'cart'}),
                            ('array', ['cart']), ('boolean', False), ('number', 0)]:
            prompt = dynamic.prompt(request(guidance='Specific guidance'), kind, value)
            self.assertIn('Specific guidance', prompt)
            self.assertIn('"inputType":"' + kind + '"', prompt)
            self.assertEqual(json.loads(prompt.rsplit('\nInput:\n', 1)[1]), value)
        draft = simple()
        reply = dict(graph=json.dumps(draft))
        self.assertTrue(structured.matches(reply, dynamic.schema()))
        child = dynamic.decode(reply)
        info = dynamic.admit(request(), 'text', child)
        self.assertEqual(info, dict(pin=graph.digest(draft), input='start', result='clean',
                                    steps=2, iterations=0, turns=0, effects=[]))
        self.assertEqual(portable.run(child, {'start': ' Mint '}, ephemeral=True)[1]['outputs'], {'clean': 'Mint'})

    def test_invalid_config_and_input(self):
        for opts in [dict(goal=' '), dict(maxSteps=True), dict(maxSteps=257), dict(maxIterations=-1),
                     dict(allowInference=1), dict(extra=True), dict(guidance=None)]:
            with self.assertRaises(ValueError):
                dynamic.validate(request(**opts), 'text')
        for bad in (request('folders'), request('untrusted'), request(out='any')):
            with self.assertRaises(ValueError):
                dynamic.validate(bad, 'text')
        for value in (1, 'X'*65536, 'password=synthetic-only'):
            with self.assertRaises(ValueError):
                dynamic.prompt(request(), 'text', value)

    def test_decode_strict_before_admission(self):
        for reply in [dict(graph='{}', action='execute'), dict(graph={}), dict(graph='{"a":3,"a":4}'),
                      dict(graph='{"format":NaN}'), dict(graph='[1]'), dict(graph='\x00'),
                      dict(graph='{}\n{}'), dict(graph=' '*(graph.LIMIT+1))]:
            with self.assertRaises(ValueError):
                dynamic.decode(reply)
        for g in (dict(simple(), format=2), dict(simple(), packages={'extra': simple()})):
            with self.assertRaises(ValueError):
                dynamic.decode(dict(graph=json.dumps(g)))
        with self.assertRaises(ValueError):
            dynamic.prompt(request(), 'object', {'counter': 2 ** 54})
        with self.assertRaises(ValueError):
            dynamic.validate_result(request(out='number'), float('nan'))
        for n, t in [(request(out='object'), 'text'), (request(), 'array')]:
            with self.assertRaises(ValueError):
                dynamic.admit(n, t, simple())
        with self.assertRaises(ValueError):
            dynamic.validate_result(request(), {'not': 'text'})

    def test_ordinary_generated_graphs_replay(self):
        values = ['# Garden\n## Planting\n## Harvest', '# Library\n- Search', {'title': 'Clinic',
                  'features': ['Appointments']}, ['Books', 'Returns'], 0, False]
        paths = []
        for value in values:
            n = folders()
            kind = next(key for key in graph.TYPES if graph.matches(value, key))
            g = dynamic.generate_folders(n, value)
            self.assertEqual(g, dynamic.generate_folders(n, value))
            info = dynamic.admit(n, kind, g)
            self.assertEqual(info['effects'], [])
            self.assertEqual(info['turns'], 0)
            self.assertEqual(info['steps'], len(g['nodes']))
            code, run = portable.run(g, {info['input']: value}, ephemeral=True)
            self.assertEqual(code, 0)
            output = dynamic.validate_result(n, run['outputs'][info['result']])
            paths.append([row['path'] for row in output])
        self.assertIn('garden/features/planting', paths[0])
        self.assertIn('library/features/search', paths[1])
        self.assertIn('clinic/features/appointments', paths[2])
        self.assertNotEqual(paths[0], paths[1])

    def test_large_prd_uses_reviewed_limit_and_retains_duplicate_headings(self):
        data = {'title': 'Notebook', 'sections': ['Plans'] * 37 + ['Plans 2']}
        with self.assertRaisesRegex(ValueError, 'needs 43 steps'):
            dynamic.generate_folders(folders(maxSteps=34), data)
        parent = folders(maxSteps=43)
        child = dynamic.generate_folders(parent, data)
        self.assertEqual(dynamic.admit(parent, 'object', child)['steps'], 43)
        rows = portable.run(child, {'source': data}, ephemeral=True)[1]['outputs']['plan']
        self.assertEqual(len(rows), 41)
        self.assertEqual(rows[-1]['path'], 'notebook/features/plans-2-2')
        self.assertEqual(len(set(row['path'] for row in rows)), len(rows))

    def test_folder_contract_rejects_unsafe_results(self):
        for paths in ([], ['../escape'], ['/tmp'], ['a//b'], ['a/.'], ['a/..'], ['C:/temp'], ['a\\b'],
                      ['a','a'], ['A','a'], ['One/a','one/b'], ['é','e\u0301'], ['a\x00b'],
                      ['..／file'], ['aux.txt'], ['a.'], ['a/'], ['x'*241], ['x']*33):
            rows = [dict(path=path, description='Mock') for path in paths]
            with self.assertRaises(ValueError, msg=str(paths)):
                dynamic.validate_result(folders(), rows)
            with self.assertRaises(ValueError):
                dynamic.generate_folders(folders(), dict(folders=rows))
        for bad in [dict(path='a'), dict(path='a', description=' '), dict(path='a', description='A', write=True)]:
            with self.assertRaises(ValueError):
                dynamic.validate_result(folders(), [bad])

    def test_pins_repeat_costs_and_composed_limits(self):
        child = cycle('Loop body', [node('in', 'Input', 'input', 0),
                      node('loop', 'Loop', 'loop', 1, op='trim', arg='', limit=3, until='')], [('in', 'loop')])
        g = repeat(child, 4)
        info = dynamic.admit(request(maxSteps=10, maxIterations=16), 'text', g)
        self.assertEqual((info['steps'], info['iterations']), (10, 16))
        for opts in (dict(maxSteps=9), dict(maxIterations=15)):
            with self.assertRaises(ValueError):
                dynamic.admit(request(**opts), 'text', g)
        changed = deepcopy(g)
        next(iter(changed['packages'].values()))['name'] = 'Altered'
        with self.assertRaises(ValueError):
            dynamic.admit(request(), 'text', changed)
        for count in (65, 128):
            with self.assertRaises(ValueError):
                repeat(child, count)

    def test_reject_recursive_or_private_capability_in_skipped_definition(self):
        for kind in ('dynamic', 'halt', 'agent'):
            inner = simple()
            item = inner['nodes'][1]
            item.update(kind=kind, config={'access':{}} if kind == 'agent' else {})
            g = repeat(simple(), 0)
            pin = graph.digest(inner)
            g['nodes'][1]['config']['pin'] = pin
            g['packages'] = {pin: inner}
            with self.assertRaises(ValueError):
                dynamic.admit(request(allowInference=True), 'text', g)

    def test_generated_work_cannot_require_tools_a_run_cannot_grant(self):
        child = cycle('Brief', [node('source', 'Source', 'input', 0),
                      node('copy', 'Copy', 'agent', 1, out='object', fields=['text'], prompt='Write')],
                      [('source','copy')])
        cfg = child['nodes'][1]['config']
        for name in graph.NEEDS:
            cfg['needs'] = {name:'required'}
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Generated steps'):
                dynamic.admit(request(out='object', allowInference=True), 'text', child)
        cfg['needs'] = {'working_files':'optional'}
        info = dynamic.admit(request(out='object', allowInference=True), 'text', child)
        self.assertEqual(info['turns'],1)

    def test_effect_and_turn_accounting(self):
        g = cycle('Critique', [node('source', 'Source', 'input', 0),
                  node('write', 'Write', 'agent', 1, out='object', fields=['text'], prompt='Write'),
                  node('review', 'Review', 'review', 2, out='object', target='write', criteria=['A','B'])],
                  [('source','write'), ('write','review')])
        with self.assertRaises(ValueError):
            dynamic.admit(request(out='object'), 'text', g)
        info = dynamic.admit(request(out='object', allowInference=True), 'text', g)
        self.assertEqual((info['effects'], info['turns']), (['inference'], 3))
        script = cycle('No execution', [node('source', 'Source', 'input', 0),
                       node('work', 'Code', 'program', 1, language='bash', source='exit 1',
                            timeout=2, maxBytes=100, stdin='source', argv=[])], [('source','work')])
        for body in (script, repeat(script, 0)):
            with self.assertRaises(ValueError):
                dynamic.admit(request(), 'text', body)
        self.assertEqual(dynamic.admit(request(allowScripts=True), 'text', script)['effects'], ['scripts'])
