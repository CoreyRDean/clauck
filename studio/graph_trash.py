"""Recoverable removal of exact saved graph snapshots from the local library."""
from contextlib import nullcontext
from cycles import library_lock
import os
import stat
import unicodedata

import drafts
import graph
from graph import require, shape


CHANGED = 'These snapshots changed. Open Library again before deleting.'
PRIVATE = 'Check the private graph folder and file permissions.'
RECOVER = 'Studio could not verify the move. Review Library and Deleted graphs before continuing.'


def _identity(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
            and not info.st_mode & 0o077 and info.st_size <= graph.LIMIT, PRIVATE)
    return [info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size]


def _item(folder, pin):
    path = folder / (pin + '.json')
    stamp = _identity(path)
    value, modified = drafts._read(path, graph.LIMIT)
    try:
        graph.validate(value)
    except graph.EmptyCriterion:
        graph.check_search_repair(value)
    require(stamp == _identity(path) and graph.digest(value) == pin, CHANGED)
    return dict(pin=pin, name=value['name'], version=value['version'], modified=modified), stamp


def _pins(g):
    for pin, child in g.get('packages', {}).items():
        yield pin
        yield from _pins(child)


def _protection(studio, saved, slots, schedules, wanted):
    """Snapshots in runs, proposals and exports are self-contained. Never edit those records."""
    why = {}

    def protect(keys, message):
        for pin in wanted.intersection(keys):
            why.setdefault(pin, message)

    for g in saved.values():
        protect(_pins(g), 'A saved graph pins this snapshot. Check the dependencies of '+g['name']+'.')
    for path in slots.folder.glob('*.json') if slots else ():
        key = '' if path.stem == 'new' else path.stem
        draft = slots._current(key)[0]['graph']
        if draft is not None:
            protect([key, *_pins(draft)], 'A saved Builder draft uses this snapshot. Review the draft first.')
    for row in schedules.values():
        if not row['retired']:
            config = row['config']
            protect([config['pin'], *_pins(config['graph'])],
                    'A schedule uses this snapshot. Review its schedule first.')
    drafts._directory(studio.versions.root)
    for path in studio.versions.root.glob('*.json'):
        record, _ = drafts._read(path, 512)
        shape(record, 'previous next', 'Saved version link')
        require(record['previous'] == studio.versions._pin(path.stem), 'Check the saved version link.')
        protect([path.stem, studio.versions._pin(record['next'])], 'This snapshot is part of a linked version history.')
    cogs = studio.home / 'cogs'
    if os.path.lexists(cogs):
        drafts._directory(cogs)
        for pin in wanted:
            if os.path.lexists(cogs / (pin + '.json')):
                protect([pin], 'This snapshot belongs to a saved Cog. Keep its definition in the library.')
    for folder in ('catalog', 'store-previews', 'private-releases'):
        root = studio.home / folder
        if not os.path.lexists(root):
            continue
        drafts._directory(root)
        if folder == 'catalog':
            for entry in root.iterdir():
                if len(entry.name) != 64:
                    continue
                drafts._directory(entry)
                receipt, _ = drafts._read(entry / 'source.json', graph.LIMIT)
                protect([receipt['pin']], 'This graph belongs to an installed Cycle package.')
        else:
            import package_store
            for entry in root.glob('*.json'):
                raw = package_store._local_bytes(entry)
                if folder == 'store-previews':
                    protect([graph.loads(raw)['receipt']['pin']], 'This graph belongs to a saved Store package.')
                else:
                    import clauck_release
                    _, item = clauck_release.read(raw, validate=graph.validate)
                    protect([graph.digest(item), *_pins(item)], 'This snapshot belongs to a saved package.')
    return why


def _family(g):
    return unicodedata.normalize('NFKC', g['name']).lower().strip()


def _review(studio, data, slots, schedules):
    pins, selected = data['pins'], data['selected']
    require(type(pins) is list and pins and all(studio.versions._pin(p) for p in pins)
            and type(selected) is str and selected in pins and len(set(pins)) == len(pins), CHANGED)
    warnings = []
    saved = {graph.digest(g): g for g in studio.saved_graphs(warnings)}
    require(not warnings, 'Studio could not verify every saved dependency. Check the library first.')
    require(all(p in saved for p in pins), CHANGED)
    # Names detect stale groups. They never add to the explicit set of targets.
    family = {p for p, g in saved.items() if _family(g) == _family(saved[selected])}
    require(family.issuperset(pins), CHANGED)
    why = _protection(studio, saved, slots, schedules, set(pins))
    items, stamps = [], {}
    for pin in pins:
        item, stamps[pin] = _item(studio.library, pin)
        items.append(dict(item, reason=why.get(pin, '')))
    ticket = graph.digest([selected, items, stamps, sorted(family)])
    return dict(items=items, ticket=ticket, singleID=graph.digest([ticket, [selected]]),
                groupID=graph.digest([ticket, pins])), stamps


def _sync(directory):
    fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _move(source, target, stamps):
    """Both folders are private and the library lock covers this entire group."""
    files = [(source / (k+'.json'), target / (k+'.json'), v) for k, v in stamps.items()]
    require(all(not os.path.lexists(b) for _, b, _ in files),
            'A snapshot is already present. Studio will not overwrite it.')
    moved = []
    try:
        for a, b, stamp in files:
            require(_identity(a) == stamp and not os.path.lexists(b), CHANGED)
            os.rename(a, b)
            moved.append((a, b, stamp))
            require(_identity(b)[:2] == stamp[:2], CHANGED)
        _sync(target)
        _sync(source)
    except (OSError, ValueError) as error:
        for a, b, stamp in reversed(moved):
            try:
                if not os.path.lexists(a) and _identity(b)[:2] == stamp[:2]:
                    os.rename(b, a)
            except (OSError, ValueError):
                pass  # Leave surviving items visible in their actual folders.
        raise ValueError(RECOVER) from error


def _group(studio, folder):
    drafts._directory(folder)
    ticket = studio.versions._pin(folder.name)
    items, stamps, unavailable = [], {}, []
    for path in sorted(folder.iterdir()):
        try:
            require(path.suffix == '.json', PRIVATE)
            pin = studio.versions._pin(path.stem)
            item, stamps[pin] = _item(folder, pin)
            items.append(item)
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            # Never read through a link or rewrite a damaged file. Preserve healthy siblings.
            unavailable.append(os.fsencode(path.name).hex())
    return dict(id=ticket, items=items, when=folder.stat().st_mtime_ns//1_000_000,
                incomplete=bool(unavailable), revision=graph.digest([ticket, items, stamps, unavailable])), stamps


def _archive(studio, root, op, data):
    if op == 'graph-deleted':
        shape(data, '', 'Deleted graphs')
        groups, warnings = [], []
        if os.path.lexists(root):
            drafts._directory(root)
            for folder in root.iterdir():
                try:
                    group, _ = _group(studio, folder)
                    if group['incomplete']:
                        warnings.append('A deleted snapshot could not be verified. Restore the others individually.')
                    if group['items']:
                        groups.append(group)
                except (ValueError, TypeError, KeyError, OSError, RecursionError):
                    warnings.append('A deleted graph could not be verified. Its files remain in place.')
        return dict(groups=sorted(groups, key=lambda g:g['when'], reverse=True), warnings=warnings)
    shape(data, 'id revision pins confirmed', 'Restore graphs')
    drafts._directory(root)
    folder = root / studio.versions._pin(data['id'])
    group, stamps = _group(studio, folder)
    require(stamps and data['confirmed'] is True and data['revision'] == group['revision'],
            'The deleted snapshots changed. Review them again.')
    pins = data['pins']
    require(type(pins) is list and (pins == sorted(stamps) and not group['incomplete'] or
            len(pins) == 1 and type(pins[0]) is str and pins[0] in stamps),
            'Choose one saved snapshot or the exact group.')
    _move(folder, studio.library, {pin: stamps[pin] for pin in pins})
    if len(pins) == len(stamps) and not group['incomplete']:
        folder.rmdir()
        _sync(root)
    return dict(restored=sorted(pins))


def _remove(studio, root, op, data):
    write = op == 'graph-delete'
    shape(data, 'selected pins' + (' ticket allListed confirmed' if write else ''), 'Delete graph')
    slots = drafts.Drafts(studio.home) if write or os.path.lexists(studio.home / 'builder-drafts') else None
    with (slots._lock(False) if slots else nullcontext()), studio.workspace.schedules._locked(read=True) as schedules:
        review, stamps = _review(studio, data, slots, schedules)
        if not write:
            return review
        require(data['ticket'] == review['ticket'] and data['confirmed'] is True and
                type(data['allListed']) is bool, CHANGED)
        targets = data['pins'] if data['allListed'] else [data['selected']]
        for item in review['items']:
            if item['pin'] in targets:
                require(not item['reason'], item['reason'])
        root.mkdir(mode=0o700, exist_ok=True)
        drafts._directory(root)
        batch = root / graph.digest([data['ticket'], targets])
        # A crash or a failed first move may leave the original empty directory.
        batch.mkdir(mode=0o700, exist_ok=True)
        drafts._directory(batch)
        require(not any(batch.iterdir()), RECOVER)
        _sync(root)
        _move(studio.library, batch, {pin: stamps[pin] for pin in targets})
        moved, _ = _group(studio, batch)
        require(not moved['incomplete'] and set(targets) == {i['pin'] for i in moved['items']}, RECOVER)
        return moved


def request(studio, op, data):
    root = studio.home / 'deleted-graphs'
    try:
        with library_lock(studio.library, write=op in ('graph-delete', 'graph-restore')):
            if op in ('graph-deleted', 'graph-restore'):
                return _archive(studio, root, op, data)
            require(op in ('graph-delete-preview', 'graph-delete'), CHANGED)
            return _remove(studio, root, op, data)
    except (OSError, TypeError, KeyError, RecursionError) as error:
        raise ValueError(RECOVER) from error
