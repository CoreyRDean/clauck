"""All Git commands here build disposable fixtures. The reader never invokes Git."""
import hashlib
import zlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from evidence_git import inventory, read


class Checkout(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / 'local'
        self.repo.mkdir()
        self.meta = self.repo / '.git'
        self.env = dict(PATH='/usr/bin:/bin', HOME=str(self.base), TMPDIR=str(self.base),
                        GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null', GIT_TERMINAL_PROMPT='0',
                        GIT_AUTHOR_NAME='Test', GIT_AUTHOR_EMAIL='test@example.invalid',
                        GIT_COMMITTER_NAME='Test', GIT_COMMITTER_EMAIL='test@example.invalid',
                        GIT_ALLOW_PROTOCOL='')
        for folder in ('objects/pack', 'refs/heads', 'refs/remotes/origin', 'refs/tags'):
            (self.meta / folder).mkdir(parents=True)
        (self.meta / 'HEAD').write_text('ref: refs/heads/main\n')
        self.main = self.commit(b'main only')
        self.dev = self.commit(b'dev only\r\n')
        self.later = self.commit(b'new dev')
        for ref, commit in [('heads/dev', self.dev), ('heads/main', self.main),
                            ('remotes/origin/dev', self.later), ('tags/dev', self.main)]:
            (self.meta / 'refs' / ref).write_text(commit + '\n')
        (self.repo / 'readme.md').write_text('uncommitted main data')

    def git(self, *args, raw=b''):
        return subprocess.run(['/usr/bin/git', '-c', 'core.hooksPath=/dev/null', *args], input=raw,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
                              cwd=self.repo, env=self.env).stdout.strip().decode()

    def obj(self, kind, body):
        data = kind + b' ' + str(len(body)).encode() + b'\0' + body
        key = hashlib.sha1(data).hexdigest()
        target = self.meta / 'objects' / key[:2] / key[2:]
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(zlib.compress(data))
        return key

    def commit(self, raw):
        files = [('100644', 'readme.md', raw), ('100644', 'notes.md', b'text'),
                 ('100755', 'example.py', b'raise RuntimeError()'),
                 ('120000', 'outside.md', b'../../unselected.md'),
                 ('100644', 'image.bin', b'other'), ('100644', '.env', b'private'),
                 ('100644', 'credentials.json', b'private'), ('100644', 'binary.md', b'\0'),
                 ('100644', 'lfs.md', b'version https://git-lfs.github.com/spec/v1\n'),
                 ('100644', 'sensitive.md', b'password: fake_test_value')]
        rows = []
        for mode, name, value in sorted(files, key=lambda f: f[1]):
            oid = self.obj(b'blob', value)
            rows.append((mode + ' ' + name).encode() + b'\0' + bytes.fromhex(oid))
        tree = self.obj(b'tree', b''.join(rows))
        identity = b'Fixture <fixture@example.invalid> 1700000000 +0000\n'
        return self.obj(b'commit', b'tree ' + tree.encode() + b'\nauthor ' + identity
                        + b'committer ' + identity + b'\nfixture\n')

    def test_exact_and_changed_ref(self):
        old = inventory(self.repo, 'dev', ['main'])
        self.assertEqual(old['version'], self.dev)
        self.assertEqual(old['ref'], 'dev')
        self.assertEqual(inventory(self.repo, 'refs/heads/dev', [])['version'], self.dev)
        self.assertEqual(inventory(self.repo, 'refs/remotes/origin/dev', [])['version'], self.later)
        self.assertEqual(inventory(self.repo, self.dev, ['main'])['version'], self.dev)
        self.assertEqual(read(self.repo, 'dev', ['main'], self.dev, ['readme.md']),
                         {'readme.md': b'dev only\r\n'})
        self.assertIn('open pull requests are unverified', str(old['omissions']))
        self.assertNotIn(str(self.base), str(old))
        (self.meta / 'refs/heads/dev').write_text(self.later + '\n')
        with self.assertRaisesRegex(ValueError, 'changed'):
            read(self.repo, 'dev', ['main'], self.dev, ['readme.md'])
        self.assertEqual(inventory(self.repo, 'dev', [])['version'], self.later)

    def test_exact_ref_and_exclusions_no_fallback(self):
        (self.meta / 'refs/remotes/origin/main').write_text(self.main + '\n')
        for ref in ('main', 'refs/heads/main', 'refs/remotes/origin/main', self.main, 'HEAD',
                    'dev~1', 'dev..main', 'dev:readme.md', '-c', 'refs/tags/dev', 'dev^{}',
                    'open PRs', 'refs/pull/1/head', 'pr/47', 'DEV', 'origin/dev', 'refs/heads/../dev'):
            with self.assertRaises(ValueError, msg=ref):
                inventory(self.repo, ref, ['main'])
        with self.assertRaises(ValueError):
            inventory(self.repo, 'dev', [self.dev])
        (self.meta / 'refs/heads/dev').unlink()
        with self.assertRaises(ValueError):
            inventory(self.repo, 'dev', [])

    def test_plain_file_selection_and_no_configuration_or_writes(self):
        (self.meta / 'config').write_text('[include]\n path = /not/allowed\n[filter "fake"]\n'
                                          ' smudge = never-run\n[core]\n fsmonitor = never-run\n')
        def snapshot():
            return {p.relative_to(self.repo): (p.stat().st_mtime_ns, p.read_bytes())
                    for p in self.repo.rglob('*') if p.is_file()}
        before = snapshot()
        with patch.object(subprocess, 'Popen', side_effect=AssertionError('process forbidden')):
            info = inventory(self.repo, 'dev', [])
            self.assertEqual([e['name'] for e in info['entries']], ['example.py', 'notes.md', 'readme.md'])
            self.assertEqual(info['entries'][-1]['sha256'], hashlib.sha256(b'dev only\r\n').hexdigest())
            for bad in ('outside.md', 'sensitive.md', '.env', 'binary.md', 'lfs.md', 'credentials.json',
                        '../readme.md', '/readme.md', 'Readme.md', 'missing.md', 'image.bin', '.git/config'):
                with self.assertRaises(ValueError, msg=bad):
                    read(self.repo, 'dev', [], self.dev, [bad])
            with self.assertRaises(ValueError):
                read(self.repo, 'dev', [], self.dev, ['notes.md', 'notes.md'])
        self.assertEqual(before, snapshot())

    def test_packed_refs_and_delta_objects(self):
        data = b'many shared lines\n' * 1024
        versions = [self.commit(data + bytes([x])) for x in range(65, 68)]
        (self.meta / 'refs/heads/topic').mkdir()
        for i, commit in enumerate(versions):
            (self.meta / 'refs/heads/topic' / str(i)).write_text(commit + '\n')
        self.git('pack-refs', '--all')
        self.git('repack', '-adf')
        self.assertFalse((self.meta / 'refs/heads/dev').exists())
        self.assertEqual(inventory(self.repo, 'dev', ['main'])['version'], self.dev)
        for i, commit in enumerate(versions):
            self.assertEqual(read(self.repo, 'topic/%d' % i, [], commit, ['readme.md']),
                             {'readme.md': data + bytes([65 + i])})
        idx = next((self.meta / 'objects/pack').glob('*.idx'))
        idx.chmod(0o600)
        idx.write_bytes(b'corrupt')
        with self.assertRaises(ValueError):
            inventory(self.repo, 'dev', [])

    def test_redirects_and_corruption_fail_closed(self):
        link = self.base / 'pointer'
        link.symlink_to(self.repo)
        with self.assertRaises(ValueError):
            inventory(link, 'dev', [])
        obj = self.meta / 'objects' / self.dev[:2] / self.dev[2:]
        other = self.meta / 'objects' / self.main[:2] / self.main[2:]
        obj.unlink()
        obj.symlink_to(other)
        with self.assertRaises(ValueError):
            inventory(self.repo, 'dev', [])
        obj.unlink()
        obj.write_bytes(other.read_bytes())
        with self.assertRaises(ValueError):
            inventory(self.repo, 'dev', [])
        branch = self.meta / 'refs/heads/main'
        branch.unlink()
        branch.symlink_to(self.meta / 'refs/heads/dev')
        with self.assertRaises(ValueError):
            inventory(self.repo, 'main', [])
        self.meta.rename(self.repo / 'hidden')
        self.meta.write_text('gitdir: ' + str(self.repo / 'hidden'))
        with self.assertRaisesRegex(ValueError, 'primary checkout'):
            inventory(self.repo, 'main', [])


if __name__ == '__main__':
    unittest.main()
