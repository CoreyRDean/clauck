"""Inspect, install or verify the standalone Clauck Studio guide, offline.

The default action only reads. No shell, plugin manager, Studio workspace,
model, schedule, account, service or other installer is involved.
"""
import argparse
import contextlib
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import stat
import sys

ROOT = Path(__file__).resolve().parent.parent
GUIDE = (
    'SKILL.md', 'agents/openai.yaml', 'references/setup.md',
    'references/cycles.md', 'references/interfaces.md', 'references/recovery.md',
)
HOSTS = {'codex': '.agents', 'claude': '.claude'}
NAME = 'clauck'
CONFLICT = ('This name is in use or its contents differ. Keep the existing skill. '
            'Read the repository guide directly until the owner resolves the conflict.')


def module(path):
    if path.resolve() != path or not path.is_file():
        raise ValueError('Use a complete, reviewed Studio source bundle')
    spec = importlib.util.spec_from_file_location(path.stem, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def content(root=ROOT):
    package = module(root / 'tools/package_cli.py')
    version = module(root / 'studio/build_id.py')
    files = {name: package.source(root, 'skills/clauck/' + name) for name in GUIDE}
    if not files['SKILL.md'].startswith(b'---\nname: clauck\n'):
        raise ValueError('Check the Studio skill name')
    # Rebase the node manual's checkout links for the standalone layout.
    nodes = package.source(root, 'studio/NODES.md').decode()
    for old, new in [
            ('GUIDE.md#generate-a-cycle-from-an-input', 'interfaces.md#generated-plans'),
            ('GUIDE.md#when-a-script-needs-a-folder-that-cannot-exist-yet',
             'interfaces.md#script-destinations'),
            ('../examples/portable/checklist/cycle.json', '../assets/checklist.json')]:
        nodes = nodes.replace('(' + old + ')', '(' + new + ')')
    files['references/nodes.md'] = nodes.encode()
    for target, source in [('assets/checklist.json', 'examples/portable/checklist/cycle.json'),
                           ('assets/title.json', 'examples/portable/title.json'),
                           ('assets/inputs.json', 'examples/portable/inputs.json'),
                           ('LICENSE', 'LICENSE')]:
        files[target] = package.source(root, source)
    # Deliver only a review entry point. Use Studio's own graph, plan and privacy code.
    runtime = {key + '.py': package.source(root, 'studio/' + key + '.py')
               for key in package.RUNNER - {'cli', 'cli_human', 'run_to', 'rehearsal'}}
    runtime['LICENSE'] = files['LICENSE']
    runtime['__main__.py'] = package.source(root, 'studio/cycle_review.py')
    files['scripts/review.pyz'] = package.archive(runtime, runner=True)
    files['references/build.json'] = json.dumps(
        dict(product='Clauck Studio', version=version.VERSION, build=version.BUILD, format=1),
        sort_keys=True, indent=2).encode() + b'\n'
    files['SHA256SUMS'] = package.hashes(files)
    return files


def unique_move(source, a, target, b):
    # A check followed by rename() can replace a concurrently created empty directory.
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == 'darwin':
        rename, exclusive = libc.renameatx_np, 4  # RENAME_EXCL
    elif sys.platform.startswith('linux') and hasattr(libc, 'renameat2'):
        rename, exclusive = libc.renameat2, 1  # RENAME_NOREPLACE
    else:
        raise ValueError('Exclusive install unavailable. Use the guide from the repository.')
    if rename(a, os.fsencode(source), b, os.fsencode(target), exclusive):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def present(parent, name):
    try:
        os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


@contextlib.contextmanager
def directory(path, parent=None, *, create=False):
    if create:
        try:
            os.mkdir(path, 0o700, dir_fd=parent)
        except FileExistsError:
            pass
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise ValueError('Choose a directory owned by you without group or public write access')
        yield fd
    finally:
        os.close(fd)


def verify(fd, files, *, independent_cache=False):
    tree = {}
    for key, data in files.items():
        name, part, rest = key.partition('/')
        if part:
            tree.setdefault(name, {})[rest] = data
        else:
            tree[name] = data
    names = set(os.listdir(fd))
    if independent_cache and 'marketplace' in names:
        # A scheduler catalog is outside the verified guide. Never read its
        # prompts, install its jobs or take ownership of its contents.
        with directory('marketplace', fd) as cache:
            index = os.stat('index.json', dir_fd=cache, follow_symlinks=False)
            if (not stat.S_ISREG(index.st_mode) or index.st_uid != os.geteuid()
                    or index.st_nlink != 1 or index.st_mode & 0o022
                    or present(cache, 'SKILL.md')):
                raise ValueError(CONFLICT)
        names.remove('marketplace')
    if names != set(tree):
        raise ValueError(CONFLICT)
    for name, wanted in tree.items():
        if isinstance(wanted, dict):
            with directory(name, fd) as child:
                verify(child, wanted)
            continue
        record = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if not (stat.S_ISREG(record.st_mode) and record.st_nlink == 1
                and record.st_uid == os.geteuid() and not record.st_mode & 0o022
                and record.st_size == len(wanted)):
            raise ValueError(CONFLICT)
        reader = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
        with os.fdopen(reader, 'rb') as stream:
            if not os.path.samestat(record, os.fstat(reader)) or stream.read(len(wanted) + 1) != wanted:
                raise ValueError(CONFLICT)


def write_files(fd, files):
    for key, data in files.items():
        head, part, name = key.partition('/')
        if part:
            with directory(head, fd, create=True) as child:
                write_files(child, {name: data})
            continue
        f = os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        with os.fdopen(f, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(f)


def name_conflict(base, host, home):
    # Check only the exact competing command and skill names. Do not read
    # settings, enumerate other skills or treat a namespaced plugin as this skill.
    locations = [base]
    if base != home:
        for p in (base, *base.parents):
            if p == home or p == p.parent:
                break
            if p != base:
                locations.append(p)
            if (p / '.git').exists():
                break
        if home not in locations:
            locations.append(home)
    for location in locations:
        if host == 'claude':
            old = location / '.claude/commands/clauck.md'
            if os.path.lexists(old):
                return True
        elif os.path.lexists(location / '.codex/skills/clauck'):
            return True
        other = location / HOSTS[host] / 'skills/clauck'
        if location != base and os.path.lexists(other):
            if location == home and host == 'claude' and cache_only(other):
                continue
            return True
    return False


def cache_only(path):
    return (path.resolve() == path and path.is_dir() and
            {item.name for item in path.iterdir()} == {'marketplace'} and
            not (path / 'marketplace').is_symlink() and (path / 'marketplace').is_dir()
            and not (path / 'marketplace/index.json').is_symlink()
            and (path / 'marketplace/index.json').is_file()
            and not os.path.lexists(path / 'marketplace/SKILL.md'))


def setup(action, host, project=None):
    home = Path.home()
    base = home if project is None else project
    if (not base.is_absolute() or base.resolve(strict=True) != base or base == base.parent
            or not base.is_dir() or (project is not None and base.samefile(home))):
        raise ValueError('Use the absolute physical path of an existing project or choose --user')
    files = content()
    target = base / HOSTS[host] / 'skills' / NAME
    clash = name_conflict(base, host, home)
    if clash and not os.path.lexists(target):
        raise ValueError(CONFLICT)
    personal_claude = project is None and host == 'claude'
    if personal_claude and cache_only(target):
        raise ValueError('The scheduler cache owns this directory. Use a distinct project scope '
                         'with permission, or read the guide without installing.')
    install = action == 'install'
    with contextlib.ExitStack() as stack:
        root = stack.enter_context(directory(base))
        try:
            scope = stack.enter_context(directory(HOSTS[host], root, create=install))
            skills = stack.enter_context(directory('skills', scope, create=install))
        except FileNotFoundError:
            if install:
                raise
            skills = None
        if skills is not None and present(skills, NAME):
            with directory(NAME, skills) as found:
                verify(found, files, independent_cache=personal_claude)
            status = 'verified'
        elif clash:
            raise ValueError(CONFLICT)
        elif not install:
            if action == 'verify':
                raise ValueError('No installed guide here. Read the guide from the repository.')
            status = 'available'
        else:
            # Publish one verified directory. An interruption before the move
            # leaves only a private unadvertised staging folder outside skills/.
            temporary = '.clauck-setup-' + secrets.token_hex(12)
            os.mkdir(temporary, 0o700, dir_fd=scope)
            with directory(temporary, scope) as staging:
                write_files(staging, files)
                verify(staging, files)
                if name_conflict(base, host, home):
                    raise ValueError(CONFLICT)
                unique_move(temporary, scope, NAME, skills)
                if not os.path.samestat(os.fstat(staging), os.stat(
                        NAME, dir_fd=skills, follow_symlinks=False)):
                    raise ValueError(CONFLICT)
            status = 'installed'
        if status != 'available':
            if target.resolve(strict=True) != target:
                raise ValueError(CONFLICT)
            with directory(target) as actual:
                verify(actual, files, independent_cache=personal_claude)
    return dict(status=status, host=host, scope='project' if project is not None else 'user',
                file=str(target / 'SKILL.md'), release=json.loads(files['references/build.json']),
                manifest=hashlib.sha256(files['SHA256SUMS']).hexdigest(),
                otherScope=clash,
                separateCache=personal_claude and os.path.lexists(target / 'marketplace'),
                discovery=('Another command or scope uses this name. Confirm which copy the host loads.'
                           if clash else 'Confirm in the chosen host. A file check cannot confirm host discovery.'))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('action', nargs='?', choices=['inspect', 'install', 'verify'], default='inspect')
    parser.add_argument('--host', required=True, choices=tuple(HOSTS))
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument('--user', action='store_true', help='Your personal skill directory')
    scope.add_argument('--project', type=Path, help='Absolute directory for this project only')
    args = parser.parse_args()
    try:
        print(json.dumps(setup(args.action, args.host, args.project), indent=2))
    except (OSError, RuntimeError, ValueError, AttributeError) as error:
        parser.error(str(error) + ' No replacement attempted. Check this scope with verify before retrying.')


if __name__ == '__main__':
    main()
