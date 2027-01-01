"""Exercise the stdio process with a synthetic bridge and no installed jobs."""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest

if __package__:
    from .test_mcp import message, request
else:
    from test_mcp import message, request


WORKER = """
import mcp, os, sys, threading, types
class Session:
    def __init__(self, home, actor):
        assert actor == 'mcp'
        self.owner = threading.get_ident()
        self.calls = []
    def capabilities(self):
        return [dict(name='apply', mode='write', description='Example.',
                     title='Write', inputSchema={'type':'object'})]
    def call(self, name, args):
        print('Diagnostic')
        self.calls.append(args)
        if args.get('block'):
            print('started', file=sys.stderr, flush=True)
            assert os.read(int(sys.argv[1]), 1) == b'x'
        if args.get('fail'):
            raise RuntimeError('private detail')
        return dict(args, order=len(self.calls))
    def close(self):
        print('closed' if self.owner == threading.get_ident() else 'wrong thread',
              len(self.calls), file=sys.stderr)
sys.modules['bridge'] = types.SimpleNamespace(Session=Session)
mcp.serve()
"""


def call(key, **args):
    return request('tools/call', key, name='studio_apply', arguments=args)


class Transport(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        gate, self.release = os.pipe()
        self.addCleanup(os.close, self.release)
        with os.fdopen(gate, 'rb'):
            self.child = subprocess.Popen(
                [sys.executable, '-B', '-u', '-c', WORKER, str(gate)],
                env={'HOME': home.name}, cwd=Path(__file__).resolve().parent,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                pass_fds=(gate,), bufsize=0)
        self.addCleanup(self.stop)

    def stop(self):
        if self.child.poll() is None:
            self.child.kill()
        self.child.communicate(timeout=5)

    def read(self, stream):
        self.assertTrue(select.select([stream], [], [], 5)[0], 'No reply before EOF.')
        return stream.readline()

    def finish(self, *frames, calls=None):
        out, err = self.child.communicate(b''.join(frames), timeout=5)
        self.assertEqual(self.child.returncode, 0, err)
        replies = [json.loads(line) for line in out.split(b'\n') if line]
        self.assertTrue(all(reply['jsonrpc'] == '2.0' for reply in replies))
        self.assertEqual(err, b'' if calls is None else f'closed {calls}\n'.encode())
        self.assertEqual(len(replies), len({reply['id'] for reply in replies}))
        return {reply['id']: reply for reply in replies}

    def test_invalid_frames_never_open_a_session(self):
        frame = call(10)
        self.child.stdin.write(frame.replace(b'{', b'{"result":{},', 1))
        self.assertEqual(json.loads(self.read(self.child.stdout))['error']['code'], -32600)
        self.child.stdin.write(frame.replace(b'{', b'{"error":{},', 1))
        self.assertEqual(json.loads(self.read(self.child.stdout))['error']['code'], -32600)
        replies = self.finish(message('tools/call', 2, name='studio_apply',
                                      _meta={'io.modelcontextprotocol/clientCapabilities': {}}),
                              request('ping', 3), frame.rstrip())
        self.assertEqual(replies[2]['error']['code'], -32602)
        self.assertIn('result', replies[3])
        self.assertEqual(replies[None]['error']['code'], -32700)

    def test_legacy_handshake_obeys_wire_order(self):
        ready = message('notifications/initialized', None)
        invoke = lambda key: message('tools/call', key, name='studio_apply')
        init = lambda key: message('initialize', key, protocolVersion='2025-11-25')
        replies = self.finish(ready, init(1), invoke(2), ready, invoke(3), init(4), invoke(5), calls=2)
        self.assertEqual(replies[2]['error']['code'], -32602)
        self.assertEqual(replies[4]['error']['code'], -32602)
        self.assertEqual([replies[i]['result']['structuredContent']['order'] for i in (3, 5)], [1, 2])

    def test_queued_writes_cancellation_and_recovery(self):
        self.child.stdin.write(call('run', block=True))
        self.assertEqual(self.read(self.child.stderr), b'started\n')
        cancel = lambda key: message('notifications/cancelled', None, requestId=key)
        # A parser error confirms the reader processed both notices before release.
        self.child.stdin.write(call(2) + cancel(2) + cancel('run') + b'!\n')
        self.assertEqual(json.loads(self.read(self.child.stdout))['error']['code'], -32700)
        os.write(self.release, b'x')
        replies = self.finish(call(3, fail=True), call(4, text='雪\n'), call(5), calls=4)
        self.assertEqual(list(replies), [3, 4, 5])
        self.assertEqual(replies[3]['error']['code'], -32603)
        self.assertNotIn('private detail', str(replies))
        self.assertEqual(replies[4]['result']['structuredContent'], {'text': '雪\n', 'order': 3})
        self.assertEqual(replies[5]['result']['structuredContent']['order'], 4)

    def test_duplicate_cannot_report_failure_for_the_original_write(self):
        self.child.stdin.write(call(1, block=True))
        self.assertEqual(self.read(self.child.stderr), b'started\n')
        self.child.stdin.write(call(1))
        duplicate = json.loads(self.read(self.child.stdout))
        self.assertIsNone(duplicate['id'])
        self.assertEqual(duplicate['error']['code'], -32600)
        os.write(self.release, b'x')
        replies = self.finish(calls=1)
        self.assertEqual(replies[1]['result']['structuredContent']['order'], 1)

    def test_full_queue_rejects_only_the_excess_call(self):
        self.child.stdin.write(call(1, block=True))
        self.assertEqual(self.read(self.child.stderr), b'started\n')
        self.child.stdin.write(b''.join(call(key) for key in range(2, 10)))
        rejected = json.loads(self.read(self.child.stdout))
        self.assertEqual(rejected['id'], 9)
        self.assertEqual(rejected['error']['code'], -32600)
        os.write(self.release, b'x')
        replies = self.finish(calls=8)
        self.assertEqual(list(replies), list(range(1, 9)))
        for key, reply in replies.items():
            self.assertEqual(reply['result']['structuredContent']['order'], key)


class Output(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def test_partial_writes_preserve_complete_frames(self):
        import io
        if __package__:
            from . import mcp
        else:
            import mcp

        class ShortWriter(io.BytesIO):
            def write(self, data):
                return super().write(data[:7])

        sink = ShortWriter()
        mcp.serve(home=self.home, source=io.BytesIO(request('ping', 1) + request('ping', 2)), sink=sink)
        self.assertEqual([json.loads(line)['id'] for line in sink.getvalue().splitlines()], [1, 2])

    def test_output_failure_prevents_queued_side_effects(self):
        import io
        from unittest.mock import patch
        if __package__:
            from . import mcp
        else:
            import mcp

        class ClosedWriter(io.BytesIO):
            def write(self, data):
                return 0

        with patch.object(mcp, '_session') as session:
            mcp.serve(home=self.home, source=io.BytesIO(request('ping', 1) + call(2)), sink=ClosedWriter())
            session.assert_not_called()
