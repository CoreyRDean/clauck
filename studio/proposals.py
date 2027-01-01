"""Private agent suggestions for human review.

A receipt identifies the exact suggestion. It proves neither the identity of
the author nor the current state of the decision. The caller checks the live
decision before submission and again on review. This store cannot dispatch it.
"""
import fcntl
import heapq
import os
from pathlib import Path
import re
import unicodedata

import drafts
import graph
import privacy
import retention

_LIMIT = 26_000  # Includes 4,000 note characters escaped as six JSON bytes each.
_ID = re.compile('[a-f0-9]{32}')
_RECEIPT = re.compile('[a-f0-9]{64}')


def _node(path):
    parts = path.split('/')
    if len(parts) > 8 or not graph.slug(parts[-1]):
        return False
    for part in parts[:-1]:
        name, sep, index = part.partition(':')
        if not graph.slug(name) or (sep and not re.fullmatch('[1-9][0-9]{0,2}', index)):
            return False
    return True


def _validate(record):
    graph.shape(record, 'format operation arguments', 'Agent proposal')
    graph.require(type(record['format']) is int and record['format'] == 1
                  and record['operation'] == 'action', 'Unknown proposal type.')
    args = record['arguments']
    graph.shape(args, 'id node token command note', 'Decision suggestion')
    graph.require(all(type(v) is str for v in args.values())
                  and _ID.fullmatch(args['id']) and _ID.fullmatch(args['token'])
                  and len(args['node']) <= 424 and _node(args['node'])
                  and args['command'] in ('approve', 'reject', 'revise', 'respond')
                  and len(args['note']) <= 4000 and args['note'].strip()
                  and all(c in '\n\t' or unicodedata.category(c) not in ('Cc', 'Cs')
                          for c in args['note']), 'Check the decision suggestion.')
    privacy.screen(args)


def _summary(receipt):
    return dict(receipt=receipt, operation='action', status='pending')


class Handoffs:
    def __init__(self, home):
        self.home = Path(home)
        self.folder = self.home / 'agent-handoffs'

    def submit(self, operation, arguments):
        """Deduplicate concurrent submissions, including a lost acknowledgement."""
        record = dict(format=1, operation=operation, arguments=arguments)
        _validate(record)
        raw = graph.encode(record)
        graph.require(len(raw) <= _LIMIT, 'The suggestion is too large.')
        receipt = graph.digest(record)
        drafts._directory(self.home)
        self.folder.mkdir(mode=0o700, exist_ok=True)
        drafts._directory(self.folder)
        fd = os.open(self.folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            path = self.folder / (receipt + '.json')
            if os.path.lexists(path):
                # Never replace an unreadable or conflicting record on retry.
                self.open(receipt)
            else:
                retention.atomic(path, raw)
        finally:
            os.close(fd)
        return _summary(receipt)

    def open(self, receipt):
        graph.require(type(receipt) is str and _RECEIPT.fullmatch(receipt),
                      'Check the proposal receipt.')
        drafts._directory(self.home)
        drafts._directory(self.folder)
        record, modified = drafts._read(self.folder / (receipt + '.json'), _LIMIT)
        graph.require(graph.digest(record) == receipt, 'The proposal changed on disk.')
        _validate(record)
        return dict(_summary(receipt), modified=modified, arguments=record['arguments'])

    def _recent(self, warnings):
        drafts._directory(self.home)
        try:
            drafts._directory(self.folder)
        except FileNotFoundError:
            return

        def paths():
            for path in self.folder.glob('*.json'):
                try:
                    yield path.lstat().st_mtime_ns, path.stem
                except OSError:
                    if not warnings:
                        warnings.append('Cannot inspect a proposal.')

        recent = heapq.nlargest(101, paths())
        if len(recent) > 100:
            warnings.append('Showing the 100 most recent proposals. Open older proposals by receipt.')
        for _, receipt in recent[:100]:
            try:
                yield self.open(receipt)
            except (OSError, ValueError, RecursionError, TypeError, OverflowError):
                warnings.append('Cannot verify a proposal.')

    def list(self):
        """List recent suggestions without exposing decision tokens or notes."""
        items, warnings = [], []
        for detail in self._recent(warnings):
            args = detail.pop('arguments')
            items.append(dict(detail, id=args['id'], node=args['node'], command=args['command']))
        return dict(items=items, warnings=warnings)

    def matching(self, id, node, token):
        """Skip invalid records. Let the caller report a folder error."""
        matches = []
        for detail in self._recent([]):
            args = detail['arguments']
            if (id, node, token) == (args['id'], args['node'], args['token']):
                matches.append(dict(command=args['command'], note=args['note'],
                                    receipt=detail['receipt']))
        return matches
