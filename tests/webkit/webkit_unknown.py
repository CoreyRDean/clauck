"""Decline, review again and confirm one synthetic hold. Rehearse offline once."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
from unittest.mock import patch

import webkit_hold_review


def fixture(app, home, refused, deny):
    import codex_adapter as codex
    import provider
    import provider_review
    import trial_state

    if any(home.resolve() != Path(os.environ[k]).resolve() for k in ('HOME', 'TMPDIR', 'CFFIXED_USER_HOME')):
        raise ValueError('Use the isolated WebKit root')
    folder, store = home / 'studio', home / 'synthetic-guard'
    folder.mkdir(mode=0o700)
    store.mkdir(mode=0o700)
    stack = ExitStack()
    calls, prompts, previews, outputs = [], [], [], []
    expected = ['unknown-preview'] + ['unknown-preview', 'unknown-record'] * 2 + ['unknown-rehearse']

    def snapshot(root):
        return {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}

    def confirm(summary):
        if (summary != dict(base, markerHash=app.graph.digest(pending), snapshotHash=checksum)
                or snapshot(store) != prior or len(calls) != 1 + 2 * (len(prompts) + 1)):
            refused.append('unexpected native confirmation')
            return False
        prompts.append(summary)
        return len(prompts) == 2

    class UnknownFixture(app.Studio):
        def request(self, op, data, **kwargs):
            if op in ('updates', 'inbox', 'draft-list', 'draft-load', 'validate'):
                return super().request(op, data, **kwargs)
            if op == 'read' and data == dict(id=key, display=True) and kwargs.get('local_log'):
                return super().request(op, data, **kwargs)
            if (not kwargs.get('local_log') or expected[len(calls):len(calls)+1] != [op]
                    or any(data.get(k) != v for k, v in base.items())):
                refused.append(op)
                raise ValueError('Unexpected operation in the permanent hold fixture')
            calls.append(op)
            if op == 'unknown-preview' and snapshot(store) != prior:
                raise ValueError('Declining changed the guard')
            view = super().request(op, data, **kwargs)
            if op == 'unknown-preview':
                previews.append(view['ticket'])
            if op == 'unknown-record' and len(prompts) == 2:
                plan = view['plan']
                if plan['liveAvailable'] is not False or plan['attemptLimit'] != 1:
                    raise ValueError('Live action enabled')
                outputs.append(plan['expected'])
            if op == 'unknown-rehearse':
                if (view['mode'] != 'offline' or view['attempts'] != 1 or view['providerCalls'] != 0
                        or outputs != [view['output']]):
                    raise ValueError('Unexpected rehearsal result')
            return view

        def verify_unknown(self, result):
            if (calls != expected or len(prompts) != 2 or len(set(previews)) != 3
                    or len(outputs) != 1 or self.active or snapshot(self.runs) != original
                    or any((folder / k).read_bytes() != v for k, v in choices.items())):
                raise ValueError('Expected two independent reviews and no changes to run or provider choice')
            output = outputs[0]
            shown = result['output']
            if result['id'] != key or (shown if isinstance(output, str) else json.loads(shown)) != output:
                raise ValueError('Displayed result differs from the offline example')
            archive = app.graph.loads((store / 'guarded-turn.unknown.json').read_bytes())
            held = trial_state.inspect_pending()
            if (held != dict(pending, version=2, status='quarantined_unknown',
                             sourceDigest=app.graph.digest(pending), decisionDigest=app.graph.digest(archive))
                    or archive['originalHeadHex'] != prior['guarded-turn.head'].hex()
                    or archive['originalMarkerHex'] != prior['guarded-turn.json'].hex()
                    or archive['decision']['snapshotHash'] != checksum
                    or archive['decision']['legacyBinding'] != 'unbound'
                    or archive['decision']['confirmedLocally'] is not True):
                raise ValueError('Original evidence or permanent hold missing')

        def stop(self):
            try:
                super().stop()
            finally:
                stack.close()

    try:
        stack.enter_context(patch.object(trial_state, 'STORE', store))
        for owner, names in [(codex, ('_process', '_run', '_probe', 'invoke', '_invoke', 'status')),
                             (codex._Server, ('start', 'invoke')),
                             (codex.GuardedTrial, ('status', '__call__', 'bind')),
                             (provider.Selected, ('bind',)),
                             (provider_review, ('_read_account', '_compare', '_verify')),
                             (provider, ('remember', 'forget'))]:
            for name in names:
                stack.enter_context(patch.object(owner, name, deny))
        # A v1 binding always stores 45. The matching sidecar sets the effective reserve.
        choice = dict(version=1, salt='a'*64, binding=provider.binding('a'*64, 'local-test', '8.00'), reserve=45)
        with open(folder / provider.FILENAME, 'xb', opener=lambda n, f: os.open(n, f, 0o600)) as stream:
            stream.write(app.graph.encode(choice))
        with trial_state.locked() as journal:
            provider.Selected(folder, choice).save_reserve(0)
            journal.begin()
            pending = journal.pending()
        choices = snapshot(folder)
        for name in choices:
            os.utime(folder / name, (pending['at'] - 120,) * 2)
        prior = snapshot(store)
        key, seq = webkit_hold_review.seed(app, folder / 'runs')
        original = snapshot(folder / 'runs')
        run = app.graph.loads(original[key + '.json'])
        checksum = run['checksum']
        base = dict(id=key, seq=seq, digest=run['digest'])
        studio = UnknownFixture(folder)
        studio.inspect_clients = lambda: (dict(complete=True, apps=3, workers=3, schedulers=1)
                                         if len(calls) == 1 else
                                         dict(complete=True, apps=0, workers=0, schedulers=0))
        studio.confirm_unknown = confirm
        if not isinstance(studio.invoke, provider.Selected) or studio.invoke.reserve or studio.invoke.credits:
            raise ValueError('Expected saved personal choice with 0% reserve and credits off')
        return studio
    except BaseException:
        stack.close()
        raise
