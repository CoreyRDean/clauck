"""Synthetic API checkpoints. Never open a socket or select a provider."""
from copy import deepcopy
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import app
import audit
import bridge
import builder
import dynamic_cycle
import engine
import examples
import graph
import inspection
import packet
import portable
import rehearsal
import schedules


def flow(mock=False, **options):
    config = dict(method='GET', url='https://catalog.example.test/items/{item}', headers={},
                  body='', auth='', fields={'itemId': dict(path='/id', type='text')},
                  timeout=30, maxBytes=1048576, mock=mock,
                  sample=dict(status=200, body=dict(id='M-42')))
    config.update(options)
    return examples.cycle('Request', [
        examples.node('seed', 'Input', 'input', 0),
        examples.node('fetch', 'API call', 'api', 1, out='object', **config),
        examples.node('pick', 'Read field', 'script', 2, op='field', arg='itemId')
    ], [('seed','fetch','item'), ('fetch','pick')])


class Consent(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.studio = app.Studio(self.home, self.fail)
        self.addCleanup(self.studio.stop)
        self.service = self.studio.engine
        self.inputs = dict(seed='blue')
        self.sent = []
        self.response = (200, b'{"id":"L-23","other":"not-selected"}')
        for target in ('socket.getaddrinfo', 'socket.socket'):
            guard = patch(target, side_effect=AssertionError('No network'))
            guard.start()
            self.addCleanup(guard.stop)

    def transport(self, request, raw, cancelled):
        self.assertFalse(cancelled())
        self.sent.append((deepcopy(request), raw))
        return self.response

    def window(self, op, **data):
        return self.studio.request(op, data, local_log=True)

    def read(self):
        self.studio.wait_for_work()
        return self.service.peek(self.rid, activity=True)

    def start(self, source):
        self.rid = self.window('start', graph=source, grants=[], inputs=self.inputs)['id']
        return self.read()

    def preview(self, key='fetch'):
        run = self.read()
        return self.window('api-preview', id=self.rid, node=key, expected=len(run['events']),
                           token=run['states'][key]['token'])

    @staticmethod
    def consent(preview):
        return dict({k:preview[k] for k in ('id','node','token','ticket','expected','material')},
                    confirmed=True)

    def execute(self, preview, **options):
        import api_call
        invoke = api_call.invoke
        with patch.object(api_call, 'invoke', side_effect=lambda *a, **kw: invoke(
                *a, transport=self.transport, **kw)):
            self.window('api-run', **self.consent(preview), **options)
            return self.read()

    def verify(self, run):
        self.assertEqual(run['status'], 'completed', self.studio.errors)
        audit.trace(run, engine._Plan.for_run(run))
        raw = packet.evidence(run)
        self.assertEqual(packet.verify(raw, packet.sha(raw))['journal.json'], graph.encode(run))

    def test_graph_shape_and_field(self):
        g = flow()
        self.assertEqual(inspection.summary(g)['apis'], ['fetch'])
        self.assertEqual(graph.effects(g), [])
        for changes in (dict(out='text'), dict(config=dict(g['nodes'][1]['config'], approved=True))):
            bad = deepcopy(g)
            bad['nodes'][1].update(changes)
            with self.assertRaises(ValueError):
                graph.validate(bad)
        for name in ('missing','status','ok'):
            bad = deepcopy(g)
            bad['nodes'][2]['config']['arg'] = name
            with self.assertRaises(ValueError):
                graph.validate(bad)
        args = dict(node=g['nodes'][1], ports={'item':'text'})
        self.assertEqual(self.window('api-config', **args), dict(ok=True))
        with self.assertRaises(ValueError):
            self.studio.request('api-config', args)
        with self.assertRaises(ValueError):
            self.window('start', graph=g, grants=[], inputs=self.inputs, secret='test-only', whenBusy='queue')
        with self.assertRaises(ValueError):
            self.window('api-config', node=dict(args['node'], label='password=test-only'), ports=args['ports'])

    def test_no_interim_status_in_evidence(self):
        import api_consent
        with self.assertRaises(ValueError):
            api_consent.verify(next(n for n in flow()['nodes'] if n['kind']=='api'), dict(status=101,ok=False))

    def test_mock_offline(self):
        g = flow(True, auth='bearer')
        run = self.start(g)
        self.verify(run)
        self.assertEqual(run['states']['pick']['output'], 'M-42')
        self.assertEqual(portable.run(g, self.inputs, ephemeral=True)[0], 0)
        report = rehearsal.preview(g, self.inputs)
        self.assertEqual(report['status'], 'simulated')
        self.assertIn('No request was sent', report['steps'][1]['reason'])
        self.assertFalse(self.sent)

    def test_live_once_and_tampered_receipts(self):
        g = flow(auth='bearer')
        run = self.start(g)
        self.assertEqual(run['status'], 'waiting')
        self.assertEqual(run['states']['fetch']['attempts'], 0)
        self.assertEqual(self.window('inbox')['items'][0]['mode'], 'api')
        p = self.preview()
        self.assertEqual(p['request']['url'], 'https://catalog.example.test/items/blue')
        self.assertEqual(p['versions'], {'item':run['states']['seed']['version']})
        self.assertEqual(self.service.advance(self.rid), run)
        for options in ({}, dict(secret='bad token')):
            with self.assertRaises(ValueError):
                self.execute(p, **options)
        secret = 'unit-test-only-fake-token'
        done = self.execute(p, secret=secret)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0][0]['headers']['Authorization'], 'Bearer '+secret)
        with patch('api_call.invoke', side_effect=AssertionError('No replay')):
            self.verify(done)
            self.assertEqual(done['states']['pick']['output'], 'L-23')
        for material in ('not-selected', secret, p['ticket']):
            self.assertNotIn(material, str(done))
        for path in self.home.rglob('*'):
            if path.is_file():
                self.assertNotIn(secret.encode(), path.read_bytes())
        with self.assertRaises(ValueError):
            self.execute(p, secret=secret)
        for event, field in [('waiting','candidate'),('started','approval'),('started','actor'),
                             ('started','expected'),('completed','apiResult')]:
            tampered = deepcopy(done)
            next(e for e in tampered['events'] if e['node']=='fetch' and e['event']==event)[field] = 'bad'
            with self.assertRaises(ValueError):
                packet.evidence(tampered)
        self.assertEqual(len(self.sent), 1)

    def test_offline_and_untrusted_paths(self):
        child = flow()
        g = examples.cycle('Nested', [examples.node('seed', 'Input', 'input', 0),
            examples.node('twice', 'Twice', 'repeat', 1, pin=graph.digest(child), limit=2)
        ], [('seed','twice')], [child])
        args = dict(graph=g, inputs=self.inputs, grants=[], occurrence='d'*32)
        self.assertEqual(rehearsal.preview(g, self.inputs)['status'], 'blocked')
        with self.assertRaisesRegex(ValueError, 'API'):
            portable.run(g, self.inputs)
        for actor in ('cli','mcp'):
            session = bridge.Session(self.home, actor=actor)
            self.addCleanup(session.close)
            with self.assertRaisesRegex(ValueError, 'API'):
                session.call('start', args)
            self.assertIsNone(session.studio)
        with self.assertRaisesRegex(ValueError, 'API'):
            schedules._configuration(dict(id='later', revision=1, rule={'type':'manual'},
                graph=g, inputs=self.inputs, step=False, grants=[], confirmed=True), 0)
        with self.assertRaisesRegex(ValueError, 'API'):
            dynamic_cycle._checked(g)
        with self.assertRaises(ValueError):
            self.studio.request('start', args)
        with self.assertRaises(ValueError):
            self.window('start', **dict(args, grants=['api']))
        initial = self.start(g)
        p = self.preview('twice:1/fetch')
        base = {k:p[k] for k in ('id','node','token','expected')}
        with self.assertRaises(ValueError):
            self.studio.request('api-preview', base)
        with self.assertRaises(ValueError):
            self.studio.request('api-run', self.consent(p))
        for command in ('approve','respond','retry','api-run'):
            with self.assertRaises(ValueError):
                self.window('action', command=command, **base)
        self.assertEqual(self.read(), initial)
        self.assertFalse(self.sent)
        self.assertEqual(self.execute(p)['status'], 'waiting')
        second = self.preview('twice:2/fetch')
        self.assertNotEqual(second['material'], p['material'])
        with self.assertRaises(ValueError):
            self.execute(p)
        self.verify(self.execute(second))
        self.assertEqual(len(self.sent), 2)

    def test_uncertain_response_requires_acknowledgment_and_fresh_preview(self):
        self.start(flow(method='POST', body='item', auth='bearer'))
        p = self.preview()
        self.assertEqual(p['request']['body'], 'blue')
        secret = 'unit-test-only-fake-token'
        self.response = (200, graph.encode({'id': secret}))
        run = self.execute(p, secret=secret)
        self.assertEqual(run['status'], 'uncertain')
        self.assertNotIn(secret, str(run))
        self.assertEqual(self.sent[0][1], b'"blue"')
        self.assertEqual(self.service.advance(self.rid), run)
        self.assertEqual(len(self.sent), 1)
        retry = dict(command='retry', id=self.rid, node='fetch', token=run['states']['fetch']['token'])
        with self.assertRaises(ValueError):
            self.window('action', **retry)
        self.window('action', note='Checked service history.', **retry)
        self.assertEqual(self.read()['status'], 'waiting')
        q = self.preview()
        self.assertEqual(q['attempt'], 2)
        self.assertNotEqual(q['material'], p['material'])
        with self.assertRaises(ValueError):
            self.execute(p, secret=secret)
        with self.assertRaises(ValueError):
            self.execute(q)
        self.assertEqual(len(self.sent), 1)
        self.response = (200, b'{"id":"ok"}')
        self.verify(self.execute(q, secret='different-fake-test-token'))
        self.assertEqual(len(self.sent), 2)

    def test_interrupted_claim_preserves_completed_work(self):
        g = flow()
        g['nodes'].append(examples.node('other', 'Upper', 'script', 1, 400, op='upper', arg=''))
        g['edges'].append(dict(g['edges'][0], to='other'))
        run = self.start(g)
        other = run['states']['other']
        self.assertEqual(other['output'], 'BLUE')
        p = self.preview()
        with patch('api_consent.send', side_effect=RuntimeError('simulated crash')):
            interrupted = self.execute(p)
        self.assertIn('needsRecovery', interrupted)
        self.service.recover(self.rid, interrupted['needsRecovery'])
        uncertain = self.read()
        self.assertEqual(uncertain['states']['fetch']['status'], 'uncertain')
        self.window('action', id=self.rid, command='retry', node='fetch',
                    token=uncertain['states']['fetch']['token'], note='Checked the prior request.')
        waiting = self.read()
        self.assertEqual(waiting['states']['other'], other)
        self.assertEqual(waiting['status'], 'waiting')
        self.assertEqual(len(self.sent), 0)
        done = self.execute(self.preview())
        self.verify(done)
        self.assertEqual(done['states']['other'], other)
        self.assertEqual(len(self.sent), 1)

    def test_wrong_tickets_expiry_stale_material_and_checkpoint_failure(self):
        run = self.start(flow())
        for changes in (dict(confirmed=1), dict(expected=0), dict(ticket='invented'),
                        dict(secret='unexpected'), dict(token='wrong'), dict(material='wrong')):
            with self.assertRaises(ValueError):
                self.window('api-run', **dict(self.consent(self.preview()), **changes))
        p = self.preview()
        with self.assertRaises(ValueError):
            self.window('program-run', **self.consent(p))
        with patch('script_consent.time.monotonic', return_value=float('inf')):
            with self.assertRaises(ValueError):
                self.execute(p)
        p = self.preview()
        with patch.object(engine, '_checkpoint', side_effect=OSError('full')):
            self.assertEqual(self.execute(p), run)
        self.assertFalse(self.sent)
        p = self.preview()
        with patch.object(self.studio.pool, 'submit') as submit:
            self.window('api-run', **self.consent(p))
        callback, *args = submit.call_args.args
        self.service.action(self.rid, 'pause')
        with patch('api_call.invoke', side_effect=AssertionError('No stale send')) as invoke:
            callback(*args, **submit.call_args.kwargs)
            invoke.assert_not_called()
        self.assertEqual(self.read()['states']['fetch']['attempts'], 0)

    def test_missing_required_wire_skips_live_and_mock(self):
        for mock in (False, True):
            task = flow(mock)
            nodes = task['nodes'] + [examples.node('flag', 'Choice', 'input', 0, 400, 'boolean')]
            g = examples.cycle('Conditional', nodes, [('seed','fetch','sequence'),
                ('flag','fetch','item','true'), ('fetch','pick')])
            self.inputs.update(flag=False)
            run = self.start(g)
            self.assertEqual(run['states']['fetch']['status'], 'skipped')
            self.verify(run)
        self.assertFalse(self.sent)

    def test_non_2xx_and_bad_expansion(self):
        g = flow()
        g['nodes'] = g['nodes'][:2]
        g['edges'] = g['edges'][:1]
        self.response = (404, b'{"reason":"not selected"}')
        self.start(g)
        done = self.execute(self.preview())
        self.assertEqual(done['states']['fetch']['output'], dict(status=404, ok=False))
        self.verify(done)
        self.inputs['seed'] = '..'
        run = self.start(g)
        self.assertEqual(run['status'], 'failed')
        self.assertTrue(run['states']['fetch']['inputIssue'])
        self.assertEqual(run['states']['fetch']['attempts'], 0)
        self.assertEqual(len(self.sent), 1)

    def test_builder_keeps_existing_api_settings_and_older_receipt_prompts(self):
        g = flow()
        prompt, retained, catalog, fixed = builder._preview_input(g, 'Update the API description')
        self.assertIn('catalog.example.test', prompt)
        self.assertIn('offline samples', prompt)
        self.assertNotIn('offline samples', builder._preview_input(g, 'Update the API description', attachments=9)[0])
        draft = graph.loads(graph.encode(g))
        draft['nodes'][1]['label'] = 'Find this item'
        reply = dict(graph=graph.encode(draft).decode(), summary='Renamed', question='')
        self.assertEqual(builder.proposal(g, reply, {}, {}, {})['graph'], draft)
        graph.validate(draft, proposal=True, api_base=g)
        draft['nodes'][1]['config']['url'] = 'https://another.example.test/{item}'
        reply['graph'] = graph.encode(draft).decode()
        with self.assertRaisesRegex(ValueError, 'API'):
            builder.proposal(g, reply, {}, {}, {})
        with self.assertRaisesRegex(ValueError, 'API'):
            graph.validate(draft, proposal=True, api_base=g)

    def test_builder_cannot_propose_live_requests(self):
        g = flow(True)
        reply = dict(graph=graph.encode(flow()).decode(), summary='Switch to a live request', question='')
        with self.assertRaisesRegex(ValueError, 'API'):
            builder.proposal(g, reply, {}, {}, {})
        reply.update(graph=graph.encode(g).decode())
        self.assertEqual(builder.proposal(g, reply, {}, {}, {})['graph'], g)

    def test_cancel_during_send_preserves_uncertainty_and_blocks_duplicates(self):
        import api_call
        self.start(flow())
        first, second = self.preview(), self.preview()
        entered, finish = threading.Event(), threading.Event()

        def slow(request, body, cancelled):
            entered.set()
            self.assertTrue(finish.wait(3))
            self.assertTrue(cancelled())
            return self.response

        invoke = api_call.invoke
        with patch.object(api_call, 'invoke', side_effect=lambda *a, **kw: invoke(
                *a, transport=slow, **kw)) as adapter:
            self.window('api-run', **self.consent(first))
            try:
                self.assertTrue(entered.wait(3))
                with self.assertRaises(ValueError):
                    self.window('api-run', **self.consent(second))
                self.window('action', id=self.rid, command='cancel')
            finally:
                finish.set()
            stopped = self.read()
            self.assertEqual(adapter.call_count, 1)
        self.assertEqual(stopped['status'], 'cancelled')
        self.assertEqual(stopped['states']['fetch']['status'], 'uncertain')
        self.assertNotIn('output', stopped['states']['fetch'])
        self.assertNotIn('token', stopped['states']['fetch'])
        self.assertIn('Check the service', stopped['states']['fetch']['error'])
        with self.assertRaises(ValueError):
            self.execute(second)

    def test_open_api_field_then_closed_schema(self):
        contract = dict(version=1, schema=dict(type='object', required=['rows'],
            properties=dict(rows=dict(type='array', items=dict(type='string'))), additionalProperties=False))
        g = flow(True)
        fetch, pick = g['nodes'][1:]
        fetch['config'].update(fields={'payload': dict(path='', type='object')},
                               sample=dict(status=200, body=dict(rows=['blue'])))
        pick.update(out='object', config=dict(op='field', arg='payload'))
        check = examples.node('check', 'Validate', 'check', 3, out='object', op='schema',
                              arg=graph.encode(contract).decode())
        g = examples.cycle('Open response', g['nodes'] + [check],
                           [('seed','fetch','item'), ('fetch','pick'), ('pick','check')])
        self.verify(self.start(g))
        fetch['config']['sample']['body']['rows'] = [12]
        self.assertEqual(self.start(g)['states']['check']['status'], 'failed')

    def test_zero_pass_package_and_downgraded_request(self):
        child = flow()
        g = examples.cycle('Zero', [examples.node('seed', 'Input', 'input', 0),
            examples.node('none', 'Zero', 'repeat', 1, pin=graph.digest(child), limit=0)
        ], [('seed','none')], [child])
        with self.assertRaisesRegex(ValueError, 'API'):
            dynamic_cycle._checked(g)
        with self.assertRaisesRegex(ValueError, 'API'):
            graph.validate(g, proposal=True)
        with self.assertRaisesRegex(ValueError, 'API'):
            portable.run(g, self.inputs)
        done = self.start(flow(True))
        self.verify(done)
        legacy = deepcopy(done)
        legacy['protocol'] = legacy['events'][0]['protocol'] = 2
        for verify in (engine._binding, packet.evidence):
            with self.assertRaisesRegex(ValueError, 'API'):
                verify(legacy)

    def test_ordinary_hold_does_not_approve_or_use_an_api(self):
        g = flow()
        g['nodes'].append(examples.node('other', 'Check', 'check', 1, 400, op='empty', arg=''))
        g['edges'].append(dict(g['edges'][0], to='other'))
        run = self.start(g)
        blocked = run['states']['other']
        self.assertEqual(blocked['status'], 'failed')
        self.assertEqual(run['states']['fetch']['status'], 'waiting')
        self.assertFalse(self.sent)
        updated = self.execute(self.preview())
        self.assertEqual(updated['states']['pick']['output'], 'L-23')
        self.assertEqual(updated['states']['other'], blocked)
        self.assertEqual(updated['status'], 'failed')
        self.assertEqual(len(self.sent), 1)
