"""Private evidence for a new foreground route. The original ledger stays pending.

All operations here require the user-wide guarded-turn lock. Nothing removes or
repairs an incomplete transition. Every new send reserves a pending state first.
"""
from contextlib import contextmanager
import os
import re
import stat

import engine
import graph
import one_use
import retention
import trial_state as guard
import unknown_actions
import unknown_snapshot
import unknown_store


def folder():
    return guard.STORE / guard.FOREGROUND


def _require(ok):
    if not ok:
        raise guard.StateError('trial_storage')


def _read(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as fp:
        info = os.fstat(fp.fileno())
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and guard._private(info)
                 and info.st_size <= 16384 and os.path.samestat(info, path.lstat()))
        raw = fp.read(16385)
    item = graph.loads(raw)
    _require(type(item) is dict and graph.encode(item) == raw and len(raw) == info.st_size)
    return item


def append(path, item):
    unknown_actions._exclusive(path, item, read=lambda name: graph.encode(_read(name)))


def frozen(path):
    if path.parent != guard.STORE / 'runs' or not guard.separated():
        return False
    try:
        return _read(folder() / 'review.json')['selection'] == path.stem
    except (ValueError, OSError, KeyError, guard.StateError):
        return True


def _hex(value, length=64):
    return type(value) is str and len(value) == length and re.fullmatch('[a-f0-9]+', value)


def _policy(salt, binding, manual):
    return dict(version=1, strategy='zero-balance', salt=salt, account=binding, manual=manual,
                test=one_use._GRAPH, request=one_use._REQUEST, reloadOff=True, credits=False,
                scheduled=False, oldRuns=False)


def _seal(original, selection, salt, binding, manual):
    return dict(original=original, selection=selection, policy=_policy(salt, binding, manual))


def _binding(seal):
    return graph.digest(['foreground-v1', seal])


def authorization(seal, state):
    """A new decision invalidates outstanding worker and Builder tickets."""
    if 'interruption' in state:
        return graph.digest(['manual-grant-v1', _binding(seal), state['interruption']])
    return _binding(seal)


def _state(phase, attempts=0, proof=None):
    return dict(phase=phase, attempts=attempts, proof=proof)


def _save(seal, item, *, new=False):
    lock = folder() / 'state.lock'
    retention.commit(lock, _binding(seal), graph.digest(item),
                     lambda: retention.atomic(lock.with_suffix('.json'), graph.encode(item)), new=new)
    _require(_current(seal) == item)


def _current(seal):
    lock = folder() / 'state.lock'
    item = _read(lock.with_suffix('.json'))
    latest, transition = retention._head(lock, _binding(seal))
    _require(not transition and graph.digest(item) == latest.hex())
    phase, count, proof = item['phase'], item['attempts'], item['proof']
    required = _state(phase, count, proof)
    if 'interruption' in item:
        required['interruption'] = item['interruption']
    _require(item == required and type(count) is int and count >= 0)
    if phase in ('test-ready', 'testing'):
        _require(proof is None and count == (0 if phase == 'test-ready' else 1))
    else:
        _require(phase in ('tested', 'enabled', 'sending') and count >= 1 and _hex(proof))
        _require(phase == 'tested' or seal['policy']['manual'] is True)
        _require(phase != 'sending' or count >= 2)
    import interrupted_manual
    interrupted_manual.verify(seal, item)
    return item


def create(studio, run, marker, decision, salt, binding, manual):
    """Append a separate owner decision. Never transition the historical hold."""
    with guard._storage():
        _require(studio.home == guard.STORE and marker['version'] == 1 and marker['status'] == 'pending'
                 and marker == guard._settled_marker(guard.STORE / 'guarded-turn.lock')
                 and type(manual) is bool and _hex(salt) and _hex(binding))
        original = unknown_store._envelope(marker, decision)
        seal = _seal(original, run['id'], salt, binding, manual)
        base = folder()
        base.mkdir(mode=0o700)
        fd = os.open(base.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        append(base / 'review.json', seal)
        (base / 'state.lock').touch(mode=0o600, exist_ok=False)
        _save(seal, _state('test-ready'), new=True)
        return _binding(seal)


def _load(studio, marker):
    base = folder()
    info = base.lstat()
    _require(studio.home == guard.STORE and stat.S_ISDIR(info.st_mode) and guard._private(info)
             and marker and marker['version'] == 1 and marker['status'] == 'pending')
    seal = _read(base / 'review.json')
    row, policy, selection = seal['original']['decision'], seal['policy'], seal['selection']
    _require(_hex(selection, 32) and _hex(policy['salt']) and _hex(policy['account'])
             and type(policy['manual']) is bool and row['selectionHash'] == graph.digest(selection))
    expected = _seal(unknown_store._envelope(marker, row), selection, policy['salt'],
                     policy['account'], policy['manual'])
    _require(graph.encode(seal) == graph.encode(expected))
    reference = unknown_actions._reference(studio, marker)
    _require(all(row[k] == v for k, v in reference.items()))
    return seal, _current(seal)


def _proof(studio, seal):
    """Recheck the actual completed run. A valid model reply alone is insufficient."""
    run_id = test_id(seal)
    with unknown_snapshot.checked(studio.engine, run_id) as (run, head):
        fixed = one_use.plan()
        step = run['states']['draft']
        calls = [e for e in run['events'] if e['event'] == 'inference']
        _require(run['status'] == step['status'] == 'completed' and run['digest'] == one_use._GRAPH
                 and run['graph'] == one_use._definition() and run['inputs'] == {'note': fixed['input']}
                 and run['grants'] == ['inference'] and 'reference' not in run
                 and run['callBudget'] == dict(initial=1, maximum=1, used=1)
                 and step['attempts'] == len(calls) == 1 and step['retries'] == 0
                 and step['output'] == fixed['expected'] and calls[0]['node'] == 'draft'
                 and calls[0]['request'] == one_use._REQUEST)
        meta = calls[0]['provenance']
        _require(meta.get('tools') is False and meta.get('creditsAllowed') is False
                 and meta.get('ephemeral') is True and meta.get('structured') is True
                 and _hex(meta['callDigest']) and meta['outputDigest'] == graph.digest(step['output']))
        engine._allowance_audit(meta)
        return graph.digest([_binding(seal), graph.digest(run), head])


def test_id(seal):
    return graph.digest(['three-herbs-v1', _binding(seal)])[:32]


@contextmanager
def checked(studio, marker):
    """Pin the original run through a request. All lock attempts are nonblocking."""
    with guard._storage():
        seal, state = _load(studio, marker)
        record = seal['original']['decision']
    with unknown_snapshot.checked(studio.engine, seal['selection']) as (run, head):
        _require(record['snapshotHash'] == graph.digest(run) and record['runHeadHash'] == head
                 and engine.replay_locks(run))
        if state['proof'] is not None:
            with guard._storage():
                _require(_proof(studio, seal) == state['proof'])
        yield seal, state


def complete(studio, marker, token):
    with checked(studio, marker) as (seal, state), guard._storage():
        _require(_binding(seal) == token and state == _state('testing', 1))
        proof = _proof(studio, seal)
        target = 'enabled' if seal['policy']['manual'] else 'tested'
        _save(seal, _state(target, 1, proof))
        return target


class Receipt:
    """Reserve before the first byte. A failed or interrupted reservation stays held."""
    def __init__(self, studio, marker, seal, state):
        self.studio, self.marker, self.seal, self.before = studio, marker, seal, state
        self.testing = state['phase'] == 'test-ready'
        self.pending = None
        self.finished = False

    def _check(self, expected):
        with guard._storage():
            guard._require(guard._settled_marker(guard.STORE / 'guarded-turn.lock') == self.marker)
            _require(_load(self.studio, self.marker) == (self.seal, expected))

    def begin(self):
        with guard._storage():
            _require(self.pending is None and self.before['phase'] in ('test-ready', 'enabled'))
            self._check(self.before)
            self.pending = dict(self.before, phase='testing' if self.testing else 'sending',
                                attempts=self.before['attempts'] + 1)
            _save(self.seal, self.pending)

    def cancel_unsent(self):
        with guard._storage():
            _require(self.pending is not None and not self.finished)
            self._check(self.pending)
            _save(self.seal, self.before)

    def finish(self):
        with guard._storage():
            _require(self.pending is not None and not self.finished)
            self._check(self.pending)
            self.finished = True
            # Commit the fixed test only after its journal has also settled.
            if not self.testing:
                _save(self.seal, dict(self.pending, phase='enabled'))
