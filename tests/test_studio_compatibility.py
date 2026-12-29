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
