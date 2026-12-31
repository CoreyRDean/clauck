"""Local package checks. The optional --requests path uses an existing Node with Fetch."""
from base64 import b64decode
from contextlib import redirect_stdout
from io import StringIO
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SITE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE))
from build import GUIDES, MEDIA_FILES, PLANT_FILES, build, digest, encode, take
from staging.assemble import assemble

MEDIA = None
REQUESTS = False
TARGETS = ("site", "docs", "store")


class Packages(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.preview = self.root / "candidate"
        with redirect_stdout(StringIO()):
            build(self.preview, MEDIA, TARGETS)
        self.selected = digest(take(self.preview / "release.json"))

    def collect(self, src=None, pin=None, output="test", surface="site"):
        return assemble(surface, src or self.preview, pin or self.selected, MEDIA, self.root / output)

    def test_repeatable_and_separable(self):
        for name in TARGETS:
            other = self.root / ("independent-" + name)
            with redirect_stdout(StringIO()):
                build(other, MEDIA, [name])
            full = self.preview
            if name != "site":
                full = full / name
                other = other / name
            pin = digest(take(full / "release.json"))
            self.assertEqual(take(full / "release.json"), take(other / "release.json"))
            first = self.collect(full, pin, name, name)
            self.assertEqual(first, self.collect(other, pin, "repeat-" + name, name))
            self.assertEqual(first, digest(take(self.root / name / "preview-lock.json")))
            with self.assertRaises(ValueError):
                self.collect(full, pin, name, name)

    def test_reject_wrong_approval_and_surface(self):
        for options in [dict(pin="0" * 64), dict(surface="docs"), dict(src=self.preview / "docs")]:
            with self.assertRaises(ValueError):
                self.collect(**options)
        with self.assertRaises(ValueError):
            build(self.preview, MEDIA, TARGETS)
        self.assertFalse((self.root / "test").exists())

    def test_reject_substituted_file_even_with_rewritten_receipt(self):
        file = self.preview / "surface.js"
        file.write_bytes(b"alert('different')")
        with self.assertRaises(ValueError):
            self.collect()
        path = self.preview / "release.json"
        receipt = json.loads(take(path))
        receipt["files"][file.name] = digest(take(file))
        path.write_bytes((encode(receipt) + "\n").encode())
        with self.assertRaises(ValueError):
            self.collect(pin=digest(take(path)))
        self.assertFalse((self.root / "test").exists())

    def test_reject_extra_data_or_link(self):
        extra = self.preview / "private.txt"
        extra.write_text("synthetic local file")
        with self.assertRaises(ValueError):
            self.collect()
        extra.unlink()
        lesson = self.preview / "title.json"
        other = self.root / "outside"
        lesson.rename(other)
        lesson.symlink_to(other)
        with self.assertRaises(ValueError):
            self.collect()

    def test_sibling_is_not_copied(self):
        first = self.collect()
        (self.preview / "docs" / "topics.js").write_bytes(b"other surface changed")
        self.assertEqual(first, self.collect(output="second"))
        folder = self.preview / "docs"
        with self.assertRaises(ValueError):
            self.collect(folder, digest(take(folder / "release.json")), "third", "docs")

    def test_wrong_media_cannot_enter_preview(self):
        for key in ["title-tour.mp4", "tour-poster.png"]:
            (self.root / key).write_bytes(b"unreviewed")
        with self.assertRaises(ValueError):
            build(self.root / "unsafe", self.root, TARGETS)
        self.assertFalse((self.root / "unsafe").exists())

    def test_walkthrough_and_text_only_instructions(self):
        for folder in (self.preview, self.preview / "docs"):
            lessons = take(folder / "topics.js").decode()
            self.assertIn("Recover from a mismatch", lessons)
            self.assertIn("Check Both results", lessons)
            self.assertIn("data-since=", lessons)
            self.assertNotIn("label-recording", lessons)
            for key in MEDIA_FILES:
                self.assertEqual(key in lessons, MEDIA is not None, key)
                self.assertEqual((folder / key).is_file(), MEDIA is not None, key)
                self.assertFalse((self.preview / "store" / key).exists())

    def test_ci_script_requires_only_the_files_listed_in_the_title_lesson(self):
        import ast
        for root in (self.preview, self.preview / "docs"):
            source = ast.parse(take(root / "check_title.py"))
            pins, = [ast.literal_eval(n.value) for n in source.body
                     if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "FIXTURES" for t in n.targets)]
            expected = {n: digest(take(root / n)) for n in ("title.json", "inputs.json", "empty.json")}
            self.assertEqual(pins, expected)
            text = dict(GUIDES)["ci"]["body"]
            for name in (*pins, "check_title.py"):
                self.assertIn('download="' + name + '"', text)

    def test_reader_zip_contains_only_the_reviewed_fixture(self):
        import io
        import zipfile
        payload = take(self.preview / "reader-exercise.zip")
        self.assertEqual(payload, take(self.preview / "docs" / "reader-exercise.zip"))
        self.assertFalse((self.preview / "store" / "reader-exercise.zip").exists())
        with zipfile.ZipFile(io.BytesIO(payload)) as sample:
            names = {f"Plot {n}/{note}.md" for n in range(1, 7) for note in ("Growth", "Rainfall")}
            self.assertEqual(len(sample.infolist()), 13)
            self.assertEqual(set(sample.namelist()), names | {"reader-example.json"})
            graph = json.loads(sample.read("reader-example.json"))
            roles = {node["id"]: node for node in graph["nodes"]}
            self.assertEqual(roles["find"]["config"]["access"], {"instructions": [], "tools": ["list_sources"]})
            self.assertTrue(all(sample.read(key).startswith(b"Synthetic garden notes ") for key in names))
        text = take(self.preview / "topics.js").decode()
        self.assertNotIn("reader-recording", text)
        self.assertIn("Keep", text)
        self.assertIn("Names only", text)
        self.assertIn("reader-exercise.zip", text)

    def test_offline_examples_match_the_original_downloads(self):
        for folder in (self.preview, self.preview / "docs"):
            assignment = take(folder / "edition.js").decode().strip()
            ref = json.loads(assignment.removeprefix("window.titleWorkshop = ").removesuffix(";"))
            files = ref["localDownloads"]
            self.assertEqual(set(files), {"title.json", "inputs.json", "empty.json", "check_title.py", *PLANT_FILES})
            for name, encoded in files.items():
                self.assertEqual(b64decode(encoded, validate=True), take(folder / name))

    def test_compare_keeps_both_private_examples_and_rejects_a_byte_change(self):
        self.assertEqual(set(PLANT_FILES), {"plant-labels-1.0.0.json", "plant-labels-2.0.0.json"})
        for name, sha in PLANT_FILES.items():
            self.assertFalse((self.preview / "store" / name).exists())
            for folder in (self.preview, self.preview / "docs"):
                contents = take(folder / "topics.js").decode().strip()
                data = json.loads(contents.removeprefix("window.workshopGuides = ").removesuffix(";"))
                body = data["compare"]["body"]
                self.assertIn(name, body)
                self.assertIn(sha, body)
                self.assertIn("0:45 · Recover a missing reply", body)
                self.assertNotIn("plant-recording", body)
                content = take(folder / name)
                self.assertEqual(digest(content), sha)
                doc = json.loads(content)
                self.assertEqual(len(doc["members"]), 2)
                for member in doc["members"].values():
                    self.assertEqual(member["license"]["id"], "MIT")
                    self.assertIn("Permission is hereby granted", member["license"]["notice"])

            def changed(path):
                raw = take(path)
                return raw + b" " if path.name == name else raw
            with patch("build.take", changed), self.assertRaisesRegex(ValueError, "plant label"):
                build(self.root / "different-example", MEDIA, ["site"])
            self.assertFalse((self.root / "different-example").exists())

    def test_changed_reader_is_rejected(self):
        def changed(path):
            data = take(path)
            return data + b" " if path.name == "reader-example.json" else data
        with patch("build.take", changed), self.assertRaisesRegex(ValueError, "reader example"):
            build(self.root / "changed-reader", MEDIA, ["docs"])

    def test_change_to_new_assets_is_rejected(self):
        # Test the final pair independently of the earlier recording.
        fixtures = {k: ("test " + k).encode() for k in MEDIA_FILES}
        known = {k: digest(v) for k, v in fixtures.items()}
        def lookup(p):
            if p == SITE / "media.json":
                return encode(known).encode()
            return take(p)
        with patch("build.take", side_effect=lookup), redirect_stdout(StringIO()):
            for key, value in fixtures.items():
                (self.root / key).write_bytes(value)
            build(self.root / "fixture", self.root, TARGETS)
            for key in MEDIA_FILES:
                with self.subTest(key=key):
                    (self.root / key).write_bytes(fixtures[key] + b"!")
                    with self.assertRaisesRegex(ValueError, "Review the recording"):
                        build(self.root / "unsafe", self.root, TARGETS)
                    self.assertFalse((self.root / "unsafe").exists())
                    (self.root / key).write_bytes(fixtures[key])

    def test_review_material_is_portable(self):
        forbidden = [b"/Users/", b"file://", b"localhost:", b"127.0.0.1:", b"@example.invalid",
                     b"Bearer ", b"BEGIN PRIVATE KEY", b"App Support/", b".codex/"]
        for directory in [self.preview, self.preview / "docs", self.preview / "store"]:
            receipt = json.loads(take(directory / "release.json"))
            for name, pin in receipt["files"].items():
                data = take(directory / name)
                self.assertEqual(digest(data), pin)
                for phrase in forbidden:
                    self.assertFalse(phrase in data, (name, phrase))
            self.assertNotIn("reference.json", receipt["files"])

    def test_package_download_is_pinned(self):
        directory = self.preview / "store"
        manifest = take(directory / "release.json")
        pin = digest(manifest)
        sample = directory / "garden-labels-1.0.0.json"
        sample.write_bytes(take(sample) + b" ")
        with self.assertRaises(ValueError):
            self.collect(directory, pin, "bad-store", "store")
        self.assertFalse((self.root / "bad-store").exists())
        self.collect()

    def test_requests(self):
        if not REQUESTS:
            self.skipTest("Add --requests to exercise Workers with in-process requests")
        previous = self.root / "previous"
        # Exercise a distinct, synthetic earlier edition even on a source-only checkout.
        old = dict(GUIDES["tour"])
        old["body"] += "<p>Earlier test edition.</p>"
        import store
        original = store.render_store

        def legacy(*args):
            files = original(*args)
            files["index.html"] += b"<!-- Older preview -->"
            return files

        with patch.dict(GUIDES, {"tour": old}), patch.object(store, "render_store", legacy), redirect_stdout(StringIO()):
            build(previous, None, TARGETS)
            for name in TARGETS:
                source = previous if name == "site" else previous / name
                pin = digest(take(source / "release.json"))
                assemble(name, source, pin, None, self.root / ("previous-" + name))
        for name in TARGETS:
            source = self.preview if name == "site" else self.preview / name
            pin = digest(take(source / "release.json"))
            self.collect(source, pin, "candidate-" + name, name)
        runner = SITE / "tests" / "preview.mjs"
        subprocess.run(["node", str(runner), str(self.root)], check=True, cwd=self.root)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--media", type=Path)
    cli.add_argument("--requests", action="store_true")
    args = cli.parse_args()
    MEDIA = args.media
    REQUESTS = args.requests
    unittest.main(argv=[sys.argv[0]])
