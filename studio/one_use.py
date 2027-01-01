"""A fixed, offline Three herbs rehearsal. The caller owns one-use action admission."""
import tempfile

import engine
import graph


_GRAPH = 'f54148e4b8e969a2068f120fddb52464d3a325d1a8305541cb92b1b038a86d47'
_REQUEST = '02667f16829683f56236f5afc6124971679b9d72dcd7159f94db9bcd50238f98'
_REASON = 'The Codex app server cannot guarantee included-only use for this request. Existing credits could be spent even with auto-reload off.'
_FAILURE = 'The offline rehearsal did not match the fixed Three herbs test.'


def plan():
    return dict(name='Three herbs', graphHash=_GRAPH, input='Mint Sage Thyme',
                expected=dict(bullet1='Mint', bullet2='Sage', bullet3='Thyme'),
                attemptLimit=1, liveAvailable=False, reason=_REASON)


def live():
    raise ValueError(_REASON)


def _definition():
    return dict(format=1, name='Three herbs', version='1.0.0', packages={},
                nodes=[
                    dict(id='note', label='Three words', kind='input', x=60, y=160,
                         out='text', config={}),
                    dict(id='draft', label='Copy in order', kind='agent', x=330, y=160,
                         out='object', config=dict(fields=['bullet1', 'bullet2', 'bullet3'],
                             prompt='Copy the three words in note into bullet1, bullet2 and bullet3 '
                                    'in order. Preserve case. Omit spaces and punctuation.')),
                ],
                edges=[{'from': 'note', 'to': 'draft', 'port': 'note', 'type': 'text', 'when': 'always'}])


def rehearse():
    definition = _definition()
    graph.require(graph.digest(definition) == _GRAPH, _FAILURE)
    fixed = plan()
    attempts = 0

    def reply(prompt, schema, *, cancel):
        nonlocal attempts
        attempts += 1
        graph.require(attempts == 1 and graph.digest([prompt, schema]) == _REQUEST
                      and cancel() is False, _FAILURE)
        return dict(fixed['expected']), dict(provider='fixture', simulated=True, tools=False)

    with tempfile.TemporaryDirectory(prefix='clauck-rehearsal-') as folder:
        runtime = engine.Engine(folder, reply)
        key = runtime.create(definition, {'note': fixed['input']}, ['inference'], call_limit=1)
        run = runtime.advance(key)
        step = run['states']['draft']
        calls = [event for event in run['events'] if event['event'] == 'inference']
        graph.require(run['status'] == step['status'] == 'completed' and run['digest'] == _GRAPH
                      and run['callBudget'] == dict(initial=1, maximum=1, used=1)
                      and attempts == step['attempts'] == len(calls) == 1
                      and calls[0]['request'] == _REQUEST and calls[0]['provenance'].get('simulated') is True
                      and step['output'] == fixed['expected'], _FAILURE)
        return dict(mode='offline', attempts=attempts, output=step['output'], providerCalls=0)
