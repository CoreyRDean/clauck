"""Read-only comparison. No scheduler, launch services or inference."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import graph
import legacy
import shadow


def job(name, fields=''):
    return ('---\nname: '+name+'\n'+fields+'---\nKeep exactly.\r\n').encode()


def fixture():
    return dict(source=job('source','custom: $(do-not-execute)\n'),
                left=job('left','producers:\n  - {name: source, timeout_seconds: 45}\n'),
                right=job('right','producers:\n  - {name: source, timeout_seconds: 90}\n'),
                report=job('report','producers:\n  - right\n  - left\ncron: "0 1 * * *"\n'
                    'external_triggers:\n  - {type: command_succeeds, run: inert}\n'))


class Comparison(unittest.TestCase):
    def test_closure_and_bytes(self):
        jobs = fixture()
        a = shadow.analyze('report',jobs)
        self.assertEqual(a['layers'],[['source'],['left','right'],['report']])
        self.assertEqual(a['timeouts'],{'source':90,'left':600,'right':600})
        self.assertEqual(len(a['diagnostics']['unsupported_triggers']['report']),2)
        self.assertIn('source',a['diagnostics']['unsupported_fields'])
        self.assertTrue(a['disabled'])
        self.assertEqual(jobs,{k:legacy.restore(v) for k,v in a['records'].items()})
        pin = graph.digest(a)
        self.assertEqual(shadow.verify(graph.encode(a),pin),a)
        a['edges'].pop()
        for digest in (pin,graph.digest(a)):
            with self.assertRaises(ValueError):
                shadow.verify(graph.encode(a),digest)

    def test_no_partial_or_ambiguous_import(self):
        for invalid in ('  - hidden','  - report','  - left\n  - left','  - right\n - left',
                        '  - left\nproducers:\n  - right','  - {name: left, timeout_seconds: -1}',
                        '  - $(source)', '  - {name: left, extra: a}', '  - left'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                shadow.analyze('report',dict(fixture(),report=job('report','producers:\n'+invalid+'\n')))
        with self.assertRaises(ValueError):
            shadow.analyze('report',dict(fixture(),left=job('renamed')))

    def test_cli_archive_is_exclusive_private_and_reopens(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for key,data in fixture().items():
                (root/(key+'.md')).write_bytes(data)
            output = root/'disabled.json'
            tool = [sys.executable,'-B',str(Path(__file__).with_name('shadow.py').resolve())]
            args = tool+['--root','report','--archive',str(output)]+sorted(root.glob('*.md'))
            first = json.loads(subprocess.check_output(args,cwd=root))
            self.assertEqual(output.stat().st_mode & 0o077,0)
            self.assertNotIn('source',str(first))
            self.assertEqual(first,json.loads(subprocess.check_output(tool+['--verify',first['sha256'],output])))
            self.assertNotEqual(subprocess.run(args, capture_output=True).returncode,0)
            self.assertEqual(len(list(root.iterdir())),5)
