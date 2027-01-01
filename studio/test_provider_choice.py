"""Provider selection is local to a workspace, outside graph data and proposals."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import codex_adapter as adapter
import provider
import trial_state


class Choice(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / 'workspace'
        location = patch.object(trial_state, 'STORE', Path(self.temp.name) / 'ledger')
        location.start()
        self.addCleanup(location.stop)
        self.file = self.folder / provider.FILENAME
        self.host = self.open()
        self.identity = 'personal-account-under-test'
        self.amount = '83242.4825'
        self.calls = []
        probe = patch.object(adapter, '_run', self.run_probe)
        probe.start()
        self.addCleanup(probe.stop)

    def open(self):
        host = app.Studio(self.folder)
        self.addCleanup(host.stop)
        return host

    def run_probe(self, *, personal_trial):
        self.calls.append('preflight')
        personal_trial.bind(dict(accountId=self.identity,rateLimits=dict(
            credits=dict(hasCredits=True, balance=self.amount))))
        return dict(available=True)

    def choose(self, host):
        return host.request('select-provider', dict(choice='codex',revision=None,reserve=0,credits=False))

    def test_remember_without_sending_and_forget(self):
        self.assertFalse(self.host.bootstrap()['provider']['configured'])
        self.assertFalse(self.file.exists())
        result = self.choose(self.host)
        self.assertEqual(self.calls, ['preflight'])
        self.assertTrue(result['remembered'])
        self.assertEqual(result['reserve'], 0)
        self.assertIs(result['credits'], False)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        for text in (self.file.read_text(),json.dumps(result),json.dumps(self.host.bootstrap())):
            for value in (self.identity,self.amount):
                self.assertNotIn(value,text)
        new = self.open()
        self.assertTrue(new.bootstrap()['provider']['remembered'])
        self.assertEqual(self.calls,['preflight'])
        self.assertTrue(new.request('status',{})['available'])
        self.host.request('select-provider',dict(choice='forget', revision=result['revision']))
        self.assertFalse(self.file.exists())
        self.assertEqual(new.request('status',{})['reason'],'provider_changed')
        self.assertFalse(self.open().bootstrap()['provider']['remembered'])

    def test_drift_does_not_rebind_across_restart(self):
        self.choose(self.host)
        before = self.file.read_bytes()
        self.amount = '1.13'
        self.assertEqual(self.open().request('status',{})['reason'],'balance_changed')
        self.amount = '83242.4825'
        self.identity = 'different'
        self.assertEqual(self.open().request('status',{})['reason'],'balance_changed')
        self.assertEqual(before,self.file.read_bytes())

    def test_reject_invalid_choice_extra_keys_and_concurrent_work(self):
        for request in ({},{'choice':True},{'choice':'personal-codex-45','balance':False}):
            with self.assertRaises(ValueError):
                self.host.request('select-provider',request)
        self.host.builds = 1
        with self.assertRaises(ValueError):
            self.choose(self.host)
        self.host.builds = 0
        self.assertFalse(self.file.exists())
        self.assertFalse(self.calls)

    def test_save_settings_restarts_without_implicitly_expanding_permission(self):
        from examples import library
        host = self.host
        first = self.choose(host)
        source = host.engine.create(library()[2], {'note':'A field note'}, ['inference'])
        original = self.file.read_bytes()
        for reserve, credit in [(True,False),(-1,False),(100,False),(0,1),(0,'no'),(2,True)]:
            with self.assertRaises(ValueError):
                host.request('select-provider', dict(choice='codex', revision=first['revision'],
                                                     reserve=reserve, credits=credit))
            self.assertEqual(original,self.file.read_bytes())
        data = dict(choice='codex', revision=first['revision'],reserve=7,credits=False)
        settings = host.request('select-provider', data)
        self.assertEqual(self.open().provider_info()['reserve'],7)
        with self.assertRaises(ValueError):
            host.request('select-provider',dict(data,credits=True,reserve=0))
        current = host.request('select-provider',dict(data,revision=settings['revision'],credits=True,reserve=0))
        self.assertTrue(current['credits'] and self.open().provider_info()['credits'])
        self.assertEqual(self.calls,['preflight']*3)
        with self.assertRaisesRegex(ValueError,'permissions'):
            host.request('start',dict(graph=library()[2],inputs=dict(note='A field note'),grants=['inference']))
        result = host.engine.advance(source)
        self.assertEqual(result['status'],'failed')
        self.assertIn('included_only', [s.get('error') for s in result['states'].values()])
        self.assertEqual(self.calls,['preflight']*3)
        self.amount='0.125'
        self.assertTrue(self.open().request('status',{})['available'])
        self.identity='changed'
        self.assertFalse(self.open().request('status',{})['available'])

    def test_credit_provenance_requires_a_matching_durable_grant(self):
        import engine, graph, packet
        from examples import cycle, node
        source = cycle('Note', [node('note','Note','input',0),
                                node('tag','Suggest','agent',1,out='object',prompt='Label',fields=['word'])],
                       [('note','tag')])
        def dispatch(prompt,schema,cancel):
            result = {'word':'Summer'}
            return result, dict(adapter='codex',auth='chatgpt',outcome='completed',structured=True,tools=False,
                                ephemeral=True,includedCheck=False,creditsAllowed=True,outputDigest=graph.digest(result),
                                callDigest='a'*64)
        service = engine.Engine(self.folder/'sandbox',dispatch)
        restricted = service.create(source,dict(note='July'),['inference'])
        held = service.advance(restricted)
        self.assertEqual(held['status'],'uncertain')
        with self.assertRaises(ValueError):
            service.create_once(source,dict(note='July'),['inference','usageCredits'],restricted)
        def included(*a,**kw):
            result, meta = dispatch(*a,**kw)
            return result, dict(meta, creditsAllowed=False,includedCheck=True)
        service.invoke = included
        service.action(restricted,'retry','tag',held['states']['tag']['token'],'Checked first attempt')
        finished = service.advance(restricted)
        self.assertEqual(finished['status'], 'completed')
        with self.assertRaisesRegex(ValueError,'Unapproved credit use'):
            packet.evidence(finished)
        service.invoke = dispatch
        key = service.create(source,dict(note='July'),['inference','usageCredits'],call_limit=1)
        run = service.advance(key)
        self.assertEqual(run['status'],'completed')
        packet.evidence(run)
        receipt = next(e for e in run['events'] if e['event']=='inference')['provenance']
        receipt['includedCheck']=True
        with self.assertRaisesRegex(ValueError,'Incomplete Codex'):
            packet.evidence(run)
        receipt['includedCheck']=False
        run['grants'].remove('usageCredits')
        with self.assertRaises(ValueError):
            packet.evidence(run)

    def test_legacy_selection_stays_private_and_can_be_edited(self):
        import graph
        salt = 'b'*64
        legacy = dict(version=1, reserve=45, salt=salt,
                      binding=provider.binding(salt,self.identity,self.amount))
        self.file.write_bytes(graph.encode(legacy))
        self.file.chmod(0o600)
        host = self.open()
        info = host.provider_info()
        self.assertEqual(info['reserve'],45)
        self.assertFalse(info['credits'])
        self.assertTrue(host.request('status',{})['available'])
        self.assertEqual(self.file.read_bytes(),graph.encode(legacy))
        result = host.request('select-provider',dict(choice='codex',revision=info['revision'],
                                                     reserve=0,credits=False))
        self.assertEqual(result['reserve'],0)
        self.assertEqual(provider.read(self.folder)['version'],2)
        self.assertFalse(self.open().provider_info()['credits'])

    def test_bad_file_never_activates_or_sends(self):
        self.file.symlink_to(self.folder/'elsewhere')
        host = self.open()
        self.assertEqual(host.provider_info()['reason'],'preference_unavailable')
        with self.assertRaisesRegex(adapter.AdapterError,'preference_unavailable'):
            host.infer('demo',{})
        self.assertFalse(self.calls)

    def test_busy_before_admission_preserves_session_and_old_choice(self):
        self.choose(self.host)
        before = self.file.read_bytes()
        with patch.object(adapter,'_run',side_effect=adapter.AdapterError('busy')):
            self.assertEqual(self.host.request('status',{})['reason'],'busy')
        self.assertTrue(self.host.request('status',{})['available'])
        self.assertEqual(before,self.file.read_bytes())

    def test_unsettled_turn_is_never_acknowledged_by_selection(self):
        with trial_state.locked() as ledger:
            ledger.begin()
            pending = ledger.pending()
        with self.assertRaisesRegex(adapter.AdapterError, 'prior_attempt'):
            self.choose(self.host)
        self.assertFalse(self.file.exists())
        with trial_state.locked() as ledger:
            self.assertEqual(pending,ledger.pending())
