"""Synthetic Homebrew layouts only. No CLI or account access."""

import os
import stat
import struct
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import mock_open, patch

import codex_path


class Discovery(unittest.TestCase):
    def setUp(self):
        self.machine = 'x86_64'
        self.binary = Path('/usr/local/Caskroom/codex/0.180.0/bin/codex')
        self.files = {}
        self.header = struct.pack('<IIII', 0xfeedfacf, 0x01000007, 3, 2)
        self.install()

        def metadata(path):
            if path not in self.files:
                raise FileNotFoundError(str(path))
            return self.files[path]

        self.opener = mock_open(read_data=self.header)
        for mock in (patch.object(os, 'uname', side_effect=lambda: SimpleNamespace(
                         sysname='Darwin', machine=self.machine)),
                     patch.object(os, 'geteuid', return_value=501),
                     patch.object(Path, 'lstat', autospec=True, side_effect=metadata),
                     patch.object(os, 'access', return_value=True),
                     patch('builtins.open', self.opener),
                     patch('subprocess.Popen', side_effect=AssertionError)):
            mock.start()
            self.addCleanup(mock.stop)

    def install(self):
        self.files[self.binary] = SimpleNamespace(st_uid=501, st_gid=20,
                                                st_mode=stat.S_IFREG | 0o755)
        for parent in self.binary.parents:
            self.files[parent] = SimpleNamespace(st_uid=0, st_gid=0, st_mode=stat.S_IFDIR | 0o755)

    def held(self, reason):
        with self.assertRaises(codex_path.Held) as caught:
            codex_path.discover()
        self.assertEqual(caught.exception.code, reason)
        self.assertEqual(str(caught.exception), reason)

    def test_intel_with_both_prefixes_and_hostile_environment(self):
        intel = self.binary
        self.binary = Path('/opt/homebrew/Caskroom/codex/0.180.0/bin/codex')
        self.install()
        with patch.dict(os.environ, PATH='/tmp', CODEX_BIN='/tmp/codex', HOMEBREW_PREFIX='/tmp'):
            self.assertEqual(codex_path.discover(), str(intel))
        self.opener.assert_called_once_with(intel, 'rb')

    def test_admin_writable_directories_only(self):
        for entry in self.files.values():
            entry.st_gid = 80
            if stat.S_ISDIR(entry.st_mode):
                entry.st_mode |= stat.S_IWGRP
        self.assertEqual(codex_path.discover(), str(self.binary))
        self.files[self.binary].st_mode |= stat.S_IWGRP
        self.held('cli_untrusted')

    def test_arm(self):
        self.machine = 'arm64'
        self.binary = Path('/opt/homebrew/Caskroom/codex/0.180.0/bin/codex')
        self.install()
        with patch('builtins.open', mock_open(read_data=struct.pack('<IIII', 0xfeedfacf, 0x0100000c, 0, 2))):
            self.assertEqual(codex_path.discover(), str(self.binary))

    def test_no_wrong_prefix_or_version_fallback(self):
        self.machine = 'arm64'
        self.binary = Path('/opt/homebrew/Caskroom/codex/0.181.0/bin/codex')
        self.install()
        self.held('unavailable')
        self.opener.assert_not_called()

    def test_unknown_platform(self):
        self.machine = 'unknown'
        self.held('cli_architecture')
        with patch.object(os, 'uname', return_value=SimpleNamespace(sysname='Linux', machine='x86_64')):
            self.held('cli_architecture')
        self.opener.assert_not_called()

    def test_symlink_or_unsafe_owner_or_writable_path(self):
        for path in (self.binary, *self.binary.parents):
            for uid, mode in ((501, stat.S_IFLNK | 0o755), (502, self.files[path].st_mode),
                              (501, self.files[path].st_mode | 0o002),
                              (501, self.files[path].st_mode | 0o020)):
                with self.subTest(path=path, uid=uid, mode=mode):
                    with patch.dict(self.files, {path: SimpleNamespace(st_uid=uid, st_gid=20, st_mode=mode)}):
                        self.held('cli_untrusted')
        self.opener.assert_not_called()

    def test_no_execution_permission_or_inspection(self):
        with patch.object(os, 'access', return_value=False):
            self.held('unavailable')
        with patch.object(Path, 'lstat', side_effect=PermissionError('/private')):
            self.held('cli_untrusted')
        self.opener.assert_not_called()

    def test_wrong_architecture_wrapper_or_library(self):
        for header in (b'', b'#!/bin/sh\nexit 1', struct.pack('<IIII', 0xfeedfacf, 0x0100000c, 0, 2),
                       struct.pack('<IIII', 0xfeedfacf, 0x01000007, 3, 6)):
            with patch('builtins.open', mock_open(read_data=header)):
                self.held('cli_architecture')
