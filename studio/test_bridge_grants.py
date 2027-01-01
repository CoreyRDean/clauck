"""Exercise Studio authority with private journals and a simulated model."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import bridge
import cli
import examples
import graph


class Authority(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / 'workspace'
        stderr = patch('sys.stderr', io.StringIO())
        stderr.start()
        self.addCleanup(stderr.stop)
        self.model = Mock(side_effect=AssertionError('Unexpected model dispatch'))
        self.local, self.review, self.mixed = examples.library()[:3]

    def session(self, actor):
        session = bridge.Session(self.home, actor=actor)
        self.addCleanup(session.close)
        session.studio = app.Studio(self.home, invoke=self.model)
        return session

    def test_blocked_install_does_not_initialize_workspace(self):
        data = dict(name='sample', version='1.0.0', confirm=True, preview='sample',
                    acceptLicense='MIT')
        for actor in ('mcp', 'cli'):
            with self.subTest(actor=actor), patch.object(app.Studio, 'request') as request:
                home = self.home / actor
                session = bridge.Session(home, actor=actor)
                self.addCleanup(session.close)
                with self.assertRaises(ValueError):
                    session.call('catalog-install', data)
                request.assert_not_called()
                self.assertFalse(home.exists())

    def test_mcp_denies_private_and_operator_writes_before_dispatch(self):
        session = self.session('mcp')
        visible = {item['name'] for item in session.capabilities()}
        denied = {
            'select-provider': dict(choice='codex', revision=None, credits=True),
            'schedule-tick': dict(confirmed=True),
            'catalog-install': dict(name='sample', version='1.0.0', confirm=True,
                                    preview='sample', acceptLicense='MIT'),
            'draft-save': dict(pin='', version='', graph=self.local, intent='Save'),
            'report': dict(id='run', node='gate', version=1, text='Ready'),
            'deliver': dict(id='run', occurrence='b'*32, confirmPrivate=True),
            'evidence': dict(id='run', confirmPrivate=True),
            'status': {},
        }
        self.assertFalse(visible.intersection(denied))
        denied.update({'catalog-search': dict(online=True),
                       'catalog-review': dict(source='private', name='sample', version='1.0.0'),
                       'save': dict(graph=self.local, actor='cli')})
        with patch.object(session.studio, 'request') as request:
            for name, data in denied.items():
                with self.subTest(name=name), self.assertRaises(ValueError):
                    session.call(name, data)
            request.assert_not_called()

    def test_human_actions_require_operator_even_with_current_token(self):
        for actor in ('mcp', 'cli'):
            session = self.session(actor)
            engine = session.studio.engine
            key = engine.create(self.review, {'ready': True}, [])
            held = engine.advance(key)
            token = held['states']['gate']['token']
            with patch.object(session.studio, 'request') as request:
                for command in ('approve', 'respond', 'reject', 'revise', 'refresh', 'extend'):
                    with self.subTest(actor=actor, command=command), self.assertRaises(ValueError):
                        session.call('action', dict(id=key, command=command, node='gate', token=token))
                request.assert_not_called()
            self.assertEqual(held, engine.peek(key))

    def test_mcp_cannot_grant_or_hide_inference(self):
        session = self.session('mcp')
        child = self.mixed
        nested = examples.cycle('Nested', [
            examples.node('note', 'Observation', 'input', 0),
            examples.node('child', 'Classify', 'cycle', 1, out='object', pin=graph.digest(child))
        ], [('note', 'child')], [child])
        self.assertEqual(graph.effects(nested), ['inference'])
        for grants in ([], ['inference'], ['inference', 'usageCredits']):
            with self.subTest(grants=grants), self.assertRaises(ValueError):
                session.call('start', dict(graph=nested, inputs={'note': 'Snow'}, grants=grants,
                                           occurrence='1'*32))
        for field, value in [('actor', 'cli'), ('grants', ['inference']), ('confirmed', True),
                             ('credits', True), ('effects', [])]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                session.call('save', {'graph': dict(nested, **{field: value})})
        self.assertFalse(list(session.studio.runs.glob('*.json')))
        self.assertFalse(list(session.studio.library.glob('*.json')))
        self.model.assert_not_called()

    def test_mcp_cannot_continue_existing_paid_run(self):
        session = self.session('mcp')
        engine = session.studio.engine
        key = engine.create(self.mixed, {'note': 'Snow'}, ['inference', 'usageCredits'])
        paused = engine.action(key, 'pause')
        with patch.object(session.studio, 'request') as request:
            for command in ('step', 'continue', 'resume', 'retry'):
                with self.subTest(command=command), self.assertRaises(ValueError):
                    session.call('action', dict(id=key, command=command, expected=paused['events'][-1]['seq']))
            request.assert_not_called()
        self.assertEqual(paused, engine.peek(key))

    def test_ticket_does_not_authorize_credit_use(self):
        for actor in ('mcp', 'cli'):
            with self.subTest(actor=actor):
                session = self.session(actor)
                data = dict(graph=self.local, mode='codex', intent='Change the title')
                session.studio.provider_info = Mock(return_value=dict(configured=True, credits=True))
                view = session.call('build-preview', data)
                with self.assertRaises(ValueError):
                    session.call('build', dict(data, ticket=view['ticket'], material=view['material'],
                                               confirmed=True))
                self.model.assert_not_called()

    def test_ask_flags_bind_credit_permission_outside_json(self):
        source = examples.cycle('Demo', [examples.node('text', 'Text', 'input', 0)], [])
        payload = json.dumps(dict(graph=source, intent='Rename the graph'))
        reply = dict(graph=graph.encode(dict(source, name='Changed')).decode(),
                     summary='Renamed', question='')
        policy = dict(credits=True, configured=True)
        for flags, expected in (([], 1), (['--allow-credits'], 0)):
            with self.subTest(flags=flags), patch('sys.stdin', io.StringIO(payload)), \
                    patch('sys.stdout', io.StringIO()), patch.object(app.Studio, 'provider_info', return_value=policy), \
                    patch.object(app.codex_adapter, 'status', return_value=dict(available=True, creditsAllowed=True)), \
                    patch.object(app.Studio, 'infer', return_value=(reply, dict(simulated=True))) as infer:
                code = cli.main(['--home', str(self.home), 'ask', '--send-codex', *flags])
                self.assertEqual(code, expected)
                self.assertEqual(infer.call_count, int(expected == 0))

    def test_credit_confirmation_is_bound_to_exact_request(self):
        session = self.session('cli')
        session.studio.provider_info = Mock(return_value=dict(configured=True, credits=True))
        data = dict(graph=self.local, mode='codex', intent='Rename')
        view = session.call('build-preview', data)
        request = dict(data, ticket=view['ticket'], material=view['material'], confirmed=True)
        with patch.object(session.studio, 'request') as dispatch, patch.object(bridge, '_confirm') as confirm:
            with self.assertRaises(ValueError):
                session.call('build', dict(request, ask_credits=True))
            dispatch.assert_not_called()
            confirm.assert_not_called()
            session.call('build', request)
            confirm.assert_called_once_with('build with credit use allowed', request)
            dispatch.assert_called_once_with('build', request)

    def test_stale_checkpoint_never_reaches_dispatch(self):
        for actor in ('cli', 'mcp'):
            session = self.session(actor)
            engine = session.studio.engine
            key = engine.create(self.review, {'ready': True}, [])
            before = engine.action(key, 'pause')
            with patch.object(session.studio, 'request') as request:
                for command in ('resume', 'step', 'continue'):
                    with self.subTest(actor=actor, command=command), self.assertRaisesRegex(ValueError, 'changed'):
                        session.call('action', dict(id=key, command=command, expected=1))
                request.assert_not_called()
            self.assertEqual(engine.peek(key), before)

    def test_operator_can_bind_report_to_version_from_read(self):
        session = self.session('cli')
        engine = session.studio.engine
        source = examples.cycle('Proof', [
            examples.node('text', 'Text', 'input', 0),
            examples.node('draft', 'Draft', 'agent', 1, out='object', prompt='Title', fields=['title']),
            examples.node('audit', 'Check', 'review', 2, out='object', target='draft', criteria=['Clear']),
        ], [('text', 'draft'), ('draft', 'audit')])
        key = engine.create(source, {'text': 'Notes'}, ['inference'])
        engine.advance(key, step=True)
        engine.action(key, 'resume')
        with patch.object(engine, 'invoke', return_value=(dict(title='Notes'), dict(simulated=True))):
            engine.advance(key, step=True)
        version = session.call('read', dict(id=key))['states']['draft']['version']
        data = dict(id=key, version=version, node='audit', text='Verified.')
        with patch.object(bridge, '_confirm') as confirm:
            with self.assertRaises(ValueError):
                session.call('report', dict(data, version=1))
            confirm.assert_not_called()
            session.call('report', data)
            confirm.assert_called_once_with('report', data)
        self.assertEqual(engine.peek(key)['states']['audit']['report']['version'], version)

    def test_noninteractive_retry_cannot_accept_duplicate_cost(self):
        session = self.session('cli')
        engine = session.studio.engine
        key = engine.create(self.mixed, {'note': 'Snow'}, ['inference', 'usageCredits'])
        with patch.object(engine, 'invoke', side_effect=SystemExit('interrupted')):
            with self.assertRaises(SystemExit):
                engine.advance(key)
        held = engine.read(key)
        self.assertEqual(held['status'], 'uncertain')
        token = held['states']['classify']['token']
        with patch.object(session.studio, 'schedule') as schedule:
            with self.assertRaises(ValueError):
                session.call('action', dict(id=key, command='retry', node='classify',
                                            token=token, note='Accept duplicate cost'))
            schedule.assert_not_called()
        self.assertEqual(held, engine.peek(key))
        self.model.assert_not_called()


if __name__ == '__main__':
    unittest.main()
