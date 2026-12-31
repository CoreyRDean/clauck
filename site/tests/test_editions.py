"""No subprocess or downloaded code. Model the comparison with local stand-ins."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture


def digest(data):
    return hashlib.sha256(data).hexdigest()


def recorded(kit, version):
    build, cli, runner = capture.KITS[version]
    return dict(build=build, version=version, cli=cli, runner=runner,
                commands=["inspect"], actions=["validate"], mcp=["list"],
                cases=[{"input": " Title ", "output": "TITLE"}], mcpOutput="TITLE")


class Editions(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.paths = []
        known = {}
        for i in range(4, 0, -1):
            kit = Path(box.name) / str(i)
            kit.mkdir()
            cli, runner = f"tool-{i}".encode(), f"runner-{i}".encode()
            (kit / "clauck-cli.zip").write_bytes(cli)
            (kit / "clauck-run.pyz").write_bytes(runner)
            known[str(i)] = i, digest(cli), digest(runner)
            self.paths.append(kit)
        kits = patch.object(capture, "KITS", known)
        kits.start()
        self.addCleanup(kits.stop)

    def test_old_pair_preserves_its_own_edition_ids(self):
        with patch.object(capture, "capture", side_effect=recorded):
            result = capture.build_reference(self.paths[-2:])
        self.assertEqual([r["version"] for r in result["editions"]], ["2", "1"])

    def test_all_four(self):
        with patch.object(capture, "capture", side_effect=recorded):
            result = capture.build_reference(self.paths)
        self.assertEqual([r["build"] for r in result["editions"]], [4, 3, 2, 1])
        self.assertEqual(result["mcp"], ["list"])

    def test_divergence_in_last_edition_is_visible(self):
        for field in ["commands", "actions", "mcp", "cases", "mcpOutput"]:
            def changed(path, version):
                row = recorded(path, version)
                if version == "1":
                    row[field] = "changed"
                return row
            with self.subTest(field=field), patch.object(capture, "capture", side_effect=changed):
                with self.assertRaisesRegex(ValueError, field + ".*1"):
                    capture.build_reference(self.paths)

    def test_out_of_order_duplicate_or_unknown_never_executes(self):
        with patch.object(capture, "capture") as run:
            for group in (self.paths[::-1], self.paths[:2] * 2, self.paths[:1]):
                with self.assertRaises(ValueError):
                    capture.build_reference(group)
            (self.paths[-1] / "clauck-cli.zip").write_bytes(b"unknown")
            with self.assertRaises(ValueError):
                capture.build_reference(self.paths)
            run.assert_not_called()

    def test_mismatched_runner_stops_before_first_command(self):
        with patch.object(capture, "capture") as run:
            (self.paths[-1] / "clauck-run.pyz").write_bytes(b"runner-2")
            with self.assertRaisesRegex(ValueError, "Unexpected bytes"):
                capture.build_reference(self.paths)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
