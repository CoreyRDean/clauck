#!/usr/bin/python3 -I
"""Thin macOS entry point for a Studio-only installation.

Install with the name clauck or clauck-mcp. Code and commands come from
the app bundle. There is no automatic install, interpreter or older fallback.
"""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys

APP = Path('/Applications/Clauck Studio.app')


def verified(app):
    if not app.is_absolute() or app.resolve() != app or not app.is_dir():
        raise ValueError
    resources = app / 'Contents/Resources'
    budget, size = 1024, 128 * 1024 * 1024
    queue, files = [app], set()
    while queue:
        path = queue.pop()
        budget -= 1
        info = path.lstat()
        if budget < 0 or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise ValueError
        if stat.S_ISDIR(info.st_mode):
            queue.extend(path.iterdir())
            continue
        size -= info.st_size
        if size < 0 or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError
        if resources in path.parents:
            files.add(path.relative_to(resources).as_posix())
    subprocess.run(['/usr/bin/codesign', '--verify', '--strict', '--deep', str(app)],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   check=True, timeout=20)
    info = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
    if (not isinstance(info, dict) or info.get('CFBundleIdentifier') != 'org.clauck.studio.preview'
            or info.get('CFBundleExecutable') != 'ClauckStudio' or info.get('ClauckLocalUpdate') is not True
            or not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6}){2}', str(info.get('CFBundleShortVersionString')))
            or not re.fullmatch(r'[1-9][0-9]{0,8}', str(info.get('CFBundleVersion')))
            or int(info['CFBundleVersion']) < 14
            or not {'studio/cli.py', 'studio/mcp.py', 'studio/foreground_access.py'} <= files):
        raise ValueError
    files.difference_update({'SHA256SUMS', 'Studio.icns'})
    for line in (resources / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest, name = line.split('  ', 1)
        if name not in files or hashlib.sha256((resources / name).read_bytes()).hexdigest() != digest:
            raise ValueError
        files.remove(name)
    if files:
        raise ValueError
    return resources / 'studio', info


def command_source(app, channel):
    """Use the installed app, or an independently pinned command install.

    A staged update alone is never permission to execute it. A local operator
    can pin the command tools while the older window is still open. Both must
    match the reviewed manifests. A different installed app ends the pin.
    """
    installed, info = verified(app)
    receipt = channel / 'command-install.json'
    if os.path.lexists(receipt):
        meta = channel.lstat()
        if (channel.resolve() != channel or not stat.S_ISDIR(meta.st_mode)
                or meta.st_uid != os.getuid() or meta.st_mode & 0o077):
            raise ValueError
        with os.fdopen(os.open(receipt, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as src:
            meta = os.fstat(src.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_uid != os.getuid()
                    or meta.st_mode & 0o077 or meta.st_size > 2048):
                raise ValueError
            pin = json.loads(src.read(2049))
        if (type(pin) is not dict or set(pin) != {'window', 'commands', 'archive'}
                or not all(type(v) is str and re.fullmatch('[a-f0-9]{64}', v) for v in pin.values())):
            raise ValueError
        def manifest(studio):
            return hashlib.sha256((studio.parent / 'SHA256SUMS').read_bytes()).hexdigest()
        if manifest(installed) == pin['window']:
            selected, target = verified(channel / (pin['archive'] + '.app'))
            if (manifest(selected) != pin['commands'] or
                    int(target['CFBundleVersion']) <= int(info['CFBundleVersion'])):
                raise ValueError
            installed, info = selected, target
    if int(info['CFBundleVersion']) < 15 or not (installed / 'transfers.py').is_file():
        raise ValueError
    return installed, info


def arguments(name, args):
    if name == 'clauck-mcp':
        if args not in ([], ['studio']):
            raise ValueError('Use clauck-mcp without options.')
        return ['mcp']
    if args[:1] == ['studio']:
        return args[1:]
    if args:
        op, rest = args[0], args[1:]
        brief = [] if any(x in rest for x in ('--json', '--json-errors', '--next', '--summary')) else ['--summary']
        if op in ('list', 'jobs', 'ls'):
            return ['graph-list', *brief, *rest]
        if op in ('schedules', 'next'):
            return ['schedule-list', *brief, *rest]
        if op == 'imports':
            return ['transfer-list', *brief, *rest]
        if op == 'status':
            return ['provider', *brief, *rest]
        if op in ('fire', 'trigger', 'pause', 'resume', 'doctor', 'enable', 'disable', 'install',
                  'update', 'remove', 'uninstall', 'add', 'edit', 'delete', 'config', 'init'):
            raise ValueError('No action taken. Open the Cycle in Studio to review inputs and permissions. '
                             'Use clauck commands for supported operations.')
        if op in ('logs', 'history', 'inspect'):
            # Keep an explicit workspace on both the list and single-job paths.
            # Do not mistake the value of --home for a job name.
            options, job, home = [], None, False
            while rest:
                flag, rest = rest[0], rest[1:]
                if flag in ('--json', '--json-errors'):
                    options.append(flag)
                elif not home and (flag == '--home' or flag.startswith('--home=')):
                    if flag == '--home':
                        if not rest or rest[0].startswith('-'):
                            raise ValueError('Supply a directory after --home.')
                        folder, rest = rest[0], rest[1:]
                    else:
                        folder = flag.split('=', 1)[1]
                    if not folder:
                        raise ValueError('Supply a directory after --home.')
                    home = True
                    options.extend(['--home', folder])
                elif not flag.startswith('-') and job is None:
                    job = flag
                else:
                    raise ValueError('Use clauck logs [JOB] [--home DIR] [--json].')
            if job is None:
                return ['transfer-list', *brief, *options]
            return ['import-records', job, *options]
    return args


def main():
    try:
        args = arguments(Path(sys.argv[0]).name, sys.argv[1:])
    except ValueError as error:
        sys.exit(str(error))
    try:
        studio, info = command_source(APP, Path.home() / 'Library/Application Support/Clauck Studio Updates')
    except (OSError, ValueError, RuntimeError, plistlib.InvalidFileException, subprocess.SubprocessError):
        sys.exit('Could not verify the Studio tools. Finish installing Clauck Studio 0.1.14 or later. No job ran.')
    if args in (['version'], ['--version'], ['-V']):
        print('Clauck Studio {} (build {})'.format(info['CFBundleShortVersionString'], info['CFBundleVersion']))
        return
    python = '/usr/bin/python3'
    os.execv(python, [python, '-B', '-E', '-s', '-S', str(studio / 'cli.py'), *args])


if __name__ == '__main__':
    main()
