"""Freeze a source directory against a separately held inventory digest."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def identity(st):
    # Reading a file can advance its access time.
    return (st.st_dev, st.st_ino, st.st_mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def scan(folder):
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Select a real directory")
    manifest, units = {}, []
    names = sorted(os.listdir(folder))
    if not 1 <= len(names) <= 256:
        raise ValueError("Expected 1 to 256 documents")
    stamps = {}
    remaining = 2_000_000
    for name in names:
        path = folder / name
        if path.suffix.lower() not in ('.txt', '.md') or not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("Unexpected entry " + name)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
            before = os.fstat(f.fileno())
            data = f.read(remaining + 1)
            if (identity(before) != identity(os.fstat(f.fileno()))
                    or identity(before) != identity(path.lstat()) or not stat.S_ISREG(before.st_mode)):
                raise ValueError("Changed during capture " + name)
        stamps[name] = identity(before)
        remaining -= len(data)
        if remaining < 0 or not data or b'\0' in data:
            raise ValueError("Empty, binary or oversized source " + name)
        manifest[name] = dict(bytes=len(data), sha256=sha(data), mode='%04o' % stat.S_IMODE(before.st_mode))
        units.append(dict(name=name, text=data.decode('utf8'), sha256=sha(data)))
    if (sorted(os.listdir(folder)) != names or
            any(identity((folder / n).lstat()) != stamps[n] for n in names)):
        raise ValueError("Directory changed during capture")
    return manifest, units


def capture(directory, inventory_path, expected_sha256):
    with os.fdopen(os.open(inventory_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("Expected a regular inventory file")
        data = handle.read(262145)
    if len(data) > 262144:
        raise ValueError("Inventory too large")
    if sha(data) != expected_sha256:
        raise ValueError("Inventory changed")
    expected = json.loads(data, object_pairs_hook=unique)
    actual, units = scan(directory)
    if type(expected) is not dict:
        raise ValueError("Invalid inventory")
    problems = []
    for name in sorted(set(expected) | set(actual)):
        if name not in actual:
            problems.append('missing ' + name)
        elif name not in expected:
            problems.append('unexpected ' + name)
        elif json.dumps(expected[name], sort_keys=True) != json.dumps(actual[name], sort_keys=True):
            problems.append('changed ' + name)
    if problems:
        raise ValueError(', '.join(problems))
    return units


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory')
    parser.add_argument('inventory')
    parser.add_argument('--verify', metavar='SHA256')
    args = parser.parse_args()
    if args.verify is not None:
        if len(args.verify) != 64 or set(args.verify) - set('0123456789abcdef'):
            parser.error('Provide a lowercase SHA-256 digest')
        units = capture(args.directory, args.inventory, args.verify)
        print("Verified", len(units), "documents against", args.verify)
    else:
        inventory, _ = scan(args.directory)
        raw = (json.dumps(inventory, indent=2) + '\n').encode()
        with os.fdopen(os.open(args.inventory, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as output:
            output.write(raw)
        print(sha(raw))
