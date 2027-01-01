"""Exercise both local transports with the real Studio, journals and graph store."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import bridge
import cli
import examples
import graph
import mcp
import rehearsal
import workspace


def frame(method, key=None, **params):
    message = dict(jsonrpc='2.0', method=method, params=params)
    if key is not None:
        message['id'] = key
    return message


def tool(key, name, **arguments):
    return frame('tools/call', key, name='studio_' + name, arguments=arguments)


class BridgeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / 'studio'
        self.cycle = examples.cycle('Bridge sample', [
            examples.node('text', 'Text', 'input', 0),
            examples.node('trim', 'Trim', 'script', 1, op='trim', arg='')
        ], [('text', 'trim')])
        self.start = dict(graph=self.cycle, occurrence='a' * 32, grants=[],
                          inputs={'text': '  Café 01\r\n'})
        guard = patch.object(bridge.app.Studio, 'infer', side_effect=AssertionError('Unexpected inference'))
        self.infer = guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(self.infer.assert_not_called)

    def client(self, actor):
        session = bridge.Session(home=self.home, actor=actor)
        self.addCleanup(session.close)
        return session

    def command(self, *args, data=None):
        source = io.StringIO('' if data is None else json.dumps(data))
        out, err = io.StringIO(), io.StringIO()
        with patch.multiple(sys, stdin=source, stdout=out, stderr=err):
            code = cli.main(['--home', str(self.home), '--json', *args])
        self.assertEqual(code, 0, err.getvalue())
        return json.loads(out.getvalue())

    def exchange(self, *messages):
        raw = ''.join(json.dumps(m) + '\n' for m in messages).encode()
        source = io.TextIOWrapper(io.BytesIO(raw), encoding='utf-8')
        out = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')
        with source, out, patch.multiple(sys, stdin=source, stdout=out):
            self.assertEqual(cli.main(['--home', str(self.home), 'mcp']), 0)
            replies = [json.loads(line) for line in out.buffer.getvalue().splitlines()]
        self.assertEqual([r['id'] for r in replies], [m['id'] for m in messages if 'id' in m])
        self.assertTrue(all(r['jsonrpc'] == '2.0' for r in replies))
        return replies

    def calls(self, *messages):
        init = frame('initialize', 'init', protocolVersion='2025-11-25', capabilities={},
                     clientInfo={'name': 'test', 'version': '1'})
        first, *rest = self.exchange(init, frame('notifications/initialized'), *messages)
        self.assertEqual(first['result']['protocolVersion'], '2025-11-25')
        self.assertIn('tools', first['result']['capabilities'])
        return rest

    def result(self, reply):
        result = reply['result']
        self.assertFalse(result['isError'], result)
        self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
        return result['structuredContent']

    def test_commands_describe_and_discover_share_schemas_without_opening_workspace(self):
        commands = self.command('commands')
        by_name = {op['name']: op for op in commands}
        self.assertEqual(len(by_name), len(commands))
        self.assertTrue(workspace.OPS <= by_name.keys())
        for name, entry in by_name.items():
            with self.subTest(name=name):
                self.assertEqual(self.command('describe', name), entry)
                schema = entry['inputSchema']
                self.assertFalse(schema['additionalProperties'])
                self.assertTrue(set(schema['required']) <= schema['properties'].keys())

        meta = {mcp.META + 'protocolVersion': mcp.VERSION, mcp.META + 'clientCapabilities': {}}
        discover, listed, validate = self.exchange(
            frame('server/discover', 1, _meta=meta), frame('tools/list', 2, _meta=meta),
            frame('tools/call', 3, _meta=meta, name='studio_validate', arguments={}))
        self.assertIn(mcp.VERSION, discover['result']['supportedVersions'])
        self.assertTrue(validate['result']['isError'])
        tools = listed['result']['tools']
        visible = {t['name']: t for t in tools}
        self.assertEqual(len(visible), len(tools))
        expected = {'studio_' + op['name'] for op in self.client('mcp').capabilities()}
        self.assertEqual(visible.keys(), expected)
        for key, item in visible.items():
            entry = by_name[key[len('studio_'):]]
            self.assertEqual(item['inputSchema'], entry['inputSchema'])
            self.assertEqual(item['annotations']['readOnlyHint'], entry['mode'] == 'read')
            self.assertNotIn(entry['mode'], ('operator', 'account', 'export'))
        for hidden in ('status', 'select-provider', 'draft-load', 'evidence', 'schedule-fire',
                       'catalog-sources', 'publish-submit', 'report'):
            self.assertIn(hidden, by_name)
            self.assertNotIn('studio_' + hidden, visible)
        self.assertFalse(self.home.exists())

    def test_saved_graph_and_preview_round_trip_across_transports(self):
        saved = self.command('save', data=dict(graph=self.cycle))
        pin = graph.digest(self.cycle)
        self.assertEqual(saved['digest'], pin)
        edit = dict(graph=self.cycle, expected=pin, changes=[dict(op='rename', name='Revised')])
        read, preview, stale, listed = self.calls(
            tool(1, 'graph-read', pin=pin), tool(2, 'graph-edit', **edit),
            tool(3, 'graph-edit', **dict(edit, expected='0' * 64)), tool(4, 'graph-list'))
        self.assertEqual(self.result(read), dict(graph=self.cycle, digest=pin))
        revised = dict(self.cycle, name='Revised')
        self.assertEqual(self.result(preview), self.command('graph-edit', data=edit))
        self.assertEqual(self.result(preview)['graph'], revised)
        self.assertTrue(stale['result']['isError'])
        self.assertIn('changed', stale['result']['content'][0]['text'].lower())
        self.assertEqual([g['pin'] for g in self.result(listed)['items'] if g['origin'] == 'saved'], [pin])
        saved_again, = self.calls(tool(1, 'save', graph=revised))
        new_pin = self.result(saved_again)['digest']
        self.assertEqual(new_pin, graph.digest(revised))
        for key, value in ((pin, self.cycle), (new_pin, revised)):
            self.assertEqual(self.command('graph-read', data={'pin': key})['graph'], value)

    def test_builder_source_choice_matches_a_checked_local_edit(self):
        import builder
        from copy import deepcopy
        node, cycle = examples.node, examples.cycle
        g = cycle('Spot check', [
            node('left', 'First', 'input', 0), node('right', 'Second', 'input', 0),
            node('owner', 'Review', 'human', 1, prompt='Accept the original?')],
            [('left', 'owner')])
        original = deepcopy(g)
        original['nodes'].append(node('trim', 'Preview', 'script', 2, op='trim', arg=''))
        original['edges'].append({'from':'left', 'to':'trim', 'port':'entry', 'type':'text', 'when':'always'})
        before = graph.digest(graph.validate(original))
        edge = dict(original['edges'][-1], **{'from':'right'})
        change = dict(graph=original, expected=before, changes=[
            dict(op='disconnect', to='trim', port='entry'), dict(op='connect', edge=edge)])
        window = bridge.app.Studio(self.home / 'window')
        self.addCleanup(window.stop)
        local = window.request('graph-edit', change)
        other = self.calls(tool(1, 'graph-edit', **change))[0]
        self.assertEqual(local, self.result(other))
        self.assertEqual(local, self.command('graph-edit', data=change))
        self.assertEqual(before, graph.digest(original))

        reply = deepcopy(original)
        reply['nodes'][2]['config'] = {}
        reply['edges'][-1]['from'] = 'absent'
        offers = []
        def offline(prompt, schema):
            self.assertNotIn('Accept the original?', prompt)
            return dict(graph=graph.encode(reply).decode(), question='', summary='Index'), dict(simulated=True)
        with self.assertRaises(builder.InvalidProposal):
            builder.propose(g, 'Add the preview.', offline,
                            offer_connection=lambda wire, base, check: offers.append(check))
        proposal = offers[0]('right')
        self.assertEqual(local['graph'], proposal['graph'])
        self.assertEqual(proposal['effects'], local['summary']['effectsAfter'])
        self.assertEqual(graph.digest(proposal['graph']), local['digest'])
        steps = rehearsal.preview(local['graph'], dict(left=' A ', right=' B '))['steps']
        by_id = {step['id']: step for step in steps}
        self.assertEqual(by_id['trim']['output'], 'B')
        self.assertEqual(by_id['owner']['status'], 'blocked')
        self.assertFalse(list(window.runs.iterdir()))
        self.assertFalse(list(window.library.iterdir()))

    def test_steering_compares_one_edit_across_builder_window_cli_and_mcp(self):
        # A manual review in a pinned child must survive the delayed edit.
        node, cycle = examples.node, examples.cycle
        child = cycle('Design', [node('draft', 'Design', 'input', 0),
                      node('approve', 'Design review', 'human', 1, prompt='Keep this design?')],
                      [('draft', 'approve', 'value')])
        pin = graph.digest(child)
        original = cycle('Workshop', [
            node('brief', 'Idea', 'input', 0),
            node('draft', 'Plan', 'script', 1, op='trim', arg=''),
            node('review', 'Approve', 'cycle', 2, pin=pin)],
            [('brief', 'draft', 'value'), ('draft', 'review', 'draft')], [child])
        before = graph.digest(original)
        data = dict(graph=original, expected=before,
                    changes=[dict(op='update', id='draft', fields=dict(label='Plan the encounter'))])
        window = bridge.app.Studio(self.home / 'window')
        try:
            local = window.request('build', dict(graph=original, mode='local',
                                                 intent='Rename node draft to Plan the encounter'))
            preview = window.request('graph-edit', data)
            stale = dict(data, graph=preview['graph'])
            with self.assertRaisesRegex(ValueError, 'changed'):
                window.request('graph-edit', stale)
        finally:
            window.stop()
        remote, rejected = self.calls(tool(1, 'graph-edit', **data), tool(2, 'graph-edit', **stale))
        self.assertEqual(preview, self.command('graph-edit', data=data))
        self.assertEqual(preview, self.result(remote))
        self.assertTrue(rejected['result']['isError'])
        self.assertEqual(local['base'], before)
        self.assertEqual(local['graph'], preview['graph'])
        self.assertEqual(preview['previous'], before)
        self.assertEqual(graph.digest(original), before)
        self.assertEqual(preview['graph']['packages'], {pin: child})
        self.assertEqual(preview['graph']['nodes'][1]['label'], 'Plan the encounter')
        result = rehearsal.preview(preview['graph'], {'brief': '  garden  '})
        self.assertEqual(result['steps'][1]['output'], 'garden')
        self.assertEqual(result['steps'][-1]['status'], 'blocked')
        self.assertIn('Design review', result['steps'][-1]['reason'])

    def test_library_welcome_preserves_manual_review_across_clients(self):
        for name in ('codex_adapter._run', 'provider_review.status', 'trial_state.locked',
                     'appearance.read', 'codex_path.discover', 'subprocess.Popen'):
            guard = patch(name, side_effect=AssertionError(name))
            blocked = guard.start()
            self.addCleanup(guard.stop)
            self.addCleanup(blocked.assert_not_called)

        def no_preference(home):
            self.assertEqual(home, self.home)
            return None

        preference = patch('provider.read', side_effect=no_preference)
        preference.start()
        self.addCleanup(preference.stop)
        folder = Path(__file__).resolve().parents[1] / 'examples' / 'studio'
        cycle = graph.loads((folder / 'library-welcome.json').read_bytes())
        values = graph.loads((folder / 'inputs' / 'library-welcome.json').read_bytes())
        pin = graph.digest(cycle)
        self.assertEqual(self.command('graph-read', data=dict(pin=pin))['graph'], cycle)
        request = dict(graph=cycle, inputs=values, grants=[], occurrence='b' * 32)
        started = self.command('start', data=request)
        self.assertTrue(started['created'])
        key = started['id']
        waiting = self.command('read', data=dict(id=key))
        self.assertEqual(waiting['grants'], [])
        self.assertEqual(waiting['status'], 'waiting')
        self.assertNotIn('output', waiting['states']['final'])
        ref = dict(id=key, node='review', token=waiting['states']['review']['token'])
        replay, decision, denied, after = self.calls(
            tool(1, 'start', **request), tool(2, 'decision', **ref),
            tool(3, 'action', command='approve', **ref), tool(4, 'read', id=key))
        self.assertEqual(self.result(replay), dict(id=key, created=False))
        self.assertEqual(self.result(decision)['candidate'], 'Welcome to River Library!')
        self.assertTrue(denied['result']['isError'])
        self.assertIn('operator', denied['result']['content'][0]['text'])
        self.assertEqual(self.result(after), waiting)

        # An independent MCP start must reach the same checkpoint.
        session = self.client('mcp')
        second = session.call('start', dict(request, occurrence='c' * 32))
        self.assertTrue(second['created'])
        self.assertNotEqual(key, second['id'])
        session.studio.wait_for_work()
        pending = self.command('read', data=dict(id=second['id']))
        self.assertEqual(pending['status'], 'waiting')
        self.assertEqual(pending['states']['review']['candidate'], 'Welcome to River Library!')
        self.assertNotIn('output', pending['states']['final'])

    def test_cli_start_mcp_replay_and_conflict_preserve_one_completed_run(self):
        started = self.command('start', data=self.start)
        self.assertTrue(started['created'])
        key = started['id']
        snapshot = self.command('read', data=dict(id=key))
        self.assertEqual(snapshot['status'], 'completed')
        self.assertEqual(snapshot['inputs'], self.start['inputs'])
        self.assertEqual(snapshot['states']['trim']['output'], 'Café 01')
        repeat, conflict, read, inbox = self.calls(
            tool(1, 'start', **self.start),
            tool(2, 'start', **dict(self.start, inputs={'text': 'different'})),
            tool(3, 'read', id=key), tool(4, 'inbox'))
        self.assertEqual(self.result(repeat), dict(id=key, created=False))
        self.assertTrue(conflict['result']['isError'])
        self.assertEqual(self.result(read), snapshot)
        self.assertEqual([r['id'] for r in self.result(inbox)['runs']], [key])

    def test_mcp_start_finishes_offline_and_cli_can_read(self):
        session = self.client('mcp')
        started = session.call('start', self.start)
        self.assertTrue(started['created'])
        session.studio.wait_for_work()
        snapshot = self.command('read', data=dict(id=started['id']))
        self.assertEqual(snapshot['status'], 'completed')
        self.assertEqual(snapshot['states']['trim']['attempts'], 1)
        self.assertEqual(snapshot['states']['trim']['output'], 'Café 01')

    def test_report_schema_accepts_version_from_read(self):
        started = self.command('start', data=self.start)
        run = self.command('read', data=dict(id=started['id']))
        version = run['states']['trim']['version']
        self.assertIsInstance(version, str)
        schema = self.command('describe', 'report')['inputSchema']
        self.assertEqual(schema['properties']['version']['type'], 'string')

    def test_mcp_rejects_unlisted_and_restricted_calls_without_creating_runs(self):
        hidden, human, grants, send, wrong_type, inbox = self.calls(
            tool(1, 'report'), tool(2, 'action', id='a' * 32, command='approve'),
            tool(3, 'start', **dict(self.start, grants=['inference'])),
            tool(4, 'build', graph=self.cycle, mode='codex', intent='Rename the graph'),
            tool(5, 'start', **dict(self.start, step=1)), tool(6, 'inbox'))
        self.assertEqual(hidden['error']['code'], -32602)
        for reply in (human, grants, send, wrong_type):
            self.assertTrue(reply['result']['isError'])
            self.assertNotIn('structuredContent', reply['result'])
        self.assertEqual(self.result(inbox)['runs'], [])

    def test_closed_session_and_unknown_fields_do_not_open_workspace(self):
        client = self.client('cli')
        for field in ('home', 'actor', 'confirmed'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                client.call('save', {'graph': self.cycle, field: 'extra'})
        with self.assertRaises(ValueError):
            client.call('unknown', {})
        client.close()
        with self.assertRaises(ValueError):
            client.call('save', dict(graph=self.cycle))
        self.assertFalse(self.home.exists())

    def test_malformed_local_build_returns_tool_error_and_session_continues(self):
        args = dict(mode='local', intent='rename node alpha to beta',
                    graph={'nodes': [{'id': 1, 'label': 'X'}]})
        bad, good = self.calls(tool(1, 'build', **args), tool(2, 'validate', graph=self.cycle))
        self.assertNotIn('error', bad)
        self.assertTrue(bad['result']['isError'], bad)
        self.assertEqual(self.result(good)['digest'], graph.digest(self.cycle))
        frames = [dict(id=1, name='build', arguments=args),
                  dict(id=2, name='validate', arguments=dict(graph=self.cycle))]
        source = io.StringIO(''.join(json.dumps(item) + '\n' for item in frames))
        out = io.StringIO()
        with patch.multiple(sys, stdin=source, stdout=out, stderr=io.StringIO()):
            self.assertEqual(cli.main(['--home', str(self.home), 'session']), 1)
        error, success = map(json.loads, out.getvalue().splitlines())
        self.assertEqual(error['id'], 1)
        self.assertIn('error', error)
        self.assertEqual(success['id'], 2)
        self.assertEqual(success['result']['digest'], graph.digest(self.cycle))


if __name__ == '__main__':
    unittest.main()
