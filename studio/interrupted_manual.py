"""A local decision about one interrupted manual attempt. Never contact a provider."""
import fcntl
import hashlib
import os
import secrets
import stat
import time

import codex_adapter
import engine
import foreground_store as store
import graph
import quiescence
import recovery_evidence
import retention
import trial_state as guard

OPS = {'manual-preview', 'manual-record'}
_ACK = 'clientsClosed outcomeUnknown noReplay futureOnly zeroCredits'
_BUSY = 'Finish other work and close other Clauck clients before reviewing the interruption.'
_STALE = 'Review the current interruption again. No request was sent.'
_UNAVAILABLE = 'Studio cannot verify the saved decision. Check the manual access records before continuing.'


def _history(run):
    if not any(e.get('status') == 'uncertain' and e['event'] in ('error','interrupted') for e in run['events']):
        return True
    import call_retry
    return call_retry.history(run)


def safe_run(studio, run, *, idle, copy_only=False):
    """A prior manual grant still needs a fresh action on an unambiguous run."""
    if (run.get('needsBaseline') or run.get('needsRecovery') or engine.replay_locks(run)
            or any(s['status'] == 'uncertain' for s in run['states'].values())
            or not _history(run)):
        return False
    if not idle:
        return run['status'] == 'running'  # The new worker owns the occurrence.
    if copy_only:
        if run['status'] != 'completed' or any(s['status'] not in engine.DONE for s in run['states'].values()):
            return False
    elif run['status'] in engine.FINAL:
        return False
    if (run['id'] in studio.active or run['status'] in ('running', 'uncertain')
            or any(s['status'] == 'running' for s in run['states'].values())):
        return False
    path = studio.engine._path(run['id']).with_suffix('.worker')
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return True
    try:
        info = os.fstat(fd)
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and guard._private(info)
                and os.path.samestat(info, path.lstat()))
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


def _head(seal, before):
    binding = bytes.fromhex(store._binding(seal) + graph.digest(before))
    return binding + hashlib.sha256(binding).digest()


def _reference(seal, before):
    return graph.digest(['interrupted-manual-v1', _head(seal, before).hex()])


def _decision(seal, before, issued, recorded, ticket_hash):
    return dict(version=1, before=before, originalHeadHex=_head(seal, before).hex(),
                reference=_reference(seal, before), issuedAt=issued, recordedAt=recorded,
                ticketHash=ticket_hash, outcome='unknown', usage='unknown',
                **{name: True for name in _ACK.split()})


def _path(digest):
    guard._require(store._hex(digest))
    return store.folder() / ('manual-' + digest + '.json')


def verify(seal, current):
    """Recheck every retained interruption. Extra evidence can indicate a rollback."""
    base = store.folder()
    with os.scandir(base) as entries:
        files = {e.name for e in entries if e.name.startswith('manual-')}
    while 'interruption' in current:
        digest = current['interruption']
        path = _path(digest)
        guard._require(path.name in files)
        files.remove(path.name)
        row = store._read(path)
        prior = row['before']
        issued, at = row['issuedAt'], row['recordedAt']
        guard._require(type(prior) is dict and set(prior) in (
            {'phase', 'attempts', 'proof'}, {'phase', 'attempts', 'proof', 'interruption'}))
        guard._require(current['phase'] in ('enabled', 'sending') and prior['phase'] == 'sending'
                       and prior['proof'] == current['proof'] and type(prior['attempts']) is int
                       and 2 <= prior['attempts'] <= current['attempts'] - (current['phase'] == 'sending')
                       and type(issued) is int and type(at) is int and 0 < issued <= at < issued + recovery_evidence.MAX_AGE
                       and store._hex(row['ticketHash']) and graph.digest(row) == digest
                       and graph.encode(row) == graph.encode(_decision(seal, prior, issued, at, row['ticketHash'])))
        current = prior
    guard._require(not files)


def _commit(seal, before, review):
    lock = store.folder() / 'state.lock'
    guard._require(retention._read(lock.with_suffix('.head')) == _head(seal, before))
    row = _decision(seal, before, review['issued'], int(time.time()), graph.digest(review['ticket']))
    digest = graph.digest(row)
    after = dict(before, phase='enabled', interruption=digest)
    binding = store._binding(seal)

    def save():
        # An incomplete append or replacement leaves an unsettled head. Never repair it on read.
        expected = (bytes.fromhex(graph.digest(before)), bytes.fromhex(graph.digest(after)))
        guard._require(retention._head(lock, binding) == expected)
        store.append(_path(digest), row)
        guard._require(store._read(_path(digest)) == row)
        verify(seal, after)
        retention.atomic(lock.with_suffix('.json'), graph.encode(after))
        guard._require(store._read(lock.with_suffix('.json')) == after)

    retention.commit(lock, binding, graph.digest(after), save)
    guard._require(store._current(seal) == after)


def _idle(studio):
    graph.require(studio.foreground is True and studio.home == guard.STORE and not studio.active
                  and not studio.builds and not studio.stopping, _BUSY)


def _checked(studio, review=None):
    with guard.inspect_locked(exclusive=review is not None) as marker, store.checked(studio, marker) as (seal, state):
        graph.require(state['phase'] == 'sending' and seal['policy']['manual'] is True, _STALE)
        reference = _reference(seal, state)
        if review is not None:
            now = int(time.time())
            graph.require(reference == review['reference'] and review['issued'] <= now < review['expiresAt']
                          and time.monotonic() < review['deadline'], _STALE)
            with guard._storage():
                _commit(seal, state, review)
        return dict(attempts=state['attempts'], reference=reference)


def _clients(studio):
    result = studio.inspect_clients() if callable(studio.inspect_clients) else None
    if (type(result) is not dict or result.keys() != quiescence.unavailable().keys()
            or type(result['complete']) is not bool
            or any(type(result[k]) is not int or result[k] < 0 for k in ('apps', 'workers', 'schedulers'))):
        return quiescence.unavailable()
    return result


def _act(studio, op, data):
    previous, studio.manual_review = getattr(studio, 'manual_review', None), None
    if op == 'manual-preview':
        current = _checked(studio)
        clients = _clients(studio)
        issued = int(time.time())
        ticket, age = secrets.token_hex(32), recovery_evidence.MAX_AGE
        allowed = quiescence.clear(clients)
        studio.manual_review = dict(**current, ticket=ticket, issued=issued, expiresAt=issued + age,
                                    deadline=time.monotonic() + age, eligible=allowed)
        return dict(**current, phase='sending', ticket=ticket, expiresAt=issued + age,
                    clients=clients, canConfirm=allowed)
    graph.require(previous and previous['eligible'] and data['ticket'] == previous['ticket']
                  and all(data[k] is True for k in _ACK.split()), _STALE)
    summary = _checked(studio)
    graph.require(summary['reference'] == previous['reference']
                  and time.monotonic() < previous['deadline'], _STALE)
    graph.require(quiescence.clear(_clients(studio)), _BUSY)
    confirm = getattr(studio, 'confirm_manual', None)
    graph.require(callable(confirm) and confirm(dict(summary)) is True,
                  'The local decision was not confirmed. The request stays on hold.')
    graph.require(quiescence.clear(_clients(studio)), _BUSY)
    graph.require(studio.mutex.acquire(blocking=False), _BUSY)
    try:
        _idle(studio)
        _checked(studio, previous)
        studio.previews.clear()
        studio.review_comparison = studio.unknown_review = None
    finally:
        studio.mutex.release()
    return dict(**summary, phase='enabled', outcome='unknown', usage='unknown')


def request(studio, op, data):
    """Called only by the authenticated installed window. Keep prompts outside file locks."""
    graph.require(op in OPS, _STALE)
    graph.shape(data, '' if op == 'manual-preview' else 'ticket ' + _ACK, 'Manual request review')
    graph.require(studio.mutex.acquire(blocking=False), _BUSY)
    try:
        _idle(studio)
        graph.require(not studio.selecting, _BUSY)
        studio.selecting = True
    finally:
        studio.mutex.release()
    try:
        return _act(studio, op, data)
    except (guard.StateError, codex_adapter.AdapterError, OSError, KeyError, TypeError, RecursionError):
        raise ValueError(_UNAVAILABLE) from None
    finally:
        with studio.mutex:
            studio.selecting = False
