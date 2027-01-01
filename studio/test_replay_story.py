"""Offline exhibit notice, from two local checks to a private evidence replay."""
import base64
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import archive_reader
import engine
import examples
import graph
import inspection
import packet


def exhibit_notice():
    n = examples.node
    docs = graph.encode(dict(version=1, documents={'Notice.txt': '/checked'})).decode()
    return examples.cycle('Exhibit notice', [
        n('title', 'Exhibit title', 'input', 0),
        n('trim', 'Trim title', 'script', 1, op='trim', arg=''),
        n('required', 'Require title', 'check', 2, op='nonempty', arg=''),
        n('notice', 'Make notice', 'script', 3, op='template', arg='Gallery A · {required}'),
        n('checked', 'Check location', 'check', 4, op='contains', arg='Gallery A'),
        n('planning', 'Planning notes', 'input', 4, 410),
        n('archive', 'Prepare notice', 'script', 5, out='object', op='documents', arg=docs),
        n('gate', 'Review notice', 'human', 6, out='object', prompt='Check the location.', expiresAfter=60)
    ], [('title','trim'), ('trim','required'), ('required','notice'), ('notice','checked'),
        ('checked','archive'),
        ('planning','archive'), ('archive','gate')])


class ReplayStory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.service = engine.Engine(self.root / 'runs', None)

    def complete(self, title):
        inputs = {'title': title, 'planning': 'Internal seating plan'}
        rid = self.service.create(exhibit_notice(), inputs, [])
        waiting = self.service.advance(rid)
        gate = waiting['states']['gate']
        old = gate['token']
        preview = inspection.decision(waiting, 'gate', old, 'archive')
        with patch('engine.time.time', return_value=gate['expiresAt'] + 1):
            with self.assertRaisesRegex(ValueError, 'expired'):
                self.service.action(rid, 'approve', 'gate', old)
            self.assertEqual(waiting, self.service.peek(rid))
            fresh = self.service.action(rid, 'refresh', 'gate', old)
            with self.assertRaisesRegex(ValueError, 'stale'):
                self.service.action(rid, 'approve', 'gate', old)
            self.assertEqual(fresh, self.service.peek(rid))
            token = fresh['states']['gate']['token']
            self.assertEqual(preview, inspection.decision(fresh, 'gate', token, 'archive'))
            self.service.action(rid, 'approve', 'gate', token, 'Internal rehearsal note')
            done = self.service.advance(rid)
        self.assertEqual(done['status'], 'completed')
        return done

    def test_selected_notice_and_private_journal_round_trip(self):
        archives = []
        for title in ('  Paint & Clay  ', 'Glass'):
            run = self.complete(title)
            notice = 'Gallery A · ' + title.strip()
            self.assertEqual(run['states']['required']['output'], title.strip())
            self.assertEqual(run['states']['checked']['output'], notice)
            receipt, = inspection.bundles(run)
            selected = base64.b64decode(inspection.bundles(run, receipt)['data'])
            docs = packet.verify(selected, receipt['sha256'])
            self.assertEqual(set(docs), {'Notice.txt', 'START-HERE.md'})
            self.assertEqual(docs['Notice.txt'], notice.encode())
            self.assertNotIn(b'Internal seating plan', selected)
            self.assertNotIn(b'Internal rehearsal note', selected)

            raw = packet.evidence(run)
            self.assertIn(b'Internal seating plan', raw)
            self.assertIn(b'Internal rehearsal note', raw)
            report = archive_reader.inspect(dict(data=base64.b64encode(raw).decode(), expected=packet.sha(raw)))
            replay = graph.loads(report['journal'])
            self.assertEqual(replay, run)
            self.assertEqual(packet.evidence(replay), raw)
            bundle, = report['bundles']
            self.assertEqual(bundle['sha256'], receipt['sha256'])
            self.assertEqual(bundle['documents']['Notice.txt'], notice)
            archives.append((raw, receipt['sha256']))
        self.assertNotEqual(archives[0][1], archives[1][1])
        with self.assertRaisesRegex(ValueError, 'does not match'):
            archive_reader.inspect(dict(data=base64.b64encode(archives[1][0]).decode(),
                                        expected=packet.sha(archives[0][0])))

    def verify_offline(self, raw):
        path = self.root / 'evidence.zip'
        path.write_bytes(raw)
        return subprocess.run([sys.executable, '-B', Path(packet.__file__), path, '--verify', packet.sha(raw)],
                              capture_output=True, text=True)

    def test_offline_verifier_requires_the_journal_even_with_a_matching_digest(self):
        run = self.complete('Glass')
        raw = packet.evidence(run)
        result = self.verify_offline(raw)
        self.assertEqual(result.returncode, 0, result.stderr)
        files = packet.verify(raw, packet.sha(raw))
        run['states']['checked']['output'] = 'Gallery B · Glass'
        files['journal.json'] = graph.encode(run)
        self.assertNotEqual(self.verify_offline(packet.packet(files)).returncode, 0)
        del files['journal.json']
        result = self.verify_offline(packet.packet(files))
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('journal.json', result.stderr)
