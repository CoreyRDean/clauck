"""Verify capability redemption using synthetic picker messages only."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import graph
import ref_grants


ONE, TWO = '1' * 32, '2' * 32


def line(ticket, paths):
    return graph.encode(dict(ticket=ticket, paths=paths)) + b'\n'


class Input:
    """Run deterministic page actions between successive native writes."""
    def __init__(self, *items):
        self.items = iter(items)

    def readline(self, size):
        assert size == 16385
        for item in self.items:
            if callable(item):
                item()
            else:
                return item
        return b''


class PickerTest(unittest.TestCase):
    def setUp(self):
        self.picker = ref_grants.Picker()
        self.store = Mock()

    def reject(self, data):
        with self.assertRaisesRegex(ValueError, 'Choose') as err:
            self.picker.preview(data, self.store)
        self.assertNotIn('/synthetic', str(err.exception))

    def test_only_the_registered_paths_are_available_once(self):
        paths = ['/synthetic/雪.md', '/synthetic/field notes.zip']
        self.reject(dict(ticket=ONE))
        self.reject(dict(paths=paths))

        def use():
            for bad in (None, {}, {'paths':paths}, {'ticket':ONE, 'paths':paths},
                        {'ticket':[]}, {'ticket':ONE + '\n'}, {'ticket':'/synthetic/other'}):
                self.reject(bad)
            self.store.prepare.assert_not_called()
            self.picker.preview(dict(ticket=ONE), self.store)
            self.reject(dict(ticket=ONE))

        self.picker.listen(Input(line(ONE, paths), use, line(TWO, paths)))
        self.reject(dict(ticket=TWO))  # EOF revokes the unused ticket.
        self.store.prepare.assert_called_once_with(paths)

    def test_replacement_expiry_and_failed_preview(self):
        paths = ['/synthetic/a.md']
        def failed():
            self.reject(dict(ticket=ONE))
            self.store.prepare.side_effect = ValueError('Unreadable source')
            with self.assertRaisesRegex(ValueError, 'Unreadable source'):
                self.picker.preview(dict(ticket=TWO), self.store)
            self.reject(dict(ticket=TWO))
        def expired():
            with patch('ref_grants.time.monotonic', return_value=1000):
                self.reject(dict(ticket='3' * 32))
        with patch('ref_grants.time.monotonic', return_value=1):
            self.picker.listen(Input(line(ONE, paths), line(TWO, paths), failed,
                                     line('3' * 32, paths), expired))
        self.store.prepare.assert_called_once_with(paths)

    def test_malformed_control_input_cannot_read(self):
        for raw in (b'not-json\n', b'{}\n', b'\xff\n', b'x'*16385,
                    line(ONE, ['/synthetic/a'])[:-1],
                    line(ONE, ['relative']), line(ONE, []), line(ONE, ['/synthetic/a']*9),
                    line(ONE, ['/synthetic/'+'x'*1025]), line(ONE, ['/synthetic/x\ny']),
                    line(ONE, ['/synthetic/a']).replace(b'"paths"', b'"paths":[],"paths"')):
            picker = ref_grants.Picker()
            picker.listen(BytesIO(raw))
            with self.assertRaises(ValueError):
                picker.preview(dict(ticket=ONE), self.store)
        self.store.prepare.assert_not_called()

    def test_real_review_uses_native_selection_but_not_ticket_as_grant(self):
        with tempfile.TemporaryDirectory(dir='.') as folder:
            root = Path(folder).resolve()
            source = root / 'outline.md'
            source.write_text('synthetic local text')
            store = ref_grants.Store(root / 'studio')
            result = {}
            def use():
                result.update(self.picker.preview(dict(ticket=ONE), store))
            self.picker.listen(Input(line(ONE, [str(source)]), use))
            self.assertNotIn(str(root), str(result))
            self.assertNotIn('synthetic local text', str(result))
            ids = ['S1/outline.md']
            with self.assertRaises(ValueError):
                store.bind(ONE, TWO, ids)
            receipt = store.bind(result['token'], TWO, ids)
            self.assertEqual(store.open(TWO, receipt), {ids[0]: b'synthetic local text'})

    def test_native_replay_and_oversized_frame_recovery(self):
        paths = ['/synthetic/chosen.md']
        raw = b'x'*16385 + line(ONE, ['/synthetic/wrong.md']) + line(ONE, paths)
        stream = BytesIO(raw)
        def consume():
            self.picker.preview(dict(ticket=ONE), self.store)
        def replay():
            self.reject(dict(ticket=ONE))
        self.picker.listen(Input(stream.readline(16385), stream.readline(16385), stream.readline(16385),
                                 consume, line(ONE, paths), replay))
        self.store.prepare.assert_called_once_with(paths)

    def test_request_can_arrive_before_registration(self):
        paths = ['/synthetic/chosen.md']
        def request():
            with patch.object(self.picker._ready, 'wait', side_effect=lambda timeout:
                              self.picker._register(line(ONE, paths))):
                self.picker.preview(dict(ticket=ONE), self.store)
        self.picker.listen(Input(request))
        self.store.prepare.assert_called_once_with(paths)

    def test_malformed_frame_does_not_replace_an_approved_path(self):
        paths = ['/synthetic/chosen.md']
        def request():
            self.picker.preview(dict(ticket=ONE), self.store)
        self.picker.listen(Input(line(ONE, paths), line(ONE, ['/synthetic/replacement.md']),
                                 line(TWO, ['/synthetic/../other']), request))
        self.store.prepare.assert_called_once_with(paths)

    def test_handler_authenticates_before_redeeming(self):
        import app
        from email.message import Message
        from types import SimpleNamespace

        paths = ['/synthetic/a.md']
        def request(operation, data):
            self.assertEqual(operation, 'reference-preview')
            return self.picker.preview(data, self.store)
        dispatch = Mock(side_effect=request)
        server = SimpleNamespace(server_port=51511, session='synthetic', studio=SimpleNamespace(request=dispatch))
        def post(session, data):
            handler = app.Handler.__new__(app.Handler)
            handler.server = server
            handler.path = '/api/reference-preview'
            handler.connection = Mock()
            body = graph.encode(data)
            handler.rfile = BytesIO(body)
            handler.headers = Message()
            for key, value in [('Host', '127.0.0.1:51511'), ('X-Studio-Session', session),
                               ('Origin', 'http://127.0.0.1:51511'), ('X-Clauck', '1'),
                               ('Content-Type', 'application/json'), ('Content-Length', str(len(body)))]:
                handler.headers[key] = value
            codes = []
            handler.reply = lambda value, status=200: codes.append(status)
            handler.do_POST()
            return codes
        def use():
            self.assertEqual(post('invalid', dict(ticket=ONE)), [403])
            dispatch.assert_not_called()
            self.assertEqual(post(server.session, dict(paths=paths)), [400])
            self.store.prepare.assert_not_called()
            self.assertEqual(post(server.session, dict(ticket=ONE)), [200])
            self.assertEqual(post(server.session, dict(ticket=ONE)), [400])
        self.picker.listen(Input(line(ONE, paths), use))
        self.store.prepare.assert_called_once_with(paths)
