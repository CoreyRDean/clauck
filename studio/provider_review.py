"""Read-only comparison, future reserve and verified review are separate actions."""
import subprocess
import time

import codex_adapter as codex
import graph
import provider
import trial_state


def _view(studio, pending):
    route = studio.invoke
    if pending:
        revision = studio.provider_info()['revision']
        ticket = graph.digest([studio.review_nonce, pending, revision])
        item = dict(status='pending', at=pending['at'], ticket=ticket, reason='prior_attempt')
        if pending.get('version') == 2 or trial_state.separated():
            return dict(item, retiredUnknown=True, canCompare=False,
                        canAcknowledge=False, canSetReserve=False)
        if isinstance(route, provider.Selected) and route.choice:
            # A dated local reference can support a comparison. A v1 marker
            # cannot by itself identify the workspace, actor, charge or result.
            try:
                route.require_current()
                saved = (route.folder / provider.FILENAME).lstat().st_mtime_ns
                current = True
                prior = 0 < saved < pending['at'] * 10**9
            except (OSError, codex.AdapterError):
                current = prior = False
            item.update(canAcknowledge=prior, canCompare=prior and not route.credits,
                        canSetReserve=current and not route.credits, revision=revision)
            if item['canCompare']:
                item.update(savedAt=saved // 10**9,
                            ticket=graph.digest([ticket, saved]))
        elif not (isinstance(route, codex.GuardedTrial) and route.account and type(route.balance) is str):
            item.update(canAcknowledge=False)
        return item
    if isinstance(route, codex.GuardedTrial) and route.stopped:
        return dict(status='stopped', reason=route.reason or 'trial_stopped')
    return dict(status='clear')


def status(studio):
    if studio.invoke is not codex.invoke and not isinstance(studio.invoke, codex.GuardedTrial):
        return dict(status='clear')
    try:
        return _view(studio, trial_state.inspect_pending())
    except trial_state.StateError as exc:
        return dict(status='unavailable', reason=str(exc))


def reason(studio):
    item = status(studio)
    if item['status'] == 'stopped':
        return 'trial_stopped'
    return item.get('reason', '')


class _AccountOnly(codex._Server):
    """Fail closed even if a later protocol change adds another request."""
    def send(self, message):
        method = message.get('method')
        codex._require(method in ('initialize', 'initialized', 'account/read', 'account/rateLimits/read')
                       and (method != 'account/read' or message.get('params') == {'refreshToken': False})
                       and (method != 'account/rateLimits/read' or message.get('params') == {}), 'protocol')
        super().send(message)

    def invoke(self, *args, **kwargs):
        raise codex.AdapterError('protocol')


def _read_account(fresh):
    server = _AccountOnly(time.monotonic() + codex._PROBE_TIMEOUT, None)
    server.personal_trial = fresh
    try:
        with codex._process() as (proc, folder):
            server.start(proc, folder, account_only=True)
    except codex.AdapterError:
        raise
    except (OSError, TypeError, KeyError, AttributeError, ValueError, subprocess.SubprocessError):
        raise codex.AdapterError('unavailable') from None
    return server


def _verify(route):
    if isinstance(route, provider.Selected):
        codex._require(route.choice is not None, 'provider_changed')
        route.require_current()
        fresh = provider.Selected(route.folder, route.choice)
    else:
        # A session-only route has no saved fingerprint to compare after a restart.
        codex._require(type(route.account) is str and route.account.strip()
                       and type(route.balance) is str, 'account')
        fresh = codex.GuardedTrial(reserve=route.reserve)
    fresh.account, fresh.balance = route.account, route.balance
    _read_account(fresh)
    return fresh


def _current(studio, pending, data):
    item = _view(studio, pending)
    graph.require(item['status'] == 'pending' and item['ticket'] == data['ticket'],
                  'The previous turn or the settings changed. Reopen Settings.')
    return item


def _compare(studio, data):
    """Do not take the writing ledger lock, rebind a session or confirm a turn."""
    item = _current(studio, trial_state.inspect_pending(), data)
    graph.require(item.get('canCompare'), 'There is no earlier included-use reference to compare.')
    route = studio.invoke
    fresh = provider.Selected(route.folder, route.choice)
    result = dict(status='compared', savedAt=item['savedAt'], reserve=fresh.reserve)
    try:
        server = _read_account(fresh)
        codex._require(fresh.account is not None, 'account')
        result.update(reason='ok', match=True)
        if type(server.used) is int and 0 <= server.used <= 100:
            result['usedPercent'] = server.used
    except codex.AdapterError as exc:
        code = exc.code if exc.code in ('account', 'balance_changed', 'allowance', 'reserve',
                                        'stale', 'provider_changed', 'credit_risk') else 'unavailable'
        # bind() checks the saved fingerprint before setting account. A pass
        # here is not a statement about earlier calls or historical charges.
        match = (False if code == 'balance_changed' else
                 True if fresh.account is not None and code in ('reserve', 'allowance') else None)
        result.update(reason=code, match=match)
    _current(studio, trial_state.inspect_pending(), data)
    result['checkedAt'] = int(time.time())
    if result['reason'] == 'ok' and result['checkedAt'] >= item['at']:
        studio.review_comparison = (item['ticket'], time.monotonic() + 300)
    return result


def _reserve(studio, data):
    with trial_state.inspect_locked(exclusive=True) as pending:
        item = _current(studio, pending, data)
        graph.require(item.get('revision') == data['revision'], 'The reserve changed. Reopen Settings.')
        graph.require(item.get('canSetReserve'), 'This account has no saved included-use setting.')
        with studio.mutex:
            studio.invoke.save_reserve(data['reserve'])
            studio.previews.clear()
            return studio.provider_info()


def request(studio, op, data):
    if op == 'provider-hold':
        graph.shape(data, '', 'Check previous turn')
        return status(studio)
    keys = {'provider-reserve': 'ticket reserve revision', 'provider-compare': 'ticket',
            'provider-ack': 'ticket confirmed'}
    graph.require(op in keys, 'Choose a review action.')
    graph.shape(data, keys[op], 'Previous turn')
    graph.require(type(data['ticket']) is str and
                  (op != 'provider-ack' or data['confirmed'] is True),
                  'Check the previous turn and account usage first.')
    with studio.mutex:
        graph.require(not studio.selecting and not studio.builds and not studio.active and not studio.stopping
                      and isinstance(studio.invoke, codex.GuardedTrial), 'Finish active work before review.')
        studio.selecting = True
        comparison = getattr(studio, 'review_comparison', None)
        studio.review_comparison = None
    try:
        if op == 'provider-reserve':
            return _reserve(studio, data)
        if op == 'provider-compare':
            return _compare(studio, data)
        with trial_state.locked() as journal:
            pending = journal.pending()
            item = _current(studio, pending, data)
            codex._require(item.get('canAcknowledge', True), 'account')
            if item.get('canCompare'):
                graph.require(comparison and comparison[0] == item['ticket']
                              and time.monotonic() < comparison[1],
                              'Compare the account again before recording a verified result.')
            fresh = _verify(studio.invoke)
            _current(studio, pending, data)
            journal.acknowledge(pending)
        with studio.mutex:
            studio.invoke = fresh
            studio.previews.clear()
            return dict(status='clear')
    except trial_state.StateError as exc:
        raise codex.AdapterError(str(exc)) from None
    finally:
        with studio.mutex:
            studio.selecting = False
