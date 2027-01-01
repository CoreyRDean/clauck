"""Verify a local note read without a network connection or provider."""
import base64
from email.message import Message
from io import BytesIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import engine
import examples
import graph
import privacy
import packet


class OperatorLog(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.host = object.__new__(app.Studio)
        self.host.engine = engine.Engine(Path(folder.name), self.fail)
        self.host.errors = {}
        n = examples.node
        g = examples.cycle('Local check', [n('entry', 'Text', 'input', 0),
                            n('gate', 'Review', 'human', 1, prompt='Continue?')], [('entry', 'gate')])
        self.key = self.host.engine.create(g, {'entry': 'Test'}, [])
        self.host.engine.advance(self.key)
        self.note = 'Operator text <button>stop</button>\nSecond line'
        run = self.host.engine.action(self.key, 'cancel', note=self.note)
        self.ref = dict(id=self.key, digest=run['digest'], seq=run['events'][-1]['seq'])

    def post(self, op, data, session='fixture', origin='http://127.0.0.1:9010', expected=200):
        handler = object.__new__(app.Handler)
        body = graph.encode(data)
        handler.path = '/api/' + op
        handler.headers = Message()
        handler.headers['Host'] = '127.0.0.1:9010'
        handler.headers['Origin'] = origin
        handler.headers['X-Clauck'] = '1'
        handler.headers['Content-Type'] = 'application/json'
        handler.headers['Content-Length'] = str(len(body))
        handler.headers['X-Studio-Session'] = session
        handler.server = SimpleNamespace(server_port=9010, session='fixture', studio=self.host)
        handler.rfile, handler.wfile = BytesIO(body), BytesIO()
        handler.connection = Mock()
        handler.send_response, handler.send_header, handler.end_headers = Mock(), Mock(), Mock()
        handler.do_POST()
        handler.send_header.assert_any_call('Cache-Control', 'no-store')
        self.assertEqual(handler.send_response.call_args.args[0], expected)
        return graph.loads(handler.wfile.getvalue())

    def test_only_authenticated_log_can_opt_in(self):
        before = self.host.engine.peek(self.key)
        data = dict(id=self.key, display=True)
        shared = self.host.request('read', dict(data, local_log=True))
        self.assertNotIn('hasOperatorNote', str(shared))
        local = self.post('read', data)
        self.assertNotIn("Operator text", str(local))
        self.assertEqual([e['seq'] for e in local['events'] if e.get('hasOperatorNote')], [self.ref['seq']])
        self.assertEqual(self.post('operator-note', self.ref), dict(note=self.note))
        self.assertEqual(self.host.engine.peek(self.key), before)
        for bad in [dict(session=''), dict(origin='null')]:
            result = self.post('operator-note', self.ref, **bad, expected=403)
            self.assertNotIn('note', result)
        with self.assertRaises(ValueError):
            self.host.request('operator-note', self.ref)

    def test_saved_router_notes_and_private_evidence(self):
        router = next(g for g in examples.library() if g['name'] == 'Review router')
        self.host.library = self.host.engine.root / 'graphs'
        self.host.library.mkdir()
        self.host.delivery = SimpleNamespace(root=self.host.engine.root / 'copies')
        self.host.delivery.root.mkdir()
        pin = self.host.save_graph(router)
        saved, = self.host.saved_graphs([])
        for command, status in [('reject', 'rejected'), ('cancel', 'cancelled'), ('approve', 'completed')]:
            with self.subTest(command=command):
                key = self.host.engine.create(saved, {'ready': True}, [])
                waiting = self.host.engine.advance(key)
                note = command + ' operator note\nSecond line'
                gate = {} if command == 'cancel' else dict(node='gate', token=waiting['states']['gate']['token'])
                run = self.host.engine.action(key, command, note=note, **gate)
                if command == 'approve':
                    run = self.host.engine.advance(key)
                self.assertEqual(run['status'], status)
                display = self.post('read', dict(id=key, display=True))
                self.assertEqual(display['digest'], pin)
                self.assertNotIn('operator note', str(display))
                event, = [e for e in display['events'] if e.get('hasOperatorNote')]
                self.assertEqual((event['event'], event['node']), (command, gate.get('node', '')))
                ref = dict(id=key, digest=pin, seq=event['seq'])
                self.assertEqual(self.post('operator-note', ref), dict(note=note))
                data = dict(id=key, confirmPrivate=True)
                if command == 'approve':
                    reply = self.post('evidence', data)
                    files = packet.verify(base64.b64decode(reply['data']), reply['sha256'])
                    self.assertEqual(graph.loads(files['journal.json']), run)
                    self.assertNotIn(b'operator note', files['graph.json'])
                else:
                    self.assertNotIn('data', self.post('evidence', data, expected=400))
                    self.assertEqual(self.host.engine.peek(key), run)

    def test_invalid_binding_and_screening(self):
        for override in [dict(seq=1), dict(seq=False), dict(seq=0), dict(seq=99),
                         dict(digest='changed'), dict(extra=True)]:
            with self.subTest(override=override):
                result = self.post('operator-note', {**self.ref, **override}, expected=400)
                self.assertNotIn('note', result)
        with patch.object(privacy, 'screen', side_effect=privacy.Sensitive()):
            self.assertNotIn('note', self.post('operator-note', self.ref, expected=400))
        self.assertEqual(self.post('operator-note', self.ref), dict(note=self.note))
        event = self.host.engine.peek(self.key)['events'][-1]
        for change in [dict(event='report'), dict(actor='agent'), dict(note=' '), dict(graph='other')]:
            self.assertIsNone(app._operator_note({**event, **change}, self.ref['digest']))


if __name__ == '__main__':
    unittest.main()
