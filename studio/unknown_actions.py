"""Local operator review. Recording an unknown result never opens a model route."""
from contextlib import contextmanager
import hashlib
import os
import secrets
import time

import codex_adapter
import decision_contract
import graph
import one_use
import provider
import quiescence
import recovery_evidence
import retention
import trial_state
import unknown_snapshot
import unknown_store


OPS = {'unknown-preview', 'unknown-record', 'unknown-rehearse', 'unknown-live'}
_STALE = 'This review changed or expired. Open the run and review the records again.'
_UNAVAILABLE = 'Keep the hold. Studio could not verify the saved run, hold and earlier account reference.'
_BUSY = 'Finish other work in this window before reviewing the hold.'
_RESERVED = 'The example was already reserved. It cannot run again.'
_LIMIT = recovery_evidence.MAX_AGE
_CLIENTS = 'No decision recorded. Check for other Clauck apps, workers and schedulers again.'


def _clients(studio):
    return studio.inspect_clients() if callable(studio.inspect_clients) else quiescence.unavailable()



def _require(ok, message=_STALE):
    graph.require(ok, message)


def _reference(studio, marker):
    route = studio.invoke
    _require(isinstance(route, provider.Selected) and route.choice and not route.credits
             and route.folder == studio.home and not studio.provider_error, _UNAVAILABLE)
    route.require_current()
    saved = (route.folder / provider.FILENAME).lstat().st_mtime_ns
    _require(0 < saved < marker['at'] * 10**9, _UNAVAILABLE)
    return dict(choiceHash=graph.digest(route.choice), savedAtNs=saved, savedRevision=route.revision)


def _original(marker):
    return dict(version=1, id=marker['id'], at=marker['at'], status='pending')


def retired(run, marker):
    """Only identify the explicitly selected run. An unbound marker alone never does."""
    if not marker or marker.get('version') != 2:
        return False
    try:
        with trial_state.inspect_locked() as current:
            row = unknown_store.check_held(current)
            return (marker == current and row['selectionHash'] == graph.digest(run['id'])
                    and row['snapshotHash'] == graph.digest(run))
    except (OSError, ValueError, trial_state.StateError):
        return False


@contextmanager
def _checked(studio, key, *, write=False):
    # The journal is locked first. Guard acquisition never waits. No user prompt
    # or network I/O is allowed under either lock.
    with unknown_snapshot.checked(studio.engine, key['id']) as (run, head):
        _require(run['digest'] == key['digest'] and len(run['events']) == key['seq'])
        with trial_state.inspect_locked(exclusive=write) as marker:
            _require(marker is not None, _UNAVAILABLE)
            prior = _original(marker)
            ref = _reference(studio, prior)
            ref.update(runHeadHash=head, markerHash=graph.digest(prior), snapshotHash=graph.digest(run))
            if marker['version'] == 2:
                decision = unknown_store.check_held(marker)
                _require(decision['selectionHash'] == graph.digest(run['id']) and
                         all(decision[k] == v for k, v in ref.items()), _UNAVAILABLE)
            else:
                _require(marker == prior and not os.path.lexists(trial_state.STORE / unknown_store._RECORD),
                         _UNAVAILABLE)
            listed = retention._read(trial_state.STORE / 'guarded-turn.head')
            ref.update(markerHeadHash=hashlib.sha256(listed).hexdigest())
            yield run, marker, ref


def _content(run, marker, ref, session):
    challenge = session['challenge']
    selection = run['id']
    digest = graph.digest(['recovery-review-v1', recovery_evidence.INTENT, selection, challenge])
    descriptor = dict(intent=recovery_evidence.INTENT, reviewHash=digest,
                      markerHash=ref['markerHash'], snapshotHash=ref['snapshotHash'])
    intent = graph.digest(['unknown-decision-v1', digest, session['reference']['savedRevision'],
                           decision_contract.LEGACY_EXPLANATION])
    _require(session['reference'] == ref and session['guard'] == graph.digest(marker)
             and time.monotonic() < session['deadline'])
    content = decision_contract.content(
        run, _original(marker), descriptor, selection=selection, challenge=challenge, now=int(time.time()),
        original_revision=session['reference']['savedRevision'],
        current_revision=ref['savedRevision'], intent_digest=intent)
    _require(content is not None, _STALE)
    return dict(content, **ref)


def _preview(studio, key):
    with _checked(studio, key) as (run, marker, ref):
        now = int(time.time())
        challenge = dict(nonceHash=secrets.token_hex(32), issuedAt=now, expiresAt=now+_LIMIT,
                         snapshotHash=ref['snapshotHash'], markerHash=ref['markerHash'])
        ticket = secrets.token_hex(32)
        state = dict(ticket=ticket, key=key, reference=ref, guard=graph.digest(marker),
                     challenge=challenge, deadline=time.monotonic()+_LIMIT, plan=graph.digest(one_use.plan()))
        _content(run, marker, ref, state)
        held = marker['version'] == 2
        progress = _progress(marker) if held else 'available'
    # Process inspection happens outside both evidence locks. The attestation
    # and native prompt are still necessary even when no match is visible.
    clients = None if held else _clients(studio)
    state['eligible'] = callable(studio.confirm_unknown) and quiescence.clear(clients)
    studio.unknown_review = state
    return dict(status='retired' if held else 'pending', ticket=ticket, expiresAt=challenge['expiresAt'],
                snapshotHash=ref['snapshotHash'], markerHash=ref['markerHash'], plan=one_use.plan(),
                clients=clients, canConfirm=state['eligible'], rehearsal=progress)


def _example_paths():
    # Separate files keep even a partial reservation from being used twice.
    return tuple(trial_state.STORE / ('unknown-example.' + suffix) for suffix in ('reserved', 'done'))


def _reserved(marker):
    return dict(version=1, mode='offline', decision=marker['decisionDigest'], plan=graph.digest(one_use.plan()))


def _progress(marker):
    reserved, done = _example_paths()
    if not os.path.lexists(reserved):
        _require(not os.path.lexists(done), _RESERVED)
        return 'available'
    _require(retention._read(reserved) == graph.encode(_reserved(marker)), _RESERVED)
    if not os.path.lexists(done):
        return 'reserved'
    completed = dict(reservation=graph.digest(_reserved(marker)), status='completed', providerCalls=0)
    _require(retention._read(done) == graph.encode(completed), _RESERVED)
    return 'completed'


def _exclusive(path, value, *, read=retention._read):
    raw = graph.encode(value)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        _require(stream.write(raw) == len(raw))
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    _require(read(path) == raw)


def _offline(marker):
    _require(marker['version'] == 2 and _progress(marker) == 'available', _RESERVED)
    reserved, done = _example_paths()
    receipt = _reserved(marker)
    _exclusive(reserved, receipt)
    answer = one_use.rehearse()
    _require(answer == dict(mode='offline', attempts=1, providerCalls=0, output=one_use.plan()['expected']))
    _exclusive(done, dict(reservation=graph.digest(receipt), status='completed', providerCalls=0))
    return answer


def _act(studio, op, key, data):
    if op == 'unknown-preview':
        return _preview(studio, key)
    session, studio.unknown_review = studio.unknown_review, None
    _require(session and session['key'] == key and type(data['ticket']) is str
             and data['ticket'] == session['ticket'] and session['plan'] == graph.digest(one_use.plan()))
    if op == 'unknown-live':
        # No Codex transport in this build can enforce a cost-free turn. This
        # denial happens before any account lookup, reservation or dispatch.
        return one_use.live()
    if op == 'unknown-record':
        _require(data['clientsClosed'] is True and data['permanent'] is True
                 and callable(studio.confirm_unknown), 'Review the decision in the installed Mac app.')
        with _checked(studio, key) as (run, marker, ref):
            _require(marker['version'] == 1)
            _content(run, marker, ref, session)
            summary = dict(key, snapshotHash=ref['snapshotHash'], markerHash=ref['markerHash'])
        _require(session['eligible'] and quiescence.clear(_clients(studio)), _CLIENTS)
        _require(studio.confirm_unknown(summary) is True,
                 'No decision recorded. Close other Studio windows and confirm on this Mac when ready.')
        _require(quiescence.clear(_clients(studio)), _CLIENTS)
    with studio.mutex:
        _require(not studio.stopping and not studio.active and not studio.builds, _BUSY)
        with _checked(studio, key, write=True) as (run, marker, ref):
            content = _content(run, marker, ref, session)
            if op == 'unknown-rehearse':
                return _offline(marker)
            _require(op == 'unknown-record' and marker['version'] == 1)
            unknown_store.write_held(marker, dict(content, confirmedLocally=True))
            studio.previews.clear()
            studio.review_comparison = None
        return _preview(studio, key)


def request(studio, op, data):
    _require(op in OPS)
    extra = '' if op == 'unknown-preview' else ' ticket'
    if op == 'unknown-record':
        extra += ' clientsClosed permanent'
    graph.shape(data, 'id seq digest'+extra, 'Review the selected run')
    key = {name: data[name] for name in ('id', 'seq', 'digest')}
    _require(type(key['seq']) is int and key['seq'] > 0 and
             type(key['id']) is str and type(key['digest']) is str)
    with studio.mutex:
        _require(not studio.selecting and not studio.active and not studio.builds and not studio.stopping, _BUSY)
        studio.selecting = True
    try:
        return _act(studio, op, key, data)
    except (OSError, trial_state.StateError, codex_adapter.AdapterError):
        raise ValueError(_UNAVAILABLE) from None
    finally:
        with studio.mutex:
            studio.selecting = False
