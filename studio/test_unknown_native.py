"""Static native dialog contracts. No process, dialog or app inventory is used."""
import subprocess
import unittest
from unittest.mock import patch

import unknown_native as native


class UnknownNative(unittest.TestCase):
    def setUp(self):
        self.summary = dict(id='a'*32, seq=23, digest='b'*64, snapshotHash='c'*64, markerHash='d'*64)
        self.args = ['a'*12, '23', 'b'*12, 'c'*12, 'd'*12]
        self.reply = ('unknown|' + '|'.join(self.args) + '\n').encode('ascii')
        for obj, key, value in ((native.sys, 'platform', 'darwin'),
                                (native.subprocess, 'Popen', self.forbidden)):
            change = patch.object(obj, key, value)
            self.addCleanup(change.stop)
            change.start()
        change = patch.object(native.subprocess, 'run')
        self.addCleanup(change.stop)
        self.run = change.start()

    def forbidden(self, *args, **kwargs):
        self.fail('A real process must never run')

    def test_only_exact_native_reply(self):
        self.run.return_value = subprocess.CompletedProcess([], 0, self.reply, b'')
        self.assertIs(native.confirm(self.summary), True)
        self.run.assert_called_once_with(['/usr/bin/osascript', '-e', native._DIALOG, *self.args],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=125)
        script = native._DIALOG
        self.assertIn('default button "Cancel" cancel button "Cancel"', script)
        self.assertIn('giving up after 120', script)
        self.assertIn('org.clauck.studio.preview', script)
        self.assertEqual(script.count('my studioPID()'), 2)
        self.assertIn('is not firstPID', script)
        self.assertIn('is not 5', script)
        self.assertIn('is not "Record Unknown"', script)
        for phrase in ('permanently unknown', 'evidence stays intact', 'Replay stays blocked',
                       'All model requests stay on hold', 'no schedules', 'no credits',
                       'older Studio clients closed'):
            self.assertIn(phrase, script)
        self.assertFalse(native.confirm(dict(self.summary, seq=24)))
        self.assertFalse(native.confirm(dict(self.summary, markerHash='e'*64)))

    def test_no_dialog_on_bad_scope(self):
        for bad in (None, [], {}, dict(self.summary, title='Private'),
                    dict(self.summary, seq=True), dict(self.summary, seq=1.0),
                    dict(self.summary, seq=0), dict(self.summary, seq=-1)):
            self.assertIs(native.confirm(bad), False)
        for key in self.summary:
            incomplete = self.summary.copy()
            del incomplete[key]
            self.assertFalse(native.confirm(incomplete))
            for value in (None, False, '', '1', ['private'], 'F'*64,
                          'a'*31, 'c'*65, 'a'*31+'\n', 'x'*64, '0'*63+';'):
                self.assertFalse(native.confirm(dict(self.summary, **{key:value})))
        with patch.object(native.sys, 'platform', 'linux'):
            self.assertFalse(native.confirm(self.summary))
        self.run.assert_not_called()

    def test_dismissal_error_timeout_and_output_noise_fail_closed(self):
        for rc, out, err in [(1,self.reply,b''), (-15,self.reply,b''), (0,b'',b''),
                             (0,b'Cancel\n',b''), (0,b'Record Unknown\n',b''),
                             (0,self.reply[:-1],b''), (0,self.reply+b'\n',b''),
                             (0,b'extra'+self.reply,b''), (0,self.reply,b'warning')]:
            self.run.return_value = subprocess.CompletedProcess([], rc, out, err)
            self.assertIs(native.confirm(self.summary), False)
        for error in (OSError(), subprocess.TimeoutExpired('dialog', 125),
                      subprocess.CalledProcessError(1, 'dialog')):
            self.run.side_effect = error
            self.assertIs(native.confirm(self.summary), False)


class ManualDialog(unittest.TestCase):
    def test_bind_only_manual_reference_and_number(self):
        with patch.object(native.sys, 'platform','darwin'), patch.object(native.subprocess,'run') as start:
            params = dict(attempts=27, reference='a'*64)
            self.assertFalse(native.confirm_manual(dict(params,reference='x')))
            self.assertFalse(native.confirm_manual(dict(params,attempts=True)))
            self.assertFalse(native.confirm_manual(dict(params,id='wrong')))
            start.assert_not_called()
            start.return_value = subprocess.CompletedProcess([],0,b'manual|27|aaaaaaaaaaaa\n',b'')
            self.assertTrue(native.confirm_manual(params))
            self.assertEqual(start.call_args[0][0][-2:],['27','a'*12])
            self.assertNotIn('All model requests stay on hold',start.call_args[0][0][2])
            self.assertFalse(native.confirm_manual(dict(params,attempts=28)))
            start.side_effect = OSError()
            self.assertFalse(native.confirm_manual(params))
