import unittest
from copy import deepcopy

import gates


def option(value):
    return dict(value=value, label=value, detail='', source='')


def field(name='answer', kind='text', **changes):
    options = [option('first'), option('second')] if kind in ('choice', 'multiple') else []
    result = dict(id=name, label=name, kind=kind, required=True, help='', source='', options=options)
    result.update(changes)
    return result


def form(mode='manual', fields=None):
    if fields is None:
        fields = [] if mode == 'adaptive' else [field()]
    return dict(version=1, mode=mode, instructions='', fields=fields)


def block(name='answer'):
    return dict(kind='field', title='', text='', source='', other='', field=name)


def design(mode):
    return dict(headline='Review', overview='Choose an answer', blocks=[block()],
                fields=[field()] if mode == 'adaptive' else [])


class GateContract(unittest.TestCase):
    def test_modes(self):
        for mode in ('manual', 'guided', 'adaptive'):
            with self.subTest(mode=mode):
                definition = form(mode)
                view = None if mode == 'manual' else design(mode)
                inputs = {'left': {'value': 0}, 'right': False}
                expected = deepcopy(dict(inputs=inputs, form=definition, design=view))
                gates.validate(definition)
                candidate = gates.prepare(definition, inputs, view)
                self.assertEqual(candidate, expected)
                self.assertEqual(gates.answers(candidate, {'answer': 'yes'}), {'answer': 'yes'})

    def test_field_counts(self):
        for mode in ('manual', 'guided'):
            fields = [field('item' + str(i)) for i in range(25)]
            gates.validate(form(mode, fields[:24]))
            for items in ([], fields):
                with self.subTest(mode=mode, count=len(items)), self.assertRaises(ValueError):
                    gates.validate(form(mode, items))

    def test_invalid_definitions(self):
        invalid = [dict(form(), version=2), dict(form(), extra=True), form('unknown'),
                   form('adaptive', [field()]), form(fields=[field(), field()])]
        for changes in (dict(required=1), dict(kind='unknown'), dict(source='port/value'),
                        dict(options=[option('x')]), dict(kind='choice', options=[option('x')]),
                        dict(kind='multiple', options=[option('x'), option('x')]),
                        dict(kind='choice', options=[option(''), option('x')]),
                        dict(kind='choice', options=[option(str(i)) for i in range(25)])):
            invalid.append(form(fields=[field(**changes)]))
        for definition in invalid:
            with self.subTest(definition=definition), self.assertRaises(ValueError):
                gates.validate(definition)

    def test_invalid_designs(self):
        pair = dict(block(''), kind='pair', source='/port', other='/port')
        for mode in ('guided', 'adaptive'):
            view = design(mode)
            bad = [dict(view, extra=''), dict(view, blocks=[]),
                   dict(view, blocks=[block(), block()]), dict(view, blocks=[block('missing')]),
                   dict(view, blocks=[dict(block(), extra='')]),
                   dict(view, blocks=[pair, block()])]
            if mode == 'guided':
                bad.append(dict(view, fields=[field()]))
            else:
                bad.extend([dict(view, fields=[]), dict(view, fields=[field(source='/port')])])
            for result in bad:
                with self.subTest(mode=mode, result=result), self.assertRaises(ValueError):
                    gates.prepare(form(mode), {'port': 'value'}, result)

    def test_prefill_is_not_a_default(self):
        definition = form(fields=[field(required=False, source='/port/a~1b/~0key')])
        candidate = gates.prepare(definition, {'port': {'a/b': {'~key': 'initial'}}})
        self.assertEqual(gates.answers(candidate, {'answer': None}), {'answer': None})
        for values in ({}, {'answer': None, 'extra': False}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                gates.answers(candidate, values)

    def test_answer_types(self):
        cases = [
            ('text', ['value'], ['', ' \t\n', 1]),
            ('paragraph', ['one\ntwo'], [False, {}]),
            ('number', [0, -1.5], [True, '1', float('nan'), float('inf'), -float('inf')]),
            ('toggle', [True, False], [0, 1, 'false']),
            ('choice', ['first'], ['other', ['first']]),
            ('multiple', [['second', 'first']], ['first', ['first', 'first'], ['other'], [1]]),
            ('object', [{'nested': [False, None]}], [[], 'object']),
            ('array', [[{'value': 0}]], [{}, 'array']),
        ]
        for kind, valid, invalid in cases:
            candidate = gates.prepare(form(fields=[field(kind=kind)]), {'port': 0})
            for value in valid:
                with self.subTest(kind=kind, value=value):
                    result = gates.answers(candidate, {'answer': value})
                    self.assertEqual(result, {'answer': value})
                    if kind == 'toggle':
                        self.assertIs(result['answer'], value)
            for value in invalid + [None]:
                with self.subTest(kind=kind, value=value), self.assertRaises(ValueError):
                    gates.answers(candidate, {'answer': value})
