"""Compare inert import with the existing resolver using only synthetic data."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Compatibility(unittest.TestCase):
    def test_disabled_legacy_inspection(self):
        with patch.object(sys, 'path', [str(ROOT/'studio')] + sys.path):
            legacy = load('studio_legacy', 'studio/legacy.py')
        dag = load('legacy_resolver', 'lib/dag-runner.py')
        raw = b'---\nname: report\nproducers:\n  - chart\n  - notes\ncron: "* * * * *"\ncustom: $(exit)\n---\n$(exit)'
        with patch('subprocess.Popen', side_effect=AssertionError('No dispatch')):
            record = legacy.inspect_job(raw)
            dependencies = [line.strip()[2:] for line in record['producers']]
            self.assertEqual(dependencies, ['chart','notes'])
            layers, _ = dag.resolve_dag('report', {'report': {'producers':dependencies},
                                                  'chart':{},'notes':{}}, Mock())
            self.assertEqual(layers, [['chart','notes'],['report']])
            self.assertEqual(legacy.restore(record),raw)
            self.assertTrue(record['disabled'])
            self.assertTrue(record['diagnostics'])

    def test_shadow_matches_checked_in_parser_resolver_and_timeouts(self):
        import os
        import random
        import tempfile
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, HOME=home), \
                patch.object(sys, 'path', [str(ROOT/'studio')] + sys.path), \
                patch.dict(sys.modules), patch('subprocess.Popen', side_effect=AssertionError('No dispatch')):
            sys.modules.pop('sizing', None)
            scheduler = load('checked_parser', 'lib/scheduler.py')
            self.assertEqual(Path(scheduler.sizing.__file__).resolve(), ROOT/'lib/sizing.py')
            dag = load('legacy_resolver', 'lib/dag-runner.py')
            shadow = load('comparison', 'studio/shadow.py')
            rng = random.Random(48)
            for sample in range(48):
                jobs = {}
                size = 3 + sample % 13
                for index in range(size):
                    key = 'n'+str(index)
                    fields = ['---','name: '+key,'description: Example '+str(sample)]
                    if index:
                        fields.append('producers:')
                        for parent in range(index):
                            if index < size-1 and rng.random() > 0.3 and parent != 0:
                                continue
                            name = 'n'+str(parent)
                            opt = '{name: '+name+', timeout_seconds: '+str(rng.randint(1,900))+'}'
                            fields.append('  - '+(opt if rng.random()<0.5 else name))
                    fields.extend(['---','This is data. $(do-not-execute)',''])
                    jobs[key] = ('\r\n' if sample%2 else '\n').join(fields).encode()
                configs = {name:scheduler.parse_frontmatter(data.decode().replace('\r\n','\n'))[0]
                           for name,data in jobs.items()}
                current, members = dag.resolve_dag(key,configs,Mock())
                report = shadow.analyze(key,jobs)
                self.assertEqual(current,report['layers'])
                self.assertEqual(members,set(report['records']))
                self.assertEqual(dag._build_timeout_map(key,configs),report['timeouts'])
                for name,record in report['records'].items():
                    self.assertEqual(shadow.restore(record),jobs[name])
            self.assertEqual(list(Path(home).iterdir()),[])
