"""Run the real reserve action on a private synthetic choice and pending journal."""
from contextlib import ExitStack
import os
from pathlib import Path
from unittest.mock import patch


def fixture(app, home, refused, deny):
    import codex_adapter as codex
    import provider
    import provider_review
    import trial_state

    if home.resolve() != Path(os.environ['HOME']).resolve():
        raise ValueError('Use the isolated WebKit home')
    folder, store = home / 'studio', home / 'reserve-journal'
    folder.mkdir(mode=0o700)
    store.mkdir(mode=0o700)
    choice = dict(version=1, salt='a' * 64, binding=provider.binding('a' * 64, 'local-test', '8.00'), reserve=45)
    choice_path = folder / provider.FILENAME
    raw = app.graph.encode(choice)
    with open(choice_path, 'xb', opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        stream.write(raw)
    stack = ExitStack()

    class ReserveFixture(app.Studio):
        def request(self, op, data, **kwargs):
            if op in ('updates', 'inbox', 'draft-list', 'draft-load'):
                return super().request(op, data, **kwargs)
            valid_read = op == 'provider-hold' and data == {} and calls in (
                [], ['provider-hold', 'provider-reserve'],
                ['provider-hold', 'provider-reserve', 'provider-hold'])
            valid_save = (op == 'provider-reserve' and calls == ['provider-hold']
                          and type(data) is dict and set(data) == {'ticket', 'reserve', 'revision'}
                          and data['revision'] == self.provider_info()['revision']
                          and type(data['reserve']) is int and data['reserve'] == 0
                          and data['ticket'] == tickets[0])
            if not (valid_read or valid_save):
                refused.append(op)
                raise ValueError('Unexpected operation during the reserve check')
            result = super().request(op, data, **kwargs)
            if valid_read:
                if (result.get('status') != 'pending' or result.get('at') != pending['at']
                        or result.get('canSetReserve') is not True or result.get('canCompare') is not True):
                    raise ValueError('Expected the same pending turn with a local reserve control')
                tickets.append(result['ticket'])
            elif result.get('reserve') != 0 or result.get('credits') is not False:
                raise ValueError('Expected a zero reserve with credits disabled')
            calls.append(op)
            return result

        def verify_reserve(self, result):
            if calls != ['provider-hold', 'provider-reserve', 'provider-hold', 'provider-hold']:
                raise ValueError('Expected one save and two reopens after the initial hold read')
            if result != dict(before=45, after=0, pendingAt=pending['at']):
                raise ValueError('Unexpected control values or hold time')
            if len(tickets) != 3 or tickets[1] != tickets[2]:
                raise ValueError('Dismissing Settings changed the hold ticket')
            if tickets[0] == tickets[1]:
                raise ValueError('The old review ticket survived a preference change')
            if choice_path.read_bytes() != raw:
                raise ValueError('The saved binding changed')
            route = provider.Selected(folder, provider.read(folder))
            if route.reserve != 0 or route.credits or self.provider_info()['revision'] != route.revision:
                raise ValueError('Reopened reserve differs from the active preference')
            with trial_state.locked() as journal:
                if journal.pending() != pending:
                    raise ValueError('The original pending turn changed')

        def stop(self):
            try:
                super().stop()
            finally:
                stack.close()

    calls, tickets = [], []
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
        with trial_state.locked() as journal:
            journal.begin()
            pending = journal.pending()
        prior = pending['at'] - 120
        os.utime(choice_path, (prior, prior))
        return ReserveFixture(folder)
    except BaseException:
        stack.close()
        raise
