"""Point-in-time warning for the installed Mac review, never a grant or a lock.

Inspect same-user executable names, known launcher labels and likely script
hosts. Discard command lines locally. Never return process text to the web view.
Custom launchers, later starts and clients using another entry point can escape
this snapshot. A person must still confirm the shutdown separately.
"""
import os
import re
import subprocess
import sys
import time

_APP = '/Applications/Clauck Studio.app/Contents/MacOS/ClauckStudio'
_HOST = re.compile(r'(?:pythonw?(?:\d+(?:\.\d+)*)?|[bz]?sh|bash|dash|ksh)', re.I)
_CLIENT = re.compile(r'clauck(?:-mcp|-studio|\.command)?', re.I)
_SCRIPT = re.compile(
    r'(?:^|[/\s])(?:studio/(?:app|cli|mcp|schedules)\.py|'
    r'\.clauck/(?:scheduler\.py|dag-runner\.py|run-job\.sh|trigger-job\.sh)|'
    r'clauck(?:-mcp|-studio|\.command)?|clauck/lib/(?:scheduler\.py|dag-runner\.py|run-job\.sh))'
    r'(?=$|[\s"\'])', re.I)
_SCHEDULE = re.compile(r'(?:^|[.-])(?:claude-scheduler|codex-scheduler|clauck)(?:$|[.-])', re.I)
_FIELDS = {'apps', 'workers', 'schedulers', 'complete'}


def unavailable():
    return dict(apps=0, workers=0, schedulers=0, complete=False)


def clear(report):
    return (type(report) is dict and report.keys() == _FIELDS and report['complete'] is True
            and all(type(report[k]) is int and report[k] == 0 for k in _FIELDS - {'complete'}))


def _read(deadline, *args):
    left = deadline - time.monotonic()
    if left <= 0:
        raise ValueError
    result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=left,
                            env={'LC_ALL': 'C', 'PATH': '/bin:/usr/bin'})
    if result.returncode or result.stderr or not 0 < len(result.stdout) <= 2 * 1024 * 1024:
        raise ValueError
    return result.stdout.decode('utf-8', 'replace').splitlines()


def _snapshot(read, uid, parent, backend):
    report = unavailable()
    apps, workers, candidates = set(), set(), set()
    found = paired = False
    for line in read('/bin/ps', '-ww', '-U', str(uid), '-o', 'pid=,ppid=,comm='):
        pid, ppid, path = line.strip().split(None, 2)
        pid, ppid = int(pid), int(ppid)
        if pid == parent:
            if path != _APP:
                raise ValueError
            found = True
        elif pid == backend:
            if ppid != parent:
                raise ValueError
            paired = True
        elif path.endswith('/Contents/MacOS/ClauckStudio') or path == 'ClauckStudio':
            apps.add(pid)
        elif _CLIENT.fullmatch(os.path.basename(path)):
            workers.add(pid)
        elif _HOST.fullmatch(os.path.basename(path)):
            candidates.add(pid)
    if not found or not paired or len(candidates) > 512:
        raise ValueError

    jobs = read('/bin/launchctl', 'list')
    if not jobs or jobs[0].split() != ['PID', 'Status', 'Label']:
        raise ValueError
    for line in jobs[1:]:
        pid, _, label = line.split(None, 2)
        if label.startswith('application.org.clauck.studio.preview.'):
            if pid.isdecimal() and int(pid) != parent:
                apps.add(int(pid))
            elif not pid.isdecimal():
                raise ValueError
        elif _SCHEDULE.search(label):
            # A loaded interval job can restart even when its PID column is "-".
            report['schedulers'] += 1

    if candidates:
        subset = ','.join(map(str, sorted(candidates)))
        for line in read('/bin/ps', '-ww', '-p', subset, '-o', 'pid=,args='):
            pid, cmd = line.strip().split(None, 1)
            pid = int(pid)
            if pid not in candidates:
                raise ValueError
            candidates.remove(pid)
            if _SCRIPT.search(cmd):
                workers.add(pid)
    return dict(report, apps=len(apps), workers=len(workers), complete=not candidates)


def inspect():
    if sys.platform != 'darwin':
        return unavailable()
    deadline = time.monotonic() + 3
    try:
        return _snapshot(lambda *a: _read(deadline, *a), os.getuid(), os.getppid(), os.getpid())
    except (OSError, ValueError, subprocess.SubprocessError):
        return unavailable()
