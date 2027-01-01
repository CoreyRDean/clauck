"""Preserve a checked unknown decision without clearing the shared hold.

The host owns selection, account checks, local confirmation and guard locking.
Only a fully settled v2 marker plus its exact private evidence can be read back.
"""
import hashlib
import os
import re
import stat

import decision_contract
import graph
import recovery_evidence
import retention
import trial_state as guard


_RECORD = 'guarded-turn.unknown.json'
_LIMIT = 8192
_HASHES = {'selectionHash', 'snapshotHash', 'markerHash', 'savedRevision', 'reviewHash',
           'intentDigest', 'runHeadHash', 'markerHeadHash', 'choiceHash'}
_NUMBERS = {'version', 'issuedAt', 'expiresAt', 'comparedAt', 'savedAtNs'}
_FIXED = dict(intent=recovery_evidence.INTENT, disposition='unknown', legacyBinding='unbound',
              legacyExplanation=decision_contract.LEGACY_EXPLANATION)


def _envelope(prior, decision):
    """Reconstruct the unique settled v1 representation without accepting raw extra fields."""
    require = guard._require
    require(type(decision) is dict and decision.keys() == _HASHES | _NUMBERS | _FIXED.keys()
            | {'confirmedLocally'} and decision['confirmedLocally'] is True)
    require(all(type(decision[k]) is int for k in _NUMBERS) and decision['version'] == 1
            and 0 < decision['savedAtNs'] <= 2**63 - 1
            and decision['savedAtNs'] < prior['at'] * 10**9
            and 0 <= decision['issuedAt'] <= decision['comparedAt'] < decision['expiresAt']
            <= decision['issuedAt'] + recovery_evidence.MAX_AGE)
    require(all(type(decision[k]) is str and re.fullmatch('[a-f0-9]{64}', decision[k]) for k in _HASHES)
            and all(decision[k] == v for k, v in _FIXED.items()))
    require(decision['markerHash'] == graph.digest(prior)
            and decision['intentDigest'] == graph.digest(['unknown-decision-v1', decision['reviewHash'],
                decision['savedRevision'], decision['legacyExplanation']]))
    # The retention head is binding + current digest + SHA256 of both.
    data = bytes.fromhex(guard.BINDING + decision['markerHash'])
    head = data + hashlib.sha256(data).digest()
    require(hashlib.sha256(head).hexdigest() == decision['markerHeadHash'])
    return dict(version=1, originalMarkerHex=graph.encode(prior).hex(),
                originalHeadHex=head.hex(), decision=decision)


def _read():
    path = guard.STORE / _RECORD
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        info = os.fstat(stream.fileno())
        guard._require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                       and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600
                       and info.st_size <= _LIMIT)
        raw = stream.read(_LIMIT + 1)
        guard._require(len(raw) == info.st_size and os.path.samestat(info, path.lstat()))
        return raw


def _append(raw):
    path = guard.STORE / _RECORD
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags, 0o600), 'wb') as stream:
        guard._require(stream.write(raw) == len(raw))
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(guard.STORE, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    guard._require(_read() == raw)


def check_held(marker):
    """Caller holds the guard lock. Return only the decision, never the archived bytes."""
    with guard._storage():
        settled = guard._settled_marker(guard.STORE / 'guarded-turn.lock')
        guard._require(settled['version'] == 2 and graph.encode(marker) == graph.encode(settled))
        prior = dict(version=1, id=settled['id'], at=settled['at'], status='pending')
        raw = _read()
        row = graph.loads(raw)
        expected = _envelope(prior, row['decision'])
        guard._require(raw == graph.encode(expected) and graph.digest(expected) == settled['decisionDigest'])
        return row['decision']


def write_held(pending, decision):
    """Caller holds inspect_locked(exclusive=True). Return the verified held marker."""
    with guard._storage():
        lock = guard.STORE / 'guarded-turn.lock'
        prior = guard._settled_marker(lock)
        guard._require(not guard.separated() and prior['version'] == 1 and prior['status'] == 'pending'
                       and graph.encode(prior) == graph.encode(pending)
                       and not os.path.lexists(guard.STORE / _RECORD))
        row = _envelope(prior, decision)
        guard._require(retention._read(lock.with_suffix('.head')).hex() == row['originalHeadHex'])
        raw = graph.encode(row)
        guard._require(len(raw) <= _LIMIT)
        held = dict(prior, version=2, status='quarantined_unknown',
                    sourceDigest=graph.digest(prior), decisionDigest=graph.digest(row))

        def save():
            # A partial evidence append must already be covered by an unsettled head.
            _append(raw)
            retention.atomic(lock.with_suffix('.json'), graph.encode(held))

        retention.commit(lock, guard.BINDING, graph.digest(held), save)
        guard._require(graph.encode(check_held(held)) == graph.encode(decision))
        return held
