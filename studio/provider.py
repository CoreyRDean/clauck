"""An explicit local provider selection. No model calls, login changes or billing controls."""
import os
from pathlib import Path
import re
import secrets
import stat

import codex_adapter as codex
import graph
import retention
import trial_state

FILENAME = 'codex-choice.json'
RESERVE_FILE = 'codex-reserve.json'


def valid(reserve, credits):
    return (type(reserve) is int and 0 <= reserve <= 99 and type(credits) is bool and
            (not credits or reserve == 0))


def _private(path):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
            info = os.fstat(stream.fileno())
            graph.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
                          and not info.st_mode & 0o077, 'provider')
            raw = stream.read(1025)
        return raw
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise codex.AdapterError('preference_unavailable') from None


def read(folder):
    raw = _private(Path(folder) / FILENAME)
    if raw is None:
        return None
    try:
        value = graph.loads(raw)
        graph.require(type(value) is dict and type(value['version']) is int, 'provider')
        legacy = value['version'] == 1
        graph.shape(value, 'version salt binding reserve' + ('' if legacy else ' credits'), 'Provider choice')
        graph.require(raw == graph.encode(value) and value['version'] in (1, 2)
                      and valid(value['reserve'], value.get('credits', False))
                      and (not legacy or value['reserve'] == 45)
                      and all(type(value[k]) is str and re.fullmatch('[0-9a-f]{64}', value[k])
                              for k in ('binding', 'salt')), 'provider')
        return value
    except (OSError, TypeError, KeyError, ValueError, RecursionError):
        raise codex.AdapterError('preference_unavailable') from None


def _preference(folder, choice):
    """Only the matching, included-only account binding can use this preference."""
    if not choice or choice.get('credits'):
        return None
    raw = _private(Path(folder) / RESERVE_FILE)
    if raw is None:
        return None
    try:
        item = graph.loads(raw)
        graph.shape(item, 'version base revision reserve', 'Reserve preference')
        graph.require(raw == graph.encode(item) and type(item['version']) is int and item['version'] == 1
                      and valid(item['reserve'], False)
                      and all(type(item[k]) is str and re.fullmatch('[0-9a-f]{64}', item[k])
                              for k in ('base', 'revision')), 'provider')
        # A subsequent normal setup generates a new salt. It never inherits this choice.
        return item if item['base'] == graph.digest(choice) else None
    except (TypeError, KeyError, ValueError, RecursionError):
        raise codex.AdapterError('preference_unavailable') from None


def binding(salt, identity, balance):
    return graph.digest(['personal-codex-1', salt, identity, balance, 45])


def fingerprint(choice, account, amount):
    if choice['version'] == 1:
        return binding(choice['salt'], account, amount)
    return graph.digest(['codex-2', choice['salt'], account, choice['reserve'], choice['credits'],
                         None if choice['credits'] else amount])


class Selected(codex.GuardedTrial):
    """The operator selects the policy. Graphs have no write path to this record."""
    workspace = True

    def __init__(self, folder, choice):
        self.folder, self.choice = Path(folder), choice
        self.credits = choice.get('credits', False) if choice else False
        self.preference = _preference(folder, choice)
        self._initialize((self.preference or choice or {}).get('reserve', 0))
        codex._require(valid(self.reserve, self.credits), 'preference_unavailable')

    @property
    def revision(self):
        return graph.digest([self.choice, self.preference] if self.preference else self.choice)

    def require_current(self):
        codex._require(self.choice == read(self.folder) and
                       self.preference == _preference(self.folder, self.choice), 'provider_changed')

    def save_reserve(self, reserve):
        """The caller holds the receipt lock. Never replace the account binding or reset the session."""
        graph.require(self.choice and not self.credits and valid(reserve, False),
                      'Choose a whole reserve from 0 to 99 for included usage.')
        self.require_current()
        item = dict(version=1, base=graph.digest(self.choice), revision=secrets.token_hex(32), reserve=reserve)
        try:
            retention.atomic(self.folder / RESERVE_FILE, graph.encode(item))
            codex._require(self.choice == read(self.folder) and item == _preference(self.folder, self.choice),
                           'provider_changed')
        except OSError:
            raise codex.AdapterError('preference_unavailable') from None
        self.preference = item
        self._reserve = reserve

    def bind(self, limits):
        account = limits.get('accountId')
        amount = limits['rateLimits']['credits'].get('balance')
        codex._require(type(account) is str and account.strip(), 'account')
        codex._require(amount is None or type(amount) is str, 'credit_risk')
        codex._require(not self.stopped, 'trial_stopped')
        self.require_current()
        if self.choice is not None:
            codex._require(fingerprint(self.choice, account, amount) == self.choice['binding'],
                           'balance_changed')
        if self.account is None:
            self.account, self.balance = account, amount
        codex._require(account == self.account, 'account')
        codex._require(self.credits or amount == self.balance, 'balance_changed')
        self.balance = amount
        return amount


def remember(folder, *, reserve=0, credits=False, previous=None, revision=None):
    """Only a foreground provider selection can change a workspace policy."""
    graph.require(valid(reserve, credits), 'Choose a whole reserve from 0 to 99 or allow usage credits.')
    route = Selected(folder, previous)
    if revision is not None:
        codex._require(route.revision == revision, 'provider_changed')
    route.configuring = True
    status = route.status()
    if not status['available']:
        raise codex.AdapterError(status['reason'])
    codex._require(bool(route.account), 'account')
    record = dict(version=2, salt=secrets.token_hex(32), reserve=reserve, credits=credits)
    record['binding'] = fingerprint(record, route.account, route.balance)
    try:
        with trial_state.locked() as journal:
            journal.require_clear()
            route.require_current()
            retention.atomic(Path(folder)/FILENAME, graph.encode(record))
            codex._require(read(folder) == record, 'preference_unavailable')
    except trial_state.StateError as exc:
        raise codex.AdapterError(str(exc)) from None
    return Selected(folder, record)


def forget(folder, choice, revision=None):
    try:
        with trial_state.locked() as journal:
            journal.require_clear()
            codex._require(choice is not None and choice == read(folder), 'provider_changed')
            if revision is not None:
                codex._require(Selected(folder, choice).revision == revision, 'provider_changed')
            (Path(folder)/FILENAME).unlink()
    except trial_state.StateError as exc:
        raise codex.AdapterError(str(exc)) from None
