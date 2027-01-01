"""Offline contract tests for the Studio source archive."""
import hashlib
import io
from pathlib import Path, PurePosixPath, PureWindowsPath
import stat
import tempfile
import unittest
import zipfile

import package_mac


class PackagingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'source'
        self.root.mkdir()
        names = package_mac.FILES
        self.assertEqual(len(names), len({n.casefold() for n in names}))
        self.assertNotIn('SHA256SUMS', names)
        self.assertTrue({'Clauck.command', 'studio/package_mac.py', 'studio/app.py'} <= set(names))
        self.files = {}
        for name in names:
            path = PurePosixPath(name)
            self.assertEqual(str(path), name)
            self.assertFalse(path.is_absolute() or PureWindowsPath(name).drive)
            self.assertNotIn('\\', name)
            self.assertNotIn('..', path.parts)
            self.assertTrue(path.parts)
            self.assertFalse(any(c in name for c in '\r\n\0'))
            data = b'fixture\x00' + name.encode()
            self.write(name, data)
            self.files[name] = data

    def write(self, name, data):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def check_archive(self, blob):
        manifest = ''.join(hashlib.sha256(data).hexdigest() + '  ' + name + '\n'
                           for name, data in sorted(self.files.items()))
        expected = dict(self.files, SHA256SUMS=manifest.encode())
        prefix = 'Clauck Studio/'
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            self.assertEqual(archive.namelist(), [prefix + n for n in sorted(expected)])
            self.assertIsNone(archive.testzip())
            for name, data in expected.items():
                info = archive.getinfo(prefix + name)
                self.assertEqual(info.create_system, 3)
                mode = 0o755 if name == 'Clauck.command' else 0o644
                self.assertEqual(info.external_attr >> 16, stat.S_IFREG | mode)
                self.assertEqual(archive.read(info), data)

    def test_release_inventory_requires_deliberate_review(self):
        # A newly added runtime file must be reviewed explicitly. Never add it
        # to the public archive just because it is in the source directory.
        source = package_mac.ROOT / 'studio'
        required = {str(item.relative_to(package_mac.ROOT)) for item in source.rglob('*')
                    if item.is_file() and item.suffix in ('.py', '.js', '.css', '.html', '.swift')}
        self.assertFalse(required - set(package_mac.FILES), sorted(required - set(package_mac.FILES)))
        recovery = {'studio/' + name + '.py' for name in (
            'unknown_actions', 'unknown_store', 'unknown_native', 'unknown_snapshot', 'decision_contract',
            'one_use', 'test_one_use', 'test_unknown_actions', 'test_unknown_store', 'test_unknown_native',
            'test_unknown_snapshot', 'test_decision_contract',
            'recovery_evidence', 'recovery_preview', 'trial_state', 'test_quarantine_routes',
            'test_recovery_evidence', 'test_model_replay', 'test_nested_replay_cli',
            'test_schedule_provider_hold', 'test_workspace_allowance')}
        self.assertTrue(recovery <= set(package_mac.FILES))

    def test_exact_reproducible_archive(self):
        original = package_mac.build(self.root)
        self.check_archive(original)
        self.assertEqual(original, package_mac.build(self.root))
        marker = b'unrelated-private-run-marker'
        for name in ('runs/journal.json', '.state/results.json', 'studio/run.json',
                     'studio/web/run.log', 'studio/runs/evidence.json', 'SHA256SUMS'):
            self.assertNotIn(name, self.files)
            self.write(name, marker)
        (self.root.parent / 'journal.json').write_bytes(marker)
        self.assertEqual(original, package_mac.build(self.root))
        self.assertNotIn(marker, original)

    def test_modified_source_updates_manifest(self):
        original = package_mac.build(self.root)
        name = 'studio/app.py'
        self.files[name] = b'changed source\n'
        self.write(name, self.files[name])
        changed = package_mac.build(self.root)
        self.assertNotEqual(original, changed)
        self.check_archive(changed)
        self.assertEqual(changed, package_mac.build(self.root))

    def test_missing_or_nonregular_source(self):
        source = self.root / 'studio/app.py'
        source.unlink()
        with self.assertRaises(ValueError):
            package_mac.build(self.root)
        source.mkdir()
        with self.assertRaises(ValueError):
            package_mac.build(self.root)

    def check_symlink(self, name):
        source = self.root / name
        outside = self.root.parent / 'outside'
        source.rename(outside)
        try:
            source.symlink_to(outside, target_is_directory=outside.is_dir())
        except (OSError, NotImplementedError) as error:
            self.skipTest(str(error))
        with self.assertRaises(ValueError):
            package_mac.build(self.root)

    def test_guides_link_only_to_packaged_paths(self):
        import posixpath
        import re
        for name in package_mac.FILES:
            if not name.endswith('.md'):
                continue
            page = (package_mac.ROOT/name).read_text(encoding='utf-8')
            for ref in re.findall(r'\[[^]\n]*\]\(([^)\s]+)\)', page):
                target, _, anchor = ref.partition('#')
                if target.startswith('https://'):
                    continue
                with self.subTest(source=name, ref=ref):
                    path = posixpath.normpath(posixpath.join(posixpath.dirname(name), target)) if target else name
                    self.assertIn(path, package_mac.FILES)
                    if anchor:
                        doc = (package_mac.ROOT/path).read_text(encoding='utf-8')
                        headings = re.findall(r'^#+ (.*)$',doc,re.M)
                        self.assertIn(anchor, {re.sub(r'[^\w -]','',h.lower()).replace(' ','-') for h in headings})

    def test_documented_node_examples(self):
        import graph
        import re
        doc = (Path(__file__).parent / 'NODES.md').read_text(encoding='utf-8')
        _, program, expr, data, docs = [graph.loads(s) for s in
                               re.findall(r'\x60\x60\x60json\n(.*?)\n\x60\x60\x60', doc, re.S)]

        import local_script
        local_script.validate(dict(kind='program', out='text', config=program),
                              dict(heading='text', body='text'))
        self.assertEqual((program['stdin'], program['argv']), ('body', ['heading']))

        def execute(config, values, out='object'):
            return graph.compute(dict(kind='script', out=out, config=config), values)

        self.assertEqual(execute(expr, {'title':' Hike '}, 'text'), 'HIKE')
        analysis = execute({'op':'dependencies','arg':'tasks'}, {'plan':data})
        self.assertEqual(analysis['lowerBound'], 2)
        docs = execute(docs, {'draft':{'title':'Draft', 'details':[1,2]}})
        self.assertEqual(docs['documents']['Title.md'], 'Draft')

    def test_file_symlink(self):
        self.check_symlink('studio/app.py')

    def test_directory_symlink(self):
        self.check_symlink('studio')


if __name__ == '__main__':
    unittest.main()
