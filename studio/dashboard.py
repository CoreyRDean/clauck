"""Local ordered references to exact saved Cycles. No input, grant or run state."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
import re
import secrets
from types import SimpleNamespace

import cycles
import drafts
import graph
import retention


_FILE = 'dashboard.json'
_BAD = 'Cannot verify dashboard shortcuts. Check the private dashboard.json file.'
_STALE = 'Dashboard shortcuts changed. Refresh the dashboard and try again.'
_MISSING = 'Cannot verify this saved Cycle. Check its version in Library or remove the shortcut.'
_PIN = re.compile('[0-9a-f]{64}')


def _pin(value):
    return type(value) is str and _PIN.fullmatch(value) is not None


def _present(path):
    # A dangling link or an unreadable record cannot count as a missing Cog.
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def read(home):
    """Atomic snapshot. Retain missing pins so they can still be removed."""
    home = Path(home)
    try:
        drafts._directory(home)
        try:
            record, _ = drafts._read(home / _FILE, graph.LIMIT)
        except FileNotFoundError:
            return dict(pins=[], revision=graph.digest([]))
        graph.shape(record, 'format nonce pins revision', 'Dashboard')
        revision = record.pop('revision')
        pins = record['pins']
        graph.require(type(record['format']) is int and record['format'] == 1
                      and _pin(record['nonce']) and revision == graph.digest(record)
                      and type(pins) is list and all(map(_pin, pins))
                      and len(set(pins)) == len(pins), _BAD)
        return dict(pins=pins, revision=revision)
    except (OSError, TypeError, ValueError, RecursionError, OverflowError):
        raise ValueError(_BAD) from None


@contextmanager
def _current(home, pin, revision, *, write, resolve):
    graph.require(_pin(pin), 'Choose an exact saved Cycle version.')
    try:
        drafts._directory(home)
        with ExitStack() as stack:
            # Cog saves lock the shelf before the library. Never invert that order.
            shelf = home / 'cogs'
            if resolve and _present(shelf):
                stack.enter_context(cycles.library_lock(shelf, write=False))
            stack.enter_context(cycles.library_lock(home / 'cycles', write=write))
            state = read(home)
            graph.require(state['revision'] == revision, _STALE)
            yield state['pins']
    except OSError:
        raise ValueError('Check the private Studio folders and refresh the dashboard.') from None


def _saved(home, pin):
    library = home / 'cycles'
    try:
        source, _ = drafts._read(library / (pin + '.json'), graph.LIMIT)
        graph.require(graph.digest(graph.validate(source, check_fields=True)) == pin, _MISSING)
    except (ValueError, OSError, TypeError, KeyError, IndexError, RecursionError, OverflowError):
        raise ValueError(_MISSING) from None
    error = 'Choose a saved Cycle instead of a Cog.'
    shelf = home / 'cogs'
    if _present(shelf):
        drafts._directory(shelf)
        graph.require(not _present(shelf / (pin + '.json')), error)
    # Only a single Agent or Transform can be a packaged Cog (clauck_release).
    # Broken receipts cannot affect unrelated multi-step Cycles.
    actions = [n['kind'] for n in source['nodes'] if n['kind'] != 'input']
    if actions in (['agent'], ['script']):
        import package_store
        view = SimpleNamespace(home=home, versions=SimpleNamespace(library=library))
        origins = package_store.library_origins(view)
        graph.require(not origins['unavailable'],
                      'Cannot verify package sources. Check the saved copies in Library.')
        for item in origins['items']:
            if item['pin'] == pin:
                graph.require(item['kind'] == 'cycle', error)
    return source


def require(home, pin, revision):
    """Resolve again before review and before a fresh start. Never use examples."""
    home = Path(home)
    with _current(home, pin, revision, write=False, resolve=True) as pins:
        graph.require(pin in pins, _STALE)
        return _saved(home, pin)


@contextmanager
def admission(home, ref, definition):
    """Hold pin membership and the saved version stable until creation."""
    graph.shape(ref, 'pin revision', 'Dashboard shortcut')
    pin = ref['pin']
    graph.require(graph.digest(definition) == pin, 'Review the pinned Cycle again.')
    home = Path(home)
    with _current(home, pin, ref['revision'], write=False, resolve=True) as pins:
        graph.require(pin in pins, _STALE)
        _saved(home, pin)
        yield


def change(home, data):
    graph.shape(data, 'revision action pin', 'Dashboard change')
    home = Path(home)
    action, pin = data['action'], data['pin']
    graph.require(action in ('pin', 'remove', 'up', 'down'), 'Choose a dashboard action.')
    with _current(home, pin, data['revision'], write=True, resolve=action == 'pin') as pins:
        if action == 'pin':
            graph.require(pin not in pins, 'This version is already pinned.')
            _saved(home, pin)
            pins.append(pin)
        else:
            graph.require(pin in pins, _STALE)
            index = pins.index(pin)
            if action == 'remove':
                pins.pop(index)
            else:
                other = index + (-1 if action == 'up' else 1)
                graph.require(0 <= other < len(pins), 'This shortcut is already at the edge.')
                pins[index], pins[other] = pins[other], pins[index]
        record = dict(format=1, nonce=secrets.token_hex(32), pins=pins)
        revision = graph.digest(record)
        raw = graph.encode(dict(record, revision=revision))
        graph.require(len(raw) <= graph.LIMIT, 'Remove a shortcut before pinning another Cycle.')
        retention.atomic(home / _FILE, raw)
        return dict(pins=pins, revision=revision)
