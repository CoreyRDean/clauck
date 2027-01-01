"""Maintain only a scheduler-created catalog. Never edit or remove a host skill."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile


STAMP = '.clauck-catalog.sha256'


def inventory(folder, installed=False):
    records = []
    for path in sorted(folder.rglob('*')):
        name = path.relative_to(folder).as_posix()
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            records.append([name, 'dir'])
            continue
        if not stat.S_ISREG(mode) or path.stat().st_nlink != 1 or path.name.casefold() == 'skill.md':
            raise ValueError('Unexpected file in catalog')
        if name == STAMP and installed:
            continue
        if name.casefold() == STAMP:
            raise ValueError('Reserved catalog entry')
        records.append([name, hashlib.sha256(path.read_bytes()).hexdigest()])
    return hashlib.sha256(json.dumps(records).encode()).hexdigest()


def move(src, dst):
    # macOS refuses to replace even an empty destination.
    library = ctypes.CDLL(None, use_errno=True)
    if sys.platform == 'darwin':
        result = library.renamex_np(os.fsencode(src), os.fsencode(dst), 4)
    elif sys.platform.startswith('linux') and hasattr(library, 'renameat2'):
        result = library.renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 1)
    else:
        raise ValueError('No exclusive directory move on this host')
    if result:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def studio_guide(root):
    # An arbitrary SKILL.md plus its checksum does not establish this layout.
    paths = ('SKILL.md', 'references/build.json', 'scripts/review.pyz')
    sums = root / 'SHA256SUMS'
    if sums.is_symlink() or not sums.is_file():
        return False
    lines = set(sums.read_text().splitlines())
    for name in paths:
        path = root / name
        if path.resolve() != path or not path.is_file():
            return False
        if hashlib.sha256(path.read_bytes()).hexdigest() + '  ' + name not in lines:
            return False
    version = json.loads((root / 'references/build.json').read_bytes())
    return isinstance(version, dict) and version.get('product') == 'Clauck Studio'


def install(home, source):
    if not home.is_absolute() or home.resolve(strict=True) != home:
        raise ValueError('Check the home path')
    root = home
    for name in ('.claude', 'skills', 'clauck'):
        root = root / name
        if root.is_symlink():
            raise ValueError('Check the linked skill folder')
        root.mkdir(mode=0o700, exist_ok=True)
    target = root / 'marketplace'
    if target.is_symlink() or source.resolve(strict=True) != source or not (source / 'index.json').is_file():
        raise ValueError('Check the marketplace path')
    # A custom skill is not a place to add new scheduler files.
    if any(entry.name != 'marketplace' for entry in root.iterdir()) and not studio_guide(root):
        raise ValueError('Keep the independent skill unchanged')
    digest = inventory(source)
    old = None
    if target.exists():
        marker = target / STAMP
        if marker.is_symlink() or not marker.is_file():
            raise ValueError('Existing catalog has no ownership receipt')
        old = inventory(target, installed=True)
        if marker.read_text() != old:
            raise ValueError('Existing catalog has local changes')
        if old == digest:
            return 'Catalog already current'
    # Keep staging and any previous copy outside both the job and skill lists.
    work = Path(tempfile.mkdtemp(prefix='.clauck-marketplace-', dir=home / '.claude'))
    ready = work / 'catalog'
    shutil.copytree(source, ready, symlinks=True)
    if inventory(ready) != digest:
        raise ValueError('Catalog copy changed')
    # copytree preserves a checkout's group write bits and read-only modes.
    # Normalize the checked private copy only, before it enters discovery.
    for entry in (ready, *ready.rglob('*')):
        entry.chmod(0o700 if entry.is_dir() else 0o600)
    with (ready / STAMP).open('x') as stream:
        stream.write(digest)
    previous = work / 'previous'
    if old:
        move(target, previous)
    try:
        if old and (previous.is_symlink() or inventory(previous, installed=True) != old
                    or (previous / STAMP).read_text() != old):
            raise ValueError('Catalog changed during setup')
        move(ready, target)
    except BaseException:
        if old and not os.path.lexists(target):
            move(previous, target)
        raise
    if old:
        return 'Catalog updated. Earlier catalog kept at ' + str(previous)
    work.rmdir()
    return 'Installed job catalog'


if __name__ == '__main__':
    try:
        source = Path(sys.argv[1])
        print(install(Path.home(), source.parent.resolve(strict=True) / source.name))
    except (OSError, ValueError, AttributeError, RuntimeError) as exc:
        sys.exit('Catalog setup stopped. ' + str(exc))
