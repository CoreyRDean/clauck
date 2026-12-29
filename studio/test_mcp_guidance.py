"""Check Studio discovery and optional next steps over the MCP wire."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

if __package__:
    from . import mcp
    from .test_mcp import request
else:
    import mcp
    from test_mcp import request


class Guidance(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / 'private'

    def exchange(self, *frames):
        output = io.BytesIO()
        mcp.serve(home=self.home, source=io.BytesIO(b''.join(frames)), sink=output)
        return [json.loads(line)['result'] for line in output.getvalue().splitlines()]

    def test_discovery_explains_local_limits_without_opening_workspace(self):
        info, listing = self.exchange(request('server/discover', 1), request('tools/list', 2))
        descriptions = {tool['name']: tool['description'] for tool in listing['tools']}
        self.assertIn('studio_graph-list', info['instructions'])
        self.assertIn('studio_graph-read', descriptions['studio_graph-list'])
        self.assertIn('studio_validate', descriptions['studio_graph-read'])
        self.assertIn('grants', descriptions['studio_start'])
        self.assertIn('studio_read', descriptions['studio_start'])
        self.assertIn('mode', descriptions['studio_build'])
        self.assertNotIn('ticket', descriptions['studio_build'])
        build = next(tool for tool in listing['tools'] if tool['name'] == 'studio_build')
        self.assertNotIn('ticket', build['title'])
        self.assertIn('public', descriptions['studio_catalog-review'])
        self.assertFalse(self.home.exists())

    def test_save_suggests_reading_the_exact_saved_graph(self):
        import examples
        graph = examples.cycle('Fixture', [
            examples.node('text', 'Text', 'input', 0),
            examples.node('trim', 'Trim', 'script', 1, op='trim', arg='')
        ], [('text', 'trim')])
        saved, = self.exchange(request('tools/call', 1, name='studio_save', arguments=dict(graph=graph)))
        step, = saved['_meta']['clauck.studio/nextSteps']
        self.assertEqual(step['name'], 'studio_graph-read')
        self.assertEqual(step['arguments'], dict(pin=saved['structuredContent']['digest']))
        read, = self.exchange(request('tools/call', 2, name=step['name'], arguments=step['arguments']))
        self.assertEqual(read['structuredContent']['graph'], graph)

    def test_optional_guidance_cannot_overflow_an_otherwise_valid_reply(self):
        result = {'content': [{'type': 'text', 'text': 'saved'}], 'isError': False}
        result['_meta'] = {'other': True}
        full = dict(result, _meta={'other': True, 'clauck.studio/nextSteps': [{'title': 'x' * 256}]})
        output = io.BytesIO()
        with patch.object(mcp, 'MAX_REPLY', 160):
            mcp._write(output, 1, {'result': full})
        self.assertEqual(json.loads(output.getvalue())['result'], result)

    def test_next_steps_expose_only_available_reads_and_never_dispatch(self):
        session = Mock()
        session.capabilities.return_value = [
            dict(name=name, mode=mode, title='Example', description='Example',
                 inputSchema={'type': 'object'})
            for name, mode in [('start', 'effect'), ('read', 'read')]]
        payload = dict(id='example', created=True)
        session.call.side_effect = [payload, ValueError('Denied'), payload, payload]
        hints = [dict(title='Inspect run', operation='read', arguments={'id': 'example'}),
                 dict(title='Repeat', operation='start', arguments={}),
                 dict(title='Decide', operation='approve', arguments={})]
        helper = Mock()
        helper.next_steps.side_effect = [hints, RuntimeError('private'), []]
        module = (mcp.__package__ + '.' if mcp.__package__ else '') + 'suggestions'
        with patch.object(mcp, '_session', return_value=session), patch.dict(sys.modules, {module: helper}):
            success, denied, failed_hint, no_hints = self.exchange(
                *(request('tools/call', i, name='studio_start') for i in range(4)))
        self.assertEqual(success['_meta']['clauck.studio/nextSteps'], [
            dict(title='Inspect run', name='studio_read', arguments={'id': 'example'})])
        self.assertTrue(denied['isError'])
        for reply in (denied, failed_hint, no_hints):
            self.assertNotIn('_meta', reply)
        for reply in (success, failed_hint, no_hints):
            self.assertFalse(reply['isError'])
            self.assertEqual(reply['structuredContent'], payload)
            self.assertEqual(json.loads(reply['content'][0]['text']), payload)
        self.assertEqual(session.call.call_count, 4)
        self.assertEqual(helper.next_steps.call_count, 3)
        helper.next_steps.assert_called_with('start', payload, actor='mcp')
