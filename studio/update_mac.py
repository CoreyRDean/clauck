"""Private local Mac channel. No network, shell, package extraction or privilege changes."""
import argparse
import contextlib
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile

APP = 'Clauck Studio.app'
BUNDLE = 'org.clauck.studio.preview'
ROOT = Path.home() / 'Library' / 'Application Support' / 'Clauck Studio Updates'
TARGET = Path('/Applications') / APP


def require(ok, why):
    if not ok:
        raise ValueError(why)


def signature(app):
    for cmd in (['/usr/bin/codesign', '--verify', '--deep', '--strict', str(app)],
                ['/usr/bin/lipo', str(app / 'Contents/MacOS/ClauckStudio'), '-verify_arch', 'arm64'],
                ['/usr/bin/lipo', str(app / 'Contents/MacOS/ClauckStudio'), '-verify_arch', 'x86_64']):
        subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=20)


def fingerprint(app):
    """Hash the entire regular-file tree, paths and execute bits. Reject links and writable shares."""
    require(app.is_absolute() and app.resolve() == app and app.is_dir(), 'Use a real app directory.')
    h = hashlib.sha256()
    remaining, count = 128 * 1024 * 1024, 1024
    stack = [app]
    while stack:
        entry = stack.pop()
        count -= 1
        meta = entry.lstat()
        require(count >= 0 and meta.st_uid == os.getuid() and not meta.st_mode & 0o022,
                'Unexpected app ownership, permissions or size.')
        name = str(entry.relative_to(app)).encode()
        h.update(len(name).to_bytes(4, 'big') + name)
        if stat.S_ISDIR(meta.st_mode):
            h.update(b'D')
            stack.extend(sorted(entry.iterdir()))
            continue
        require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1, 'Expected a regular app file.')
        remaining -= meta.st_size
        require(remaining >= 0, 'App exceeds the update size limit.')
        h.update(b'X' if meta.st_mode & 0o111 else b'F')
        h.update(meta.st_size.to_bytes(8, 'big'))
        with os.fdopen(os.open(entry, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as source:
            require(os.fstat(source.fileno()) == meta, 'App changed during inspection.')
            for chunk in iter(lambda: source.read(65536), b''):
                h.update(chunk)
    return h.hexdigest()


def identity(app, verify=signature):
    pin = fingerprint(app)
    verify(app)
    meta = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
    version, build = meta.get('CFBundleShortVersionString'), meta.get('CFBundleVersion')
    require(meta.get('CFBundleIdentifier') == BUNDLE and meta.get('CFBundleExecutable') == 'ClauckStudio'
            and meta.get('CFBundlePackageType') == 'APPL' and meta.get('ClauckLocalUpdate') is True and
            type(build) is str and re.fullmatch(r'[1-9][0-9]{0,8}', build) and
            type(version) is str and re.fullmatch(r'[0-9]{1,6}(\.[0-9]{1,6}){2}', version),
            'This is not a compatible Clauck Studio build.')
    return dict(version=version, build=int(build), sha256=pin)


def move(source, target, replacing):
    """APFS same-volume swap, or no-clobber first installation."""
    require(sys.platform == 'darwin', 'Local installation requires macOS.')
    fn = ctypes.CDLL(None, use_errno=True).renamex_np
    fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    fn.restype = ctypes.c_int
    # Darwin RENAME_SWAP and RENAME_EXCL. No fallback that removes the old app.
    if fn(os.fsencode(source), os.fsencode(target), 2 if replacing else 4) != 0:
        raise OSError(ctypes.get_errno(), 'Could not exchange the app bundles')


def sync(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def unique(items):
    result = dict(items)
    require(len(items) == len(result), 'Duplicate keys in the local update record.')
    return result


def valid(record):
    require(type(record) is dict and record.keys() == {'build', 'version', 'sha256', 'notes'} and
            type(record['build']) is int and 0 < record['build'] < 10**9 and
            type(record['version']) is str and re.fullmatch(r'[0-9]{1,6}(\.[0-9]{1,6}){2}', record['version']) and
            type(record['sha256']) is str and re.fullmatch('[0-9a-f]{64}', record['sha256']) and
            type(record['notes']) is str and 0 < len(record['notes']) <= 600 and
            record['notes'].isprintable(), 'Invalid local update details.')


class MissingRollback(ValueError):
    """The previous app is absent after all other copies have passed verification."""


class Channel:
    """A per-user cache of approved, locally built apps. Never trust an arbitrary installation path."""
    def __init__(self, root=ROOT, target=TARGET, verify=signature, exchange=move):
        self.root, self.target = root, target
        self.verify, self.exchange = verify, exchange
        self.manifest = root / 'channel.json'

    @contextlib.contextmanager
    def session(self, exclusive=False):
        """Hold a shared lease in each local runtime, including a detached worker."""
        # A status check may be verifying signatures while the editor starts.
        # Only an exchange must exclude sessions. Never replace this lock file.
        self.ensure_root()
        path = self.root / 'session.lock'
        fd = os.open(path, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            st = os.fstat(fd)
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid()
                    and not st.st_mode & 0o077, 'Invalid installed session record.')
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)

    def ensure_root(self):
        self.root.mkdir(mode=0o700, exist_ok=True)
        meta = self.root.lstat()
        require(stat.S_ISDIR(meta.st_mode) and self.root.resolve() == self.root and
                meta.st_uid == os.getuid() and not meta.st_mode & 0o077, 'Invalid private update directory.')

    @contextlib.contextmanager
    def lock(self):
        self.ensure_root()
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)

    def store(self, state):
        with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as handle:
            staging = Path(handle.name)
            try:
                handle.write(json.dumps(state, sort_keys=True, allow_nan=False).encode())
                handle.flush()
                os.fsync(handle.fileno())
                os.replace(staging, self.manifest)
                sync(self.root)
            finally:
                staging.unlink(missing_ok=True)

    def archive(self, record):
        valid(record)
        return self.root / (record['sha256'] + '.app')

    def check(self, bundle, record):
        valid(record)
        require(identity(bundle, self.verify) == {k: v for k, v in record.items() if k != 'notes'},
                'Build bytes or identity changed. Keep the current app.')

    def state(self):
        if not self.manifest.exists() and not self.manifest.is_symlink():
            return dict(format=1, installed=None, previous=None, latest=None, pending=None)
        meta = self.manifest.lstat()
        require(stat.S_ISREG(meta.st_mode) and meta.st_size <= 32000 and meta.st_nlink == 1 and
                not meta.st_mode & 0o077 and meta.st_uid == os.getuid(), 'Invalid local update file.')
        state = json.loads(self.manifest.read_bytes(), object_pairs_hook=unique)
        require(type(state) is dict and set(state) == {'format','installed','previous','latest','pending'}
                and type(state['format']) is int and state['format'] == 1, 'Invalid update record.')
        for key in ('installed','previous','latest','pending'):
            if state[key] is not None:
                valid(state[key])
        if state['pending']:
            # A crash can leave the durable receipt one step behind the atomic exchange.
            if self.target.exists() and fingerprint(self.target) == state['pending']['sha256']:
                self.check(self.target, state['pending'])
                prior = state['installed']
                if prior and prior['build'] > state['pending']['build']:
                    prior = None
                state.update(previous=prior, installed=state['pending'])
            elif state['installed']:
                self.check(self.target, state['installed'])
            else:
                require(not os.path.lexists(self.target), 'Unexpected Applications entry. Inspect it first.')
            state['pending'] = None
            self.store(state)
        return state

    def stage(self, source, notes, expected):
        with self.lock():
            info = dict(identity(source, self.verify), notes=notes)
            valid(info)
            require(info['sha256'] == expected, 'Review the exact build before staging it.')
            state = self.state()
            latest = state['latest']
            require(not latest or latest == info or latest['build'] < info['build'],
                    'Use a higher build number. Published build numbers are immutable.')
            dest = self.archive(info)
            if not os.path.lexists(dest):
                with tempfile.TemporaryDirectory(dir=self.root) as work:
                    copy = Path(work) / APP
                    shutil.copytree(source, copy, symlinks=True)
                    self.check(copy, info)
                    os.rename(copy, dest)
                    sync(self.root)
            self.check(dest, info)
            state['latest'] = info
            self.store(state)
            return info

    def status(self):
        with self.lock():
            state = self.state()
            current, latest = state['installed'], state['latest']
            require(current and latest, 'No local installation record.')
            newer = latest if latest['build'] > current['build'] else None
            self.check(self.target, current)
            for record in (current, newer):
                if record is not None:
                    self.check(self.archive(record), record)
            if state['previous']:
                previous = self.archive(state['previous'])
                try:
                    previous.lstat()
                except FileNotFoundError as error:
                    raise MissingRollback('The previous local build is missing.') from error
                self.check(previous, state['previous'])
            return dict(current=current, update=newer, previous=state['previous'])

    def apply(self, action, expected, running):
        with self.session(exclusive=True), self.lock():
            state = self.state()
            current, latest = state['installed'], state['latest']
            require(action in ('install','update','rollback'), 'Unknown local operation.')
            if action == 'install':
                require(not current and not running and not os.path.lexists(self.target),
                        'An installation already exists. Use the update button.')
            else:
                require(current and current['sha256'] == running, 'The installed app changed. Reopen Studio.')
                self.check(self.target, current)
                self.check(self.archive(current), current)
            desired = state['previous'] if action == 'rollback' else latest
            require(desired and desired['sha256'] == expected, 'Review the new build again.')
            require(action != 'update' or desired['build'] > current['build'], 'No newer build is available.')
            require(action != 'rollback' or desired['build'] < current['build'], 'No older build is available.')
            source = self.archive(desired)
            self.check(source, desired)
            parent = self.target.parent
            require(parent.is_dir() and parent.resolve() == parent, 'Use a local Applications directory.')
            require(os.access(parent, os.W_OK), 'Applications is not writable by this user.')
            folder = Path(tempfile.mkdtemp(prefix='.clauck-', dir=parent))
            preserve = False
            try:
                staged = folder / APP
                shutil.copytree(source, staged, symlinks=True)
                self.check(staged, desired)
                if current:
                    self.check(self.target, current)
                state['pending'] = desired
                self.store(state)
                new_inode = staged.lstat().st_ino
                preserve = True
                self.exchange(staged, self.target, bool(current))
                sync(parent)
                try:
                    self.check(self.target, desired)
                except Exception:
                    # Never remove or overwrite an unexpected Applications entry.
                    if self.target.lstat().st_ino == new_inode:
                        if current:
                            self.check(staged, current)
                            self.exchange(staged, self.target, True)
                            self.check(self.target, current)
                        else:
                            self.exchange(self.target, staged, False)
                        sync(parent)
                        state['pending'] = None
                        self.store(state)
                        preserve = False
                    raise
                if current:
                    self.check(staged, current)
                state.update(previous=None if action == 'rollback' else current, installed=desired, pending=None)
                self.store(state)
                preserve = False
            finally:
                if not preserve:
                    shutil.rmtree(folder)
            return desired


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('action', choices=['inspect','stage','install','check','update','rollback'])
    parser.add_argument('--app', type=Path)
    parser.add_argument('--notes')
    parser.add_argument('--expected')
    parser.add_argument('--running')
    args = parser.parse_args()
    channel = Channel()
    if args.action == 'inspect':
        info = identity(args.app)
    elif args.action == 'stage':
        info = channel.stage(args.app, args.notes, args.expected)
    elif args.action == 'check':
        try:
            info = channel.status()
        except MissingRollback as error:
            print(error, file=sys.stderr)
            raise SystemExit(3)
    else:
        info = channel.apply(args.action, args.expected, args.running)
    print(json.dumps(info, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError, plistlib.InvalidFileException):
        print('Studio could not verify the local build or update record. Check the installation and retry.', file=sys.stderr)
        sys.exit(1)
