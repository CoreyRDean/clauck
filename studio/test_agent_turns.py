"""Compare builder and execution schemas through the offline app-server fixture."""
import json
import tempfile
import unittest
from unittest.mock import patch

import builder
import codex_adapter
import engine
from examples import cycle, node
import test_codex_adapter as wire


class AgentTurns(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = engine.Engine(directory.name, self.invoke)
        self.server = wire.Offline()
        self.addCleanup(self.server.doCleanups)
        self.server.setUp()
        self.addCleanup(self.server.tearDown)
        self.turns = []
        self.source = cycle('Start', [node('note', 'Note', 'input', 0)], [])
        self.graph = cycle('Garden', [
            *self.source['nodes'],
            node('draft', 'Draft', 'agent', 1, out='object', fields=['bullet1', 'bullet2', 'bullet3'],
                 prompt='Write a bullet list.'),
            node('verify', 'Verify', 'review', 2, out='object', target='draft',
                 criteria=['Each plant appears in the note.']),
            node('revise', 'Revise', 'agent', 3, out='object', fields=['final'],
                 prompt='Revise the verified list.')
        ], [('note', 'draft'), ('draft', 'verify'), ('verify', 'revise')])
        self.answers = [
            dict(graph=json.dumps(self.graph), summary='List plants.', question=''),
            dict(bullet1='Mint', bullet2='Sage', bullet3='Thyme'),
            {'pass': True, 'evidence': 'Mint', 'feedback': 'All plants are present.'},
            dict(final='Mint, sage and thyme.')
        ]

    def invoke(self, prompt, schema, cancel=None):
        self.server.prompt = prompt
        self.server.raw = json.dumps(self.answers[len(self.turns)])
        self.turns.append((prompt, schema))
        with patch.object(wire, 'SCHEMA', schema):
            return codex_adapter.invoke(prompt, schema, cancel)

    def run_cycle(self, mode):
        proposal = builder.propose(self.source, 'Build a verified list.', self.invoke, share=True)
        self.assertEqual(proposal['graph'], self.graph)
        self.server.mode = mode
        key = self.engine.create(proposal['graph'], {'note': 'Mint, sage and thyme'}, ['inference'],
                                 call_limit=3)
        return self.engine.advance(key)

    def test_four_closed_turns(self):
        run = self.run_cycle('ok')
        self.assertEqual(run['status'], 'completed')
        self.assertEqual(run['states']['revise']['output'], self.answers[-1])
        self.assertEqual(len(self.server.children), 4)
        expected = [dict(graph='string', summary='string', question='string'),
                    dict(bullet1='string', bullet2='string', bullet3='string'),
                    {'pass': 'boolean', 'evidence': 'string', 'feedback': 'string'},
                    dict(final='string')]
        for (_, schema), fields in zip(self.turns, expected):
            self.assertEqual(schema, dict(type='object', additionalProperties=False,
                required=list(fields), properties={k: dict(type=v) for k, v in fields.items()}))
        self.assertIn('Mint, sage and thyme', self.turns[1][0])
        self.assertIn('Mint', self.turns[2][0])
        self.assertIn('Mint', self.turns[3][0])

    def test_service_error_after_proposal(self):
        run = self.run_cycle('service')
        self.assertEqual(run['status'], 'uncertain')
        self.assertEqual(run['states']['draft']['status'], 'uncertain')
        self.assertEqual(run['states']['verify']['attempts'], 0)
        self.assertEqual(run['states']['revise']['attempts'], 0)
        self.assertEqual(len(self.server.children), 2)
        self.assertNotIn('synthetic-sensitive-value', json.dumps(run))
