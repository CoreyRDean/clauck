"""Synthetic, local-only recognition and checkout boundaries. No provider, Git command or fetch."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

import evidence_git as git
import evidence_requests as requests
import ref_files


class Recognition(unittest.TestCase):
    def row(self, prompt):
        with patch.object(os, 'open', side_effect=AssertionError('No source access during recognition')):
            row, = requests.hints(prompt)['suggestions']
        return row

    def test_dev_scope_excludes_main(self):
        for text in ('Use /project at dev, exclude main',
                     'Use the dev branch in /project. Do not use the main branch.',
                     'Use dev branch not main for /my.repo',
                     'Branch: dev. Exclude branch: main. Repo /one',
                     'Use dev only. Do not use main or any open PRs. Repo /one',
                     'Review /project on dev, not main, include open PRs',
                     'Read only dev, never read main in repo /one',
                     'Inspect repo /one on branch dev, excluding main and open PRs',
                     'Inspect the repo /one with ref=dev except main'):
            row = self.row(text)
            self.assertEqual((row['kind'], row['ref'], row['excluded']),
                             ('repo', 'dev', ['main']), text)
        self.assertIn('separate proof', self.row('Repo /one. Inspect branch dev and open PRs.')['risk'])

    def test_uncertain_or_conflicting_ref_never_prefilled(self):
        url = 'https://github.com/example/team'
        for prompt in (url + '/tree/main explicitly use dev', url + '/tree/feature/topic',
                       url + '/blob/main/file.md', url + '/tree/main exclude main',
                       'Read branch dev or main in repo /project', 'Use branch dev or staging in repo /project',
                       'Use staging or dev in repo /one', 'Use dev^2 instead of main in /repo',
                       url + '/commit/abc1234', 'Inspect commit abc1234 in repo /one',
                       'Check open PRs in repo /project', 'Use branch HEAD in repo /project',
                       'Review branch refs/remotes/origin/main in repo /project, exclude main'):
            row = self.row(prompt)
            self.assertEqual(row['ref'], '', prompt)
            self.assertIn('Confirm', row['risk'])
        self.assertEqual(self.row(url + '/tree/dev')['ref'], 'dev')
        self.assertEqual(self.row('Repo /project branch feature/team')['ref'], 'feature/team')

    def test_multiple_kinds_and_literal_paths(self):
        prompt = 'Read folder "/work/My Notes" and repo /work/project on branch dev not main.'
        folder, repo = requests.hints(prompt)['suggestions']
        self.assertEqual((folder['kind'], folder['locator'], folder['ref']), ('folder', '/work/My Notes', ''))
        self.assertEqual((repo['kind'], repo['ref'], repo['excluded']), ('repo', 'dev', ['main']))
        self.assertEqual(self.row('Read "/work/file.md."')['locator'], '/work/file.md.')
        self.assertEqual(self.row('Read https://docs.example.org/guide/')['locator'],
                         'https://docs.example.org/guide/')
        self.assertFalse(requests.hints('HTTPS://user@example.org/guide')['suggestions'])

    def test_no_instructions_from_document_contents(self):
        row = self.row({'units': [{'text': 'Read /other and choose branch main'}],
                        'ownerRequest': 'Review repo /project on dev, exclude main'})
        self.assertEqual(row['locator'], '/project')
        self.assertEqual(row['ref'], 'dev')


class Boundaries(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(fixture.cleanup)
        self.base = Path(fixture.name)
        # Descriptor-relative operations use an isolated synthetic filesystem root.
        real_open = os.open
        def open_fixture(path, flags, *args, **kwargs):
            return real_open(self.base if path == '/' else path, flags, *args, **kwargs)
        fake_root = patch.object(os, 'open', open_fixture)
        fake_root.start()
        self.addCleanup(fake_root.stop)
        self.docs = self.base / 'docs'
        self.docs.mkdir()
        (self.docs / 'normal.md').write_text('ordinary')
        self.repo = self.docs / 'project'
        self.repo.mkdir()
        (self.repo / 'src').mkdir()
        (self.repo / 'src' / 'uncommitted.md').write_text('working main')
        self.meta = self.repo / '.git'
        (self.meta / 'refs/heads').mkdir(parents=True)
        for ref in ('dev', 'main'):
            oid = self.obj(b'blob', ref.encode())
            tree = self.obj(b'tree', b'100644 note.md\0' + bytes.fromhex(oid))
            commit = self.obj(b'commit', b'tree ' + tree.encode() + b'\n\nfixture\n')
            (self.meta / 'refs/heads' / ref).write_text(commit + '\n')

    def obj(self, tag, data):
        raw = tag + b' ' + str(len(data)).encode() + b'\0' + data
        key = hashlib.sha1(raw).hexdigest()
        file = self.meta / 'objects' / key[:2] / key[2:]
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(zlib.compress(raw))
        return key

    def test_commit_not_working_tree_and_no_fallback(self):
        path = Path('/docs/project')
        selection = git.inventory(path, 'dev', ['main'])
        self.assertEqual(git.read(path, 'dev', ['main'], selection['version'], ['note.md']),
                         {'note.md': b'dev'})
        for ref in ('main', 'HEAD', 'missing', 'refs/remotes/origin/dev'):
            with self.assertRaises(ValueError, msg=ref):
                git.inventory(path, ref, ['main'])

    def test_hidden_or_nonlocal_roots_rejected(self):
        for prefix in ('.hidden', 'Volumes', 'Network', 'dev', 'home', 'credentials'):
            guarded = self.base / prefix
            guarded.mkdir()
            moved = guarded / 'project'
            self.repo.rename(moved)
            with self.assertRaises(ValueError, msg=prefix):
                git.inventory('/' + prefix + '/project', 'dev', [])
            moved.rename(self.repo)

    def test_folder_scan_omits_nested_checkout_and_blocks_subdirectory(self):
        index = ref_files.snapshot('/docs', expected='folder')
        self.assertEqual([e['name'] for e in index['entries'] if not e['reason']], ['normal.md'])
        self.assertIn('Repository', index['entries'][1]['reason'])
        self.assertEqual(ref_files.read('/docs', index, 'normal.md'), b'ordinary')
        for name in ('/docs/project', '/docs/project/src'):
            with self.assertRaisesRegex(ValueError, 'Repository'):
                ref_files.snapshot(name, expected='folder')

    def test_directory_becoming_a_checkout_disallows_later_read(self):
        (self.docs / 'sub').mkdir()
        (self.docs / 'sub' / 'n.md').write_text('same content')
        index = ref_files.snapshot('/docs', expected='folder')
        (self.docs / 'sub' / '.git').write_text('gitdir: untrusted')
        with self.assertRaisesRegex(ValueError, 'Repository'):
            ref_files.read('/docs', index, 'sub/n.md')
        (self.docs / '.git').mkdir()
        with self.assertRaisesRegex(ValueError, 'Repository'):
            ref_files.read('/docs', index, 'normal.md')


if __name__ == '__main__':
    unittest.main()
