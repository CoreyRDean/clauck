"""Explicit, fresh manual work after a terminal unknown. No new provider.

The old shared guard remains pending, even for older versions. Each send still
uses the normal Codex adapter, its account probes and the user-wide lock. Only
a fresh foreground grant bound to the reviewed decision can use the new ledger.
"""
from contextlib import contextmanager
import os
import re
import secrets

import codex_adapter as codex
import engine
import foreground_store as store
import graph
import one_use
import provider_review
import trial_state as guard
import unknown_actions
import unknown_snapshot


def _identity(salt, account):
    return graph.digest(['foreground-account-v1', salt, account])


class _ZeroOnly(codex.GuardedTrial):
    workspace = True
    zero_only = True

    def __init__(self, reserve, salt, binding=None):
        self._initialize(reserve)
        self.salt, self.binding = salt, binding

    def bind(self, limits):
        account = limits.get('accountId')
        credits = limits['rateLimits']['credits']
        amount = credits.get('balance')
        codex._require(type(account) is str and account.strip(), 'account')
        codex._require(not self.stopped, 'trial_stopped')
        codex._require(credits.get('hasCredits') is False and credits.get('unlimited') is False
                       and type(amount) is str and re.fullmatch(r'0(?:\.0+)?', amount), 'credit_risk')
        current = _identity(self.salt, account)
        if self.binding is None:
            self.binding = current
        codex._require(self.binding == current, 'account')
        self.balance = amount
        return amount


def inspect_account(studio, key, session, *, reference=None):
    """Only account/read and rate limits. Never reuse the old combined fingerprint."""
    with unknown_actions._checked(studio, key) as (run, marker, ref):
        graph.require(studio.foreground and studio.home == guard.STORE and not guard.separated() and marker['version'] == 1,
                      'Open this unresolved run in the original Studio workspace.')
        unknown_actions._content(run, marker, ref, session)
    if reference:
        guard._require(store._hex(reference['salt']) and store._hex(reference['binding']))
    candidate = (_ZeroOnly(studio.invoke.reserve, reference['salt'], reference['binding'])
                 if reference else _ZeroOnly(studio.invoke.reserve, secrets.token_hex(32)))
    server = provider_review._read_account(candidate)
    codex._require(candidate.binding and server.attempted is False and
                   type(server.used) is int and 0 <= server.used < 100, 'allowance')
    session['account'] = dict(salt=candidate.salt, binding=candidate.binding, used=server.used)
    return dict(used=server.used, reserve=studio.invoke.reserve, zero=True)


def record(studio, key, session, *, approval, manual):
    """Called only by an owner action after the exact records and account were reviewed."""
    graph.require(studio.foreground and type(manual) is bool and type(approval) is str and approval == approval_hash(session, manual)
                  and key == session['key'], 'Review this decision and the current account again.')
    account = session.pop('account')
    fresh = _ZeroOnly(studio.invoke.reserve, account['salt'], account['binding'])
    provider_review._read_account(fresh)
    with studio.mutex:
        graph.require(not studio.active and not studio.builds and not studio.stopping, 'Finish active work first.')
        with unknown_actions._checked(studio, key, write=True) as (run, marker, ref):
            graph.require(marker['version'] == 1 and not guard.separated(), 'Already reviewed.')
            decision = unknown_actions._content(run, marker, ref, session)
            token = store.create(studio, run, marker, dict(decision, confirmedLocally=True),
                                 account['salt'], account['binding'], manual)
            studio.previews.clear()
            studio.review_comparison = studio.unknown_review = None
            return token


def approval_hash(session, manual):
    return graph.digest(['permanently-unknown-v1', session['key'], session['reference'], session['challenge'],
                         session['account'], 'no-replay', 'original-hold-retained', 'auto-reload-off',
                         'zero-credits', 'no-schedules', one_use._GRAPH, one_use._REQUEST, manual])


def _grant_file(key):
    guard._require(store._hex(key, 32))
    return store.folder() / ('run-' + key + '.json')


def _grant(studio, key, seal, run):
    guard._require(key == run['id'] and key not in (seal['selection'], store.test_id(seal))
                   and 'inference' in run['grants'] and 'usageCredits' not in run['grants'])
    return dict(version=1, authorization=store._binding(seal), occurrence=key,
                request=engine._binding(run), created=graph.digest(run['events'][0]))


def _permitted(studio, key, seal, state, run=None, *, idle=False):
    if run is None and 'interruption' not in state:
        run = studio.engine.peek(key)
    if run is None:
        grant = store._read(_grant_file(key))
        guard._require(grant['authorization'] == store._binding(seal) and grant['occurrence'] == key)
        with unknown_snapshot.checked(studio.engine, key, granted=True) as (current, _):
            return _permitted(studio, key, seal, state, current, idle=idle)
    if 'interruption' in state or any(e.get('status') == 'uncertain' and e['event'] in ('error','interrupted')
                                      for e in run['events']):
        import interrupted_manual
        if not interrupted_manual.safe_run(studio, run, idle=idle):
            return False
    return store._read(_grant_file(key)) == _grant(studio, key, seal, run)


def grant_new(studio, key, token):
    """Only for a just-created, unstarted UI occurrence. Duplicates never get a grant."""
    with guard.inspect_locked(exclusive=True) as marker, store.checked(studio, marker) as (seal, state):
        guard._require(state['phase'] == 'enabled' and store.authorization(seal, state) == token)
        with unknown_snapshot.checked(studio.engine, key) as (run, _):
            import evidence_requests
            guard._require(run['status'] == 'ready'
                           and len(run['events']) == 1 + len(evidence_requests.launch_requests(run)))
            store.append(_grant_file(key), _grant(studio, key, seal, run))


def view(studio, *, key=None, run=None):
    """Local inspection only. Never admit old work by absence of a record."""
    if not guard.separated() or studio.home != guard.STORE:
        return None
    try:
        # A display already has the run snapshot. Never hold the local
        # display mutex across _permitted's blocking fallback to engine.peek.
        brief = key is None or run is not None
        with guard.inspect_locked(display=brief) as marker, store.checked(studio, marker) as (seal, state):
            phase = state['phase']
            test = store.test_id(seal)
            if phase == 'test-ready' and os.path.lexists(studio.engine._path(test)):
                phase = 'incomplete'
            if key and (phase != 'enabled' or not _permitted(studio, key, seal, state, run, idle=True)):
                return None
            return dict(phase=phase, decision=store.authorization(seal, state), manual=seal['policy']['manual'],
                        test=test, original=seal['selection'])
    except (OSError, ValueError, KeyError, TypeError, guard.StateError, codex.AdapterError):
        return dict(phase='unavailable')


def token(studio, key=None, run=None):
    if not studio.foreground:
        return None
    item = view(studio, key=key, run=run)
    return item['decision'] if item and item['phase'] == 'enabled' else None


def available(studio, key, run):
    """Allow a clean snapshot to seed a new run without issuing a continuation token."""
    if run['status'] != 'completed':
        return bool(token(studio, key, run))
    if not studio.foreground or studio.home != guard.STORE or not guard.separated():
        return False
    import interrupted_manual
    try:
        with guard.inspect_locked(display=True) as marker, store.checked(studio, marker) as (seal, state):
            if (state['phase'] != 'enabled' or key in studio.errors
                    or store._read(_grant_file(key)) != _grant(studio, key, seal, run)):
                return False
            with unknown_snapshot.checked(studio.engine, key, granted=True) as (saved, _):
                return saved == run and interrupted_manual.safe_run(studio, saved, idle=True, copy_only=True)
    except (OSError, ValueError, KeyError, TypeError, guard.StateError, codex.AdapterError):
        return False


class Foreground(_ZeroOnly):
    """One process and one explicit operation. Routes cannot be selected by graph data."""
    def __init__(self, studio, authorization, purpose, key=None):
        super().__init__(studio.invoke.reserve, None)
        self.studio, self.authorization = studio, authorization
        self.purpose, self.key = purpose, key

    @contextmanager
    def admit(self, journal, prompt, schema, reader):
        studio, purpose = self.studio, self.purpose
        marker = journal.pending()
        with store.checked(studio, marker) as (seal, state):
            codex._require(studio.foreground and store.authorization(seal, state) == self.authorization and studio.invoke.credits is False
                           and self.reserve == studio.invoke.reserve, 'prior_attempt')
            self.salt, self.binding = seal['policy']['salt'], seal['policy']['account']
            if purpose == 'test':
                codex._require(state['phase'] == 'test-ready' and self.key == store.test_id(seal)
                               and reader is None and graph.digest([prompt, schema]) == one_use._REQUEST,
                               'prior_attempt')
            else:
                codex._require(studio.foreground and state['phase'] == 'enabled'
                               and seal['policy']['manual'] is True, 'prior_attempt')
                if purpose == 'run':
                    replacement = getattr(self, 'replacement', None)
                    if replacement is not None:
                        import call_retry
                        codex._require(prompt is not None and self.key == replacement['view']['run']
                                       and call_retry.admit(studio, seal, state, replacement), 'prior_attempt')
                    else:
                        codex._require(prompt is not None and _permitted(studio, self.key, seal, state), 'prior_attempt')
                else:
                    codex._require(reader is None and self.key is None and (
                        (purpose == 'check' and prompt is None and schema is None)
                        or (purpose == 'builder' and prompt is not None)), 'prior_attempt')
            yield store.Receipt(studio, marker, seal, state)


def test_once(studio, authorization):
    """A new fixed workflow, never a replay. No general-purpose live test endpoint."""
    guard._require(studio.foreground)
    with guard.inspect_locked() as marker, store.checked(studio, marker) as (seal, state):
        guard._require(authorization == store._binding(seal) and state['phase'] == 'test-ready')
        key = store.test_id(seal)
        policy = seal['policy']
        initial = _ZeroOnly(studio.invoke.reserve, policy['salt'], policy['account'])
    provider_review._read_account(initial)
    fixed = one_use.plan()
    definition = one_use._definition()
    graph.require(graph.digest(definition) == one_use._GRAPH, 'The fixed example changed.')
    route = Foreground(studio, authorization, 'test', key)
    runtime = engine.Engine(studio.runs, route)
    actual, created = runtime.create_once(definition, {'note': fixed['input']}, ['inference'], key,
                                          call_limit=1)
    graph.require(actual == key and created, 'This test already has a record. Do not resend it.')
    result = runtime.advance(key, expected=1)
    if result['status'] != 'completed':
        return dict(phase='incomplete', test=key, error=result['states']['draft'].get('error', 'unconfirmed'))
    with guard.inspect_locked(exclusive=True) as marker:
        phase = store.complete(studio, marker, authorization)
    return dict(phase=phase, test=key, output=result['states']['draft']['output'])


def runtime(studio, key, authorization):
    route = Foreground(studio, authorization, 'run', key)
    # The engine already holds the new run lock in model_ready. The occurrence
    # grant is rechecked outside that lock immediately before every send.
    return engine.Engine(studio.runs, route, authorize=studio.authorize_run,
                         reader_factory=studio.open_references,
                         model_ready=lambda: token(studio) == authorization)
