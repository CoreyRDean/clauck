"""Isolated Studio trigger detection. No execution or persistent storage.

Rules are exact dictionaries with type and optional quiet_seconds (0..86400):
  file_changed: path to one regular file
  file_added: path to one directory, optional basename glob (default '*')
  process_starts: match containing an exact, case-sensitive process name
Quiet defaults to 30 seconds for additions and zero otherwise.

The first successful sample establishes a silent baseline. Missing, unsafe,
unsupported or oversized sources leave the checkpoint and pending burst
unchanged. An empty process list is available; None is unavailable.
Persist the returned JSON-compatible checkpoint privately per rule and
restore it on restart. Losing it resets the baseline and pending events.
A changed rule implicitly resets its baseline. Commit event IDs together
with checkpoints or deduplicate retries; delivery is not managed here.

Polling misses activity between samples, PID reuse and metadata-preserving
edits. Directory additions are by basename, not recursive. One event ID
represents a burst, including additions subsequently removed. Writes or
replacements observed on pending additions restart their quiet interval.
Older checkpoints without file metadata retain their original deadline.
Quiet time uses caller-supplied integer seconds and includes downtime.

File probes require POSIX descriptor-relative no-follow operations and
stay on the root filesystem device, conservatively excluding other mounts.
The host must ensure that filesystem is local and authorize each explicit
path before probing; device identity cannot establish locality or detect
same-device bind mounts. Filesystem observations are not atomic.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import stat
import subprocess
from typing import Optional

_LIMIT = 4096
_FIELDS = {'file_changed': {'path'}, 'file_added': {'path', 'glob'},
           'process_starts': {'match'}}


def _text(value, limit=255):
    return (type(value) is str and 0 < len(value) <= limit and
            bool(value.strip()) and '\x00' not in value and
            all(not 0xD800 <= ord(c) <= 0xDFFF for c in value))


def validate(rule: dict) -> None:
    """Check exact rule fields and values; availability is checked by probe."""
    if type(rule) is not dict or type(rule.get('type')) is not str:
        raise ValueError('expected a typed rule')
    kind = rule['type']
    if kind not in _FIELDS or rule.keys() - _FIELDS[kind] - {'type', 'quiet_seconds'}:
        raise ValueError('unsupported type or field')
    quiet = rule.get('quiet_seconds', 0)
    if type(quiet) is not int or not 0 <= quiet <= 86400:
        raise ValueError('invalid quiet_seconds')
    if kind == 'process_starts':
        name = rule.get('match')
        if not _text(name) or '/' in name:
            raise ValueError('expected an exact process name')
        return
    path = rule.get('path')
    if not _text(path, 4096) or not path.startswith('/'):
        raise ValueError('expected an absolute path')
    parts = path[1:].split('/')
    if len(parts) > 64 or any(p in ('', '.', '..') for p in parts):
        raise ValueError('expected a scoped canonical path')
    pattern = rule.get('glob', '*')
    if not _text(pattern) or '/' in pattern or pattern in ('.', '..'):
        raise ValueError('expected a basename glob')


def _metadata(info):
    return [info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def _files(rule):
    if (os.name != 'posix' or os.open not in os.supports_dir_fd or
            os.stat not in os.supports_dir_fd or os.stat not in os.supports_follow_symlinks or
            os.scandir not in os.supports_fd):
        return None
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parts = rule['path'][1:].split('/')
    changed = rule['type'] == 'file_changed'
    fd = os.open('/', flags)
    try:
        device = os.fstat(fd).st_dev
        for part in (parts[:-1] if changed else parts):
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            if os.fstat(fd).st_dev != device:
                return None
        if changed:
            info = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
            if info.st_dev != device or not stat.S_ISREG(info.st_mode):
                return None
            return _metadata(info)
        files = {}
        with os.scandir(fd) as entries:
            for index, entry in enumerate(entries):
                if index >= _LIMIT:
                    return None
                if not fnmatch.fnmatchcase(entry.name, rule.get('glob', '*')):
                    continue
                info = os.stat(entry.name, dir_fd=fd, follow_symlinks=False)
                if info.st_dev == device and stat.S_ISREG(info.st_mode):
                    entry.name.encode('utf-8')  # Check that the checkpoint can store the name.
                    files[entry.name] = _metadata(info)
        return files
    finally:
        os.close(fd)


def _processes(name, processes):
    if processes is None:
        return None
    if type(processes) is not list:
        raise ValueError('expected a process list')
    if len(processes) > _LIMIT:
        return None
    found = set()
    for pair in processes:
        if type(pair) not in (tuple, list) or len(pair) != 2:
            raise ValueError('expected name and pid pairs')
        label, pid = pair
        if not _text(label) or type(pid) is not int or not 0 < pid < 2**31:
            raise ValueError('invalid process sample')
        if label == name:
            found.add(pid)
    return sorted(found)


def _digest(value):
    data = json.dumps(value, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(data.encode('ascii')).hexdigest()


def probe(rule: dict, previous: Optional[dict], now: int, processes=None) -> tuple[Optional[dict], list[str]]:
    """Return checkpoint and stable burst IDs; each new matching PID is a start."""
    validate(rule)
    if type(now) is not int or now < 0 or (previous is not None and type(previous) is not dict):
        raise ValueError('invalid time or checkpoint')
    kind = rule['type']
    key = _digest(rule)
    try:
        current = _processes(rule['match'], processes) if kind == 'process_starts' else _files(rule)
    except (OSError, AttributeError, NotImplementedError, UnicodeError):
        return previous, []
    if current is None:
        return previous, []
    if kind == 'file_added':
        files = current
        current = sorted(files)
    state = {'rule': key, 'seen': current, 'pending': None, 'last': None, 'sequence': 0}
    if not previous or previous.get('rule') != key:
        return state, []
    old = previous['seen']
    pending, last, seq = previous['pending'], previous['last'], previous['sequence']
    if kind == 'file_added':
        # Only newly added files can prolong this burst. Do not let writes
        # to existing files starve it or create a new addition.
        added = files.keys() - set(old)
        tracked = previous.get('tracking', {})
        remaining = files.keys() & tracked.keys()
        changed = bool(added) or any(files[name] != tracked[name] for name in remaining)
        tracking = {name: files[name] for name in remaining | added}
    else:
        changed = current != old if kind == 'file_changed' else bool(set(current) - set(old))
    if changed:
        if pending is None:
            seq += 1
            pending = _digest([key, seq, now, current])
        last = now
    events = []
    quiet = rule.get('quiet_seconds', 30 if kind == 'file_added' else 0)
    if pending is not None and now - last >= quiet:
        events.append(pending)
        pending = last = None
    if kind == 'file_added' and pending is not None:
        state['tracking'] = tracking
    state.update(pending=pending, last=last, sequence=seq)
    return state, events


def process_sample():
    """Read executable names and PIDs only. Never invoke a user command."""
    try:
        data = subprocess.run(['/bin/ps', '-axww', '-o', 'pid=,comm='], check=True,
                              timeout=3, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              stdin=subprocess.DEVNULL, env={'LC_ALL': 'C'}).stdout
        result = []
        seen = set()
        for line in data.decode('utf-8').splitlines():
            pid, path = line.strip().split(None, 1)
            name = os.path.basename(path)
            if not pid.isdecimal() or not _text(name):
                return None
            pid = int(pid)
            if pid >= 2**31 or pid in seen:
                return None
            seen.add(pid)
            if pid > 0:
                result.append((name, pid))
                if len(result) > _LIMIT:
                    return None
        return result or None
    except (subprocess.SubprocessError, ValueError, OSError):
        return None
