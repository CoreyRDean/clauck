"""Inspect an exported run in memory. Nothing is installed in a workspace."""
import base64
import io
import re
import struct
import zipfile

import engine
import graph
import inspection
import packet


# Base64 plus the digest must fit in the ordinary 4.1 MB request envelope.
MAX_BYTES = 3_000_000
MEMBERS = {'graph.json', 'journal.json', 'manifest.json'}


def _read(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        graph.require(len(entries) == len(MEMBERS) and set(archive.namelist()) == MEMBERS
                      and all(i.compress_type == zipfile.ZIP_STORED and i.compress_size == i.file_size
                              and not i.flag_bits for i in entries)
                      and sum(i.file_size for i in entries) <= len(raw), 'Unexpected evidence members')
    files = packet.verify(raw, packet.sha(raw))
    journal = graph.loads(files['journal.json'])
    graph.require(packet.evidence(journal) == raw, 'Mismatched journal')
    plan = engine._Plan(journal['graph'])
    nodes = [dict(key=key, kind=node['kind'], label=node['label']) for key, node in plan.nodes.items()]
    return dict(nodes=nodes, bundles=inspection.bundles(journal),
                journal=files['journal.json'].decode('utf-8'))


def inspect(data):
    """Distinguish checking a supplied digest from self-consistency alone."""
    graph.shape(data, 'data expected', 'Evidence request')
    expected, body = data['expected'], data['data']
    graph.require(type(expected) is str and (not expected or re.fullmatch('[a-f0-9]{64}', expected)),
                  'Enter the 64-character lowercase SHA-256 you kept separately.')
    graph.require(type(body) is str and 0 < len(body) <= 4 * (MAX_BYTES // 3),
                  'Choose a private evidence ZIP up to 3 MB. Use the offline verifier for larger files.')
    try:
        raw = base64.b64decode(body, validate=True)
        graph.require(base64.b64encode(raw).decode() == body, 'Noncanonical data')
    except ValueError:
        raise ValueError('Could not read the evidence file.') from None
    pin = packet.sha(raw)
    graph.require(not expected or expected == pin, 'The ZIP does not match the supplied SHA-256.')
    try:
        result = _read(raw)
    except (KeyError, TypeError, IndexError, AttributeError, ValueError, ArithmeticError,
            RecursionError, OSError, zipfile.BadZipFile, NotImplementedError, struct.error):
        # No diagnostics containing untrusted member names or sensitive material.
        raise ValueError('Cannot verify this file. Use the original Studio evidence ZIP for a completed '
                         'run. A graph, reviewed document bundle or incomplete journal cannot be replayed here.') from None
    return dict(result, sha256=pin, bytes=len(raw), matched=bool(expected))
