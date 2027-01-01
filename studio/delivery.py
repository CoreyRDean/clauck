"""Local ZIP delivery with a separate occurrence journal and file readback."""
import os
from pathlib import Path
import re
import stat
import time

import engine
import graph
import packet
import retention
import privacy


def private_dir(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    graph.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and
                  not info.st_mode & 0o077, 'Expected a private export folder')


def identifier(value):
    graph.require(type(value) is str and re.fullmatch('[a-f0-9]{32}', value),
                  'Invalid occurrence or run')


def target(value):
    graph.require(type(value) is str and re.fullmatch('[a-z][a-z0-9_-]{0,30}', value),
                  'Invalid local copy name')


class Delivery:
    """One directory per explicit request. No general file or network access."""
    def __init__(self, root):
        self.root = Path(root)
        private_dir(self.root)

    def paths(self, key):
        identifier(key)
        folder = self.root / key
        return folder, folder / 'receipt.json'

    @staticmethod
    def _check(run, raw):
        graph.require(type(raw) is bytes and len(raw) == run['bytes'] and
                      packet.sha(raw) == run['sha256'], 'Payload changed')

    @staticmethod
    def _record(receipt, name, status):
        receipt['copies'][name] = status
        receipt['events'].append(dict(target=name, time=time.time(), status=status))

    @staticmethod
    def _request(receipt):
        return graph.digest([receipt['occurrence'], receipt['run'], receipt['sha256'],
                             receipt['bytes'], sorted(receipt['copies'])])

    def _checkpoint(self, path, receipt, *, new=False):
        lock = self.root / (receipt['occurrence'] + '.lock')
        retention.commit(lock, self._request(receipt), graph.digest(receipt),
                         lambda: engine._save(path, receipt), new=new)

    def intent(self, key, run_id, raw, targets):
        """Freeze recipients and bytes. A missing ledger is never recreated."""
        folder, path = self.paths(key)
        identifier(run_id)
        graph.require(type(targets) is list and 1 <= len(targets) <= 8, 'Choose up to eight copies')
        for name in targets:
            target(name)
        graph.require(len(set(targets)) == len(targets), 'Duplicate local copy')
        contents = packet.verify(raw, packet.sha(raw))
        privacy.screen({name:data.decode("utf-8") for name, data in contents.items()})
        with engine._lock(self.root / (key + '.lock')):
            if os.path.lexists(folder):
                receipt = self._read(key)
                self._check(receipt, raw)
                graph.require(receipt['run'] == run_id and set(receipt['copies']) == set(targets),
                              'Changed request or destination')
                return receipt
            retention.unused(self.root / (key + '.lock'))
            folder.mkdir(mode=0o700)
            receipt = dict(format=1, occurrence=key, run=run_id, sha256=packet.sha(raw),
                           bytes=len(raw), copies={}, events=[])
            for name in targets:
                self._record(receipt, name, 'intended')
            self._checkpoint(path, receipt, new=True)
            return receipt

    def _read(self, key):
        folder, path = self.paths(key)
        graph.require(folder.is_dir(), 'Unknown request. Do not retry automatically')
        private_dir(folder)
        graph.require(path.is_file() and not path.is_symlink(), 'Missing delivery ledger. Reconcile manually')
        receipt = graph.loads(path.read_bytes())
        graph.require(receipt.pop('checksum', None) == graph.digest(receipt)
                      and receipt['occurrence'] == key and type(receipt['format']) is int
                      and receipt['format'] == 1, 'Invalid delivery receipt')
        identifier(receipt['run'])
        allowed = {
            None: ('intended',), 'intended': ('attempted','cancelled'),
            'attempted': ('written','verified','uncertain'),
            'written': ('verified','uncertain'), 'verified': ('uncertain',),
            'uncertain': ('verified',), 'cancelled': (),
        }
        seen = {}
        for event in receipt['events']:
            name = event['target']
            target(name)
            status = event['status']
            graph.require(status in allowed[seen.get(name)], 'Conflicting delivery events')
            seen[name] = status
        graph.require(seen and receipt['copies'] == seen and type(receipt['bytes']) is int and
                      receipt['bytes'] > 0 and re.fullmatch('[0-9a-f]{64}', receipt['sha256']),
                      'Incomplete delivery receipt')
        retention.verify(self.root / (key + '.lock'), self._request(receipt), graph.digest(receipt))
        return receipt

    def inspect(self, key):
        """Return historical evidence. Call reconcile for current file verification."""
        identifier(key)
        with engine._lock(self.root / (key + '.lock')):
            return self._read(key)

    def cancel(self, key, name):
        folder, path = self.paths(key)
        target(name)
        with engine._lock(self.root / (key + '.lock')):
            receipt = self._read(key)
            graph.require(receipt['copies'].get(name) == 'intended', 'Already attempted. Reconcile instead')
            self._record(receipt, name, 'cancelled')
            self._checkpoint(path, receipt)
            return receipt

    @staticmethod
    def _write(path, raw):
        with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'wb') as out:
            if out.write(raw) != len(raw):
                raise OSError('Short write')
            out.flush()
            os.fsync(out.fileno())

    def _verify(self, path, receipt, name):
        dest = path.parent / (name + '.zip')
        try:
            with os.fdopen(os.open(dest, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as handle:
                info = os.fstat(handle.fileno())
                graph.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                              and info.st_nlink == 1 and not info.st_mode & 0o077, 'Unsafe copy')
                raw = handle.read(receipt['bytes'] + 1)
                graph.require(os.path.samestat(info, dest.lstat()), 'Changed copy')
            self._check(receipt, raw)
            packet.verify(raw, receipt['sha256'])
            status = 'verified'
        except (OSError, ValueError):
            status = 'uncertain'
        if status != receipt['copies'][name]:
            self._record(receipt, name, status)
            self._checkpoint(path, receipt)
        return receipt

    def reconcile(self, key, name):
        """Explicit readback only. Absence is never authorization to dispatch."""
        folder, path = self.paths(key)
        target(name)
        with engine._lock(self.root / (key + '.lock')):
            receipt = self._read(key)
            graph.require(receipt['copies'].get(name) in ('attempted','written','verified','uncertain'),
                          'No attempted delivery to reconcile')
            return self._verify(path, receipt, name)

    def deliver(self, key, name, run_id, raw, allowed):
        folder, path = self.paths(key)
        target(name)
        identifier(run_id)
        graph.require(allowed is True, 'Confirm private delivery')
        with engine._lock(self.root / (key + '.lock')):
            receipt = self._read(key)
            graph.require(receipt['run'] == run_id and name in receipt['copies'], 'Changed run or target')
            self._check(receipt, raw)
            status = receipt['copies'][name]
            if status == 'verified':
                return self._verify(path, receipt, name)
            graph.require(status == 'intended', 'Reconcile this copy before any further action')
            dest = folder / (name + '.zip')
            graph.require(not os.path.lexists(dest), 'Destination already in use')
            self._record(receipt, name, 'attempted')
            self._checkpoint(path, receipt)
            try:
                self._write(dest, raw)
            except OSError:
                self._record(receipt, name, 'uncertain')
                self._checkpoint(path, receipt)
                return receipt
            self._record(receipt, name, 'written')
            self._checkpoint(path, receipt)
            return self._verify(path, receipt, name)
