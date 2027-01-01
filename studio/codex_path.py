"""Find the pinned native Homebrew CLI without running it or searching PATH."""

import os
from pathlib import Path
import stat
import struct

VERSION = '0.180.0'
# Standard Homebrew prefixes and Mach-O CPU types, keyed by process architecture.
_NATIVE = {'arm64': ('/opt/homebrew', 0x0100000c),
           'x86_64': ('/usr/local', 0x01000007)}


class Held(RuntimeError):
    """Public reason for a hold before any account or provider request."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _inspect(path, directory):
    entry = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(entry.st_mode) or entry.st_uid not in (0, os.geteuid()):
        raise Held('cli_untrusted')
    # Homebrew can use admin-writable directories on macOS (admin GID 80).
    if entry.st_mode & stat.S_IWOTH or (entry.st_mode & stat.S_IWGRP and
                                        not (directory and entry.st_gid == 80)):
        raise Held('cli_untrusted')


def discover():
    """Return one absolute executable path. The app-server must still report VERSION."""
    host = os.uname()
    if host.sysname != 'Darwin' or host.machine not in _NATIVE:
        raise Held('cli_architecture')
    prefix, cpu = _NATIVE[host.machine]
    path = Path(prefix) / 'Caskroom' / 'codex' / VERSION / 'bin' / 'codex'
    try:
        for parent in reversed(path.parents):
            _inspect(parent, True)
        _inspect(path, False)
        if not os.access(path, os.X_OK):
            raise Held('unavailable')
        # Thin 64-bit Mach-O executable. A header check cannot establish publisher identity.
        with open(path, 'rb') as binary:
            header = binary.read(16)
        if len(header) != 16 or struct.unpack('<II4xI', header) != (0xfeedfacf, cpu, 2):
            raise Held('cli_architecture')
    except FileNotFoundError:
        raise Held('unavailable') from None
    except OSError:
        raise Held('cli_untrusted') from None
    return str(path)
