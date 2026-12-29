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


def read(folder):
    path = Path(folder) / FILENAME
    if not os.path.lexists(path):
        return None
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
            info = os.fstat(stream.fileno())
            graph.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
                          and not info.st_mode & 0o077, 'provider')
            raw = stream.read(1025)
        value = graph.loads(raw)
        graph.shape(value, 'version salt binding reserve', 'Provider choice')
        graph.require(raw == graph.encode(value) and type(value['version']) is int and value['version'] == 1
                      and type(value['reserve']) is int and value['reserve'] == 45
                      and all(type(value[k]) is str and re.fullmatch('[0-9a-f]{64}', value[k])
                              for k in ('binding', 'salt')), 'provider')
        return value
    except (OSError, TypeError, KeyError, ValueError, RecursionError):
        raise codex.AdapterError('preference_unavailable') from None


def binding(salt, identity, balance):
    return graph.digest(['personal-codex-1', salt, identity, balance, 45])


class Selected(codex.GuardedTrial):
    """Keep a private change detector. Never persist account or balance values."""
    def __init__(self, folder, choice):
        super().__init__(reserve=45)
        self.folder, self.choice = Path(folder), choice

    def bind(self, limits):
        account = limits.get('accountId')
        credits = limits['rateLimits']['credits']
        amount = credits.get('balance')
        codex._require(type(account) is str and account.strip(), 'account')
        codex._require(amount is None or type(amount) is str, 'credit_risk')
        codex._require(not self.stopped, 'trial_stopped')
        if self.choice is not None:
            codex._require(self.choice == read(self.folder), 'provider_changed')
            codex._require(binding(self.choice['salt'], account, amount) == self.choice['binding'],
                           'balance_changed')
        if self.account is None:
            self.account, self.balance = account, amount
        codex._require(account == self.account and amount == self.balance, 'balance_changed')
        # With no spendable credits keep the ordinary, stricter checks on *both*
        # limit snapshots. A positive credit flag requires the weekly Pro policy.
        if credits.get('hasCredits') is True:
            codex._require(type(amount) is str, 'credit_risk')
            return amount
        return None


def remember(folder):
    """Called only on an explicit choice. Bind once after a prompt-free account check."""
    previous = read(folder)
    route = Selected(folder, previous)
    status = route.status()
    if not status['available']:
        raise codex.AdapterError(status['reason'])
    if previous is not None:
        return route
    salt = secrets.token_hex(32)
    record = dict(version=1, salt=salt, reserve=45, binding=binding(salt, route.account, route.balance))
    try:
        with trial_state.locked() as journal:
            journal.require_clear()
            codex._require(read(folder) is None, 'provider_changed')
            retention.atomic(Path(folder)/FILENAME, graph.encode(record))
            codex._require(read(folder) == record, 'preference_unavailable')
    except trial_state.StateError as exc:
        raise codex.AdapterError(str(exc)) from None
    route.choice = record
    return route


def forget(folder, choice):
    try:
        with trial_state.locked() as journal:
            journal.require_clear()
            codex._require(choice is not None and choice == read(folder), 'provider_changed')
            (Path(folder)/FILENAME).unlink()
    except trial_state.StateError as exc:
        raise codex.AdapterError(str(exc)) from None
