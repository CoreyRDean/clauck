"""Small declarative transform language v1. Expressions cannot access the host."""

from graph import TYPES, encode, loads, matches, require, shape, slug


def validate_program(raw, inputs, out):
    program = loads(raw)
    shape(program, 'version steps result', 'Program')
    require(type(program['version']) is int and program['version'] == 1, 'Expected program version 1')
    steps = program['steps']
    require(type(steps) is list and 1 <= len(steps) <= 32, 'Use 1 to 32 steps')
    types = dict(inputs)
    for step in steps:
        shape(step, 'let op args type', 'Step')
        key, op, args, kind = (step[k] for k in ('let', 'op', 'args', 'type'))
        require(slug(key) and key not in types and kind in TYPES and type(op) is str,
                'Invalid binding')
        # Each input on a wide fan-in can contribute one item to the result.
        limit = 256 if op == 'array' else 32
        require(type(args) is list and 1 <= len(args) <= limit, 'Invalid argument list')
        if op == 'literal':
            require(len(args) == 1 and matches(args[0], kind), 'Invalid literal')
        else:
            require(all(slug(a) and a in types for a in args), 'Unknown program variable')
            actual = [types[a] for a in args]
            if op == 'field':
                valid = actual == ['object', 'text']
            elif op in ('upper', 'lower', 'trim'):
                valid = actual == ['text'] and kind == 'text'
            elif op == 'concat':
                valid = set(actual) == {'text'} and kind == 'text'
            elif op == 'add':
                valid = set(actual) == {'number'} and kind == 'number'
            elif op == 'equals':
                valid = len(actual) == 2 and actual[0] == actual[1] and kind == 'boolean'
            elif op == 'count':
                valid = len(actual) == 1 and actual[0] in ('array', 'object', 'text') and kind == 'number'
            elif op == 'record':
                valid = kind == 'object' and len(set(args)) == len(args)
            elif op == 'array':
                valid = kind == 'array'
            else:
                valid = False
            require(valid, 'Unknown operation or type mismatch in ' + key)
        types[key] = kind
    result = program['result']
    require(slug(result) and types.get(result) == out, 'Invalid result binding')
    return program


def _add(args):
    # Preserve left-to-right replay results across interpreter versions.
    result = 0
    for value in args:
        result += value
    return result


def execute(raw, values, out):
    types = {k: next(t for t in TYPES if matches(v, t)) for k, v in values.items()}
    program = validate_program(raw, types, out)
    env = dict(values)
    remaining = 2_000_000
    for step in program['steps']:
        op, names = step['op'], step['args']
        args = names if op == 'literal' else [env[name] for name in names]
        if op in ('concat', 'record', 'array'):
            require(sum(len(encode(v)) for v in args) <= remaining, 'Program output too large')
        if op == 'field':
            require(args[1] in args[0], 'Missing program field')
            result = args[0][args[1]]
        else:
            functions = {'literal': lambda: args[0], 'upper': lambda: args[0].upper(),
                         'lower': lambda: args[0].lower(), 'trim': lambda: args[0].strip(),
                         'concat': lambda: ''.join(args), 'add': lambda: _add(args),
                         'record': lambda: dict(zip(names, args)), 'array': lambda: args,
                         'count': lambda: len(args[0]), 'equals': lambda: encode(args[0]) == encode(args[1])}
            result = functions[op]()
        remaining -= len(encode(result))
        require(remaining >= 0 and matches(result, step['type']), 'Invalid program result')
        env[step['let']] = result
    return env[program['result']]
