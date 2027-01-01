"""Isolated local channel. No tests target the real installation or workspace."""
import json
import os
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest.mock import patch

import update_mac as u


def fake_exchange(staged, target, replacing):
    # Used only where the macOS system call is unavailable during tests.
    if replacing:
        target.rename(staged.parent / 'old')
    elif target.exists():
        raise FileExistsError()
    staged.rename(target)
    if replacing:
        (staged.parent / 'old').rename(staged)


class LocalChannel(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name).resolve()
        self.target = self.path / u.APP
        self.channel = u.Channel(self.path / 'channel', self.target, verify=lambda _: None,
                                 exchange=u.move if sys.platform == 'darwin' else fake_exchange)
        self.notes = 'Local editor improvements'

    def candidate(self, build):
        source = self.path / ('candidate-' + str(build))
        binary = source / 'Contents/MacOS/ClauckStudio'
        binary.parent.mkdir(parents=True)
        binary.write_text('offline placeholder ' + str(build))
        binary.chmod(0o755)
        info = dict(CFBundleIdentifier=u.BUNDLE, CFBundleExecutable=binary.name, CFBundlePackageType='APPL',
                    CFBundleVersion=str(build), CFBundleShortVersionString='0.1.' + str(build),
                    ClauckLocalUpdate=True)
        (source / 'Contents/Info.plist').write_bytes(plistlib.dumps(info))
        return source

    def stage(self, number):
        source = self.candidate(number)
        return self.channel.stage(source, self.notes, u.fingerprint(source))

    def install(self):
        item = self.stage(1)
        self.channel.apply('install', item['sha256'], None)
        return item

    def test_local_update_restart_and_backup_with_real_mac_swap(self):
        a = self.install()
        self.assertIsNone(self.channel.status()['update'])
        b = self.stage(2)
        self.assertEqual(self.channel.status()['update'], b)
        self.assertEqual(u.fingerprint(self.target), a['sha256'])
        self.channel.apply('update', b['sha256'], a['sha256'])
        self.assertEqual(self.channel.status(), dict(previous=a, current=b, update=None))
        self.assertEqual(u.fingerprint(self.target), b['sha256'])
        self.channel.apply('rollback', a['sha256'], b['sha256'])
        self.assertEqual(self.channel.status(), dict(previous=None, current=a, update=b))
        self.assertEqual(u.fingerprint(self.target), a['sha256'])

    def test_missing_rollback_has_a_distinct_check_failure(self):
        from io import StringIO
        old = self.install()
        current = self.stage(2)
        self.channel.apply('update', current['sha256'], old['sha256'])
        previous = self.channel.archive(old)
        backup = self.path / 'backup'
        previous.rename(backup)
        with self.assertRaises(u.MissingRollback):
            self.channel.status()
        with patch.object(u, 'Channel', return_value=self.channel), \
                patch.object(sys, 'argv', ['update_mac.py', 'check']), \
                patch.object(sys, 'stderr', StringIO()) as stderr, self.assertRaises(SystemExit) as failure:
            u.main()
        self.assertEqual(failure.exception.code, 3)
        self.assertIn('previous local build', stderr.getvalue())
        self.assertEqual(u.fingerprint(self.target), current['sha256'])
        previous.symlink_to(backup)
        with self.assertRaises(ValueError) as invalid:
            self.channel.status()
        self.assertNotIsInstance(invalid.exception, u.MissingRollback)
        previous.unlink()
        backup.rename(previous)
        self.assertEqual(self.channel.status()['previous'], old)

    def test_reject_existing_target_bad_pin_and_older_build(self):
        self.target.mkdir()
        item = self.stage(4)
        with self.assertRaises(ValueError):
            self.channel.apply('install', item['sha256'], None)
        self.assertEqual(list(self.target.iterdir()), [])
        with self.assertRaises(ValueError):
            self.stage(1)
        with self.assertRaises(ValueError):
            self.channel.stage(self.candidate(8), self.notes, '0'*64)
        self.target.rmdir()
        self.target.symlink_to(self.path/'missing')
        with self.assertRaises(ValueError):
            self.channel.apply('install', item['sha256'], None)

    def test_candidate_wrong_identity_permissions_and_links(self):
        src = self.candidate(3)
        path = src/'Contents/Info.plist'
        old = plistlib.loads(path.read_bytes())
        for k, v in [('ClauckLocalUpdate',False), ('CFBundleVersion','03'),
                     ('CFBundleIdentifier','other'), ('CFBundleShortVersionString','2.preview')]:
            path.write_bytes(plistlib.dumps(dict(old, **{k:v})))
            with self.assertRaises(ValueError):
                self.channel.stage(src,self.notes,u.fingerprint(src))
        path.write_bytes(plistlib.dumps(old))
        os.link(path,src/'extra')
        with self.assertRaises(ValueError):
            u.fingerprint(src)
        (src/'extra').unlink()
        (src/'extra').symlink_to(path)
        with self.assertRaises(ValueError):
            u.fingerprint(src)
        (src/'extra').unlink()
        path.chmod(0o666)
        with self.assertRaises(ValueError):
            u.fingerprint(src)

    def test_corrupt_staged_app_and_newer_offer_while_reading(self):
        a = self.install()
        b = self.stage(2)
        c = self.stage(3)
        with self.assertRaises(ValueError):
            self.channel.apply('update', b['sha256'], a['sha256'])
        with self.assertRaises(ValueError):
            self.channel.apply('update', c['sha256'], '0'*64)
        (self.channel.archive(c)/'Contents/MacOS/ClauckStudio').write_text('changed')
        with self.assertRaises(ValueError):
            self.channel.apply('update', c['sha256'], a['sha256'])
        self.assertEqual(u.fingerprint(self.target), a['sha256'])

    def test_crash_either_side_of_swap_is_reconciled_without_retry(self):
        a = self.install()
        b = self.stage(2)
        real = self.channel.exchange

        def interrupt(*args):
            real(*args)
            raise OSError('interrupted after exchange')

        with patch.object(self.channel,'exchange',side_effect=OSError('interrupted before exchange')):
            with self.assertRaises(OSError):
                self.channel.apply('update', b['sha256'], a['sha256'])
        self.assertEqual(self.channel.status()['current'], a)
        with patch.object(self.channel,'exchange',side_effect=interrupt):
            with self.assertRaises(OSError):
                self.channel.apply('update', b['sha256'], a['sha256'])
        self.assertEqual(self.channel.status(), dict(current=b,previous=a,update=None))
        self.assertEqual(self.channel.status()['current'], b)

    def test_session_starts_during_update_check_but_not_exchange(self):
        self.install()
        with self.channel.lock(), self.channel.session():
            with self.assertRaises(BlockingIOError):
                with self.channel.session(exclusive=True):
                    self.fail('A running helper must prevent installation')
        with self.channel.session(exclusive=True), self.channel.lock():
            with self.assertRaises(BlockingIOError):
                with self.channel.session():
                    self.fail('An exchange must prevent startup')

    def test_session_lease_blocks_exchange_and_detached_workers(self):
        a = self.install()
        b = self.stage(2)
        with self.channel.session(), self.channel.session():
            self.assertEqual(self.channel.status()['current'],a)
            with self.assertRaises(BlockingIOError):
                self.channel.apply('update', b['sha256'], a['sha256'])
        self.channel.apply('update', b['sha256'], a['sha256'])

    def test_readback_failure_restores_or_retains_recovery(self):
        item = self.stage(1)
        verify = self.channel.verify
        def fail_installed(path):
            if path == self.target:
                raise ValueError('test readback failure')
        with patch.object(self.channel,'verify',side_effect=fail_installed):
            with self.assertRaises(ValueError):
                self.channel.apply('install',item['sha256'],None)
        self.assertFalse(self.target.exists())
        self.channel.apply('install', item['sha256'], None)
        next_build = self.stage(2)
        def fail_candidate(path):
            if path == self.target and u.fingerprint(path) == next_build['sha256']:
                raise ValueError('test readback failure')
            verify(path)
        with patch.object(self.channel, 'verify', side_effect=fail_candidate):
            with self.assertRaises(ValueError):
                self.channel.apply('update',next_build['sha256'],item['sha256'])
        self.assertEqual(self.channel.status()['current'],item)
        self.assertEqual(u.fingerprint(self.target),item['sha256'])

    def test_invalid_receipts_and_signatures_hold(self):
        a = self.install()
        b = self.stage(2)
        with patch.object(self.channel, 'verify', side_effect=ValueError('invalid signature')):
            with self.assertRaises(ValueError):
                self.channel.apply('update', b['sha256'], a['sha256'])
        doc = json.loads(self.channel.manifest.read_bytes())
        doc['latest']['sha256'] = '../other'
        self.channel.manifest.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            self.channel.status()
        self.assertEqual(u.fingerprint(self.target), a['sha256'])


if __name__ == '__main__':
    unittest.main()
