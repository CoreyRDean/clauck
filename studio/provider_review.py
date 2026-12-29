"""Inspect a pending turn and acknowledge its exact receipt from Studio.

An acknowledgment is separate from a retry, a graph grant, or provider setup.
The account and spending policy remain pinned throughout.
"""
import os
import subprocess
import time

import codex_adapter as codex
import graph
import provider
import trial_state


def _view(studio, pending):
    route = studio.invoke
    if pending:
        ticket = graph.digest([studio.review_nonce, pending, studio.provider_info()['revision']])
        return dict(status='pending', at=pending['at'], ticket=ticket, reason='prior_attempt')
    if isinstance(route, codex.GuardedTrial) and route.stopped:
        return dict(status='stopped', reason=route.reason or 'trial_stopped')
    return dict(status='clear')


def status(studio):
    if not isinstance(studio.invoke, codex.GuardedTrial):
        return dict(status='clear')
    for suffix in ('lock', 'head', 'json'):
        try:
            os.lstat(trial_state.STORE / ('guarded-turn.' + suffix))
        except FileNotFoundError:
            continue
        except OSError:
            return dict(status='unavailable', reason='trial_storage')
        break
    else:
        return _view(studio, None)
    try:
        with trial_state.locked() as journal:
            return _view(studio, journal.pending())
    except trial_state.StateError as exc:
        return dict(status='unavailable', reason=str(exc))


def reason(studio):
    item = status(studio)
    if item['status'] == 'stopped':
        return 'trial_stopped'
    return item.get('reason', '')


def _verify(route):
    """One read-only account comparison. Never submit a model turn."""
    if isinstance(route, provider.Selected):
        codex._require(route.choice is not None, 'provider_changed')
        fresh = provider.Selected(route.folder, route.choice)
    else:
        # A session-only route has no saved fingerprint to compare after a restart.
        codex._require(type(route.account) is str and route.account.strip()
                       and type(route.balance) is str, 'account')
        fresh = codex.GuardedTrial(reserve=route.reserve)
    fresh.account, fresh.balance = route.account, route.balance
    server = codex._Server(time.monotonic() + codex._PROBE_TIMEOUT, None)
    server.personal_trial = fresh
    try:
        with codex._process() as (proc, folder):
            server.start(proc, folder, account_only=True)
    except codex.AdapterError:
        raise
    except (OSError, TypeError, KeyError, AttributeError, ValueError, subprocess.SubprocessError):
        raise codex.AdapterError('unavailable') from None
    return fresh


def request(studio, op, data):
    if op == 'provider-hold':
        graph.shape(data, '', 'Check previous turn')
        return status(studio)
    graph.shape(data, 'ticket confirmed', 'Acknowledge previous turn')
    graph.require(op == 'provider-ack' and data['confirmed'] is True and
                  type(data['ticket']) is str, 'Check the previous turn and account usage first.')
    with studio.mutex:
        graph.require(not studio.selecting and not studio.builds and not studio.active and not studio.stopping
                      and isinstance(studio.invoke, codex.GuardedTrial), 'Finish active work before review.')
        studio.selecting = True
    try:
        with trial_state.locked() as journal:
            pending = journal.pending()
            item = _view(studio, pending)
            graph.require(item['status'] == 'pending' and item['ticket'] == data['ticket'],
                          'The previous turn changed. Review it again.')
            fresh = _verify(studio.invoke)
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
