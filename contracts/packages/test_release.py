"""Conformance cases shared by offline and hosted package readers."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import clauck_release as release
import fixtures as fx


def locked(parent, *members):
    return fx.encode(fx.bundle(parent, *members))


def wrapper(child, name):
    """Build a new Cycle using the child twice with its complete native closure."""
    doc, native = release.read(child)
    root = doc["members"][doc["root"]]
    output = root["ports"]["outputs"][0]
    nodes = [fx.node(p["id"], p["id"], "input", 60, required=True) for p in root["ports"]["inputs"]]
    edges = []
    for label in ("east", "west"):
        nodes.append(fx.node(label, label, "cycle", 330, out=output["type"], pin=release.pin(native)))
        edges.extend(fx.wire(p["id"], label, kind=p["type"]) for p in root["ports"]["inputs"])
        edges.append(fx.wire(label, "both", kind=output["type"]))
    nodes.append(fx.node("both", "Combined", "script", 700, out="object", op="collect", arg=""))
    entry = fx.entry(name, name, "1.0.0", "cycle", nodes, edges, {"east": doc["root"], "west": doc["root"]})
    return locked(entry, *doc["members"].values())


class Releases(unittest.TestCase):
    def rejects(self, raw, message=None):
        with self.assertRaises(release.InvalidPackage) as error:
            release.read(raw)
        if message:
            self.assertIn(message, str(error.exception))

    def edit(self, op):
        row = fx.cog(True)
        op(row)
        self.rejects(locked(row))

    def test_all_pins_and_per_instance_requirements(self):
        for name, data in fx.examples():
            self.assertEqual((fx.ROOT / "fixtures" / name).read_bytes(), data)
            doc, graph = release.read(data)
            self.assertEqual(release.encode(doc), data)
            self.assertEqual(release.subset(doc, doc["root"]), data)
            self.assertEqual(graph["version"], doc["members"][doc["root"]]["identity"]["version"])
            if doc["members"][doc["root"]]["identity"]["kind"] == "cycle":
                paths = list(release.uses(doc))
                self.assertEqual([r[0] for r in paths], ["harvest", "seed"])
                self.assertEqual(paths[0][1], paths[1][1])
                self.assertEqual(len(graph["packages"]), 1)
                self.assertEqual(release.subset(doc, paths[0][1]), locked(paths[0][2]))

    def test_no_unknown_format_or_encoding(self):
        original = locked(fx.cog())
        self.rejects(original.replace(b"-1", b"-2", 1), "Unsupported")
        self.rejects(original.replace(b'"text"', b'1.0', 1))
        self.rejects(original.replace(b'"text"', b'Infinity', 1))
        self.rejects(b'{"format":"old",' + original[1:], "Duplicate")
        for extra in [original + b"\n", b"\xff", b"[" * 1300, b"a" * (release.LIMIT + 1),
                      b'{"unexpected":true}', b"\0", b""]:
            self.rejects(extra)

    def test_lock_replaced_missing_unused_or_repointed(self):
        for change in ["missing", "mutated", "loose", "replaced", "swapped", "stray"]:
            with self.subTest(change=change):
                doc = fx.pair(fx.cog())
                parent = doc["members"].pop(doc["root"])
                current = parent["locks"]["seed"]
                alt = fx.cog(True)
                if change == "missing":
                    del doc["members"][current]
                elif change == "mutated":
                    doc["members"][current]["graph"]["name"] = "Unexpected"
                elif change == "loose":
                    del parent["locks"]["seed"]
                elif change == "replaced":
                    parent["graph"]["nodes"][1]["config"]["pin"] = "0" * 64
                elif change == "swapped":
                    parent["locks"]["seed"] = release.pin(alt)
                    doc["members"][release.pin(alt)] = alt
                else:
                    doc["members"][release.pin(alt)] = alt
                doc["root"] = release.pin(parent)
                doc["members"][doc["root"]] = parent
                self.rejects(fx.encode(doc))

    def test_identity_and_terms(self):
        for source in ["https://good.invalid@bad.invalid", "file:///local", "https://foo.invalid:8080",
                       "https://foo.invalid/path", "http://foo.invalid", "https://foo.invalid."]:
            self.edit(lambda m: m["identity"].update(source=source))
        for name in ["..", "garden heading", "cog/other", "Cog", "a.b", ""]:
            self.edit(lambda m: m["identity"].update(name=name))
        for version in ("latest", "1.0", "1.0.00", "1.0.1"):
            self.edit(lambda m: m["identity"].update(version=version))
        self.edit(lambda m: m["license"].update(id="NONE"))
        self.edit(lambda m: m["license"].update(notice=" "))
        a = fx.cog()
        b = copy.deepcopy(a)
        b["license"]["notice"] += " changed"
        self.rejects(locked(a, b), "collision")
        b["identity"]["kind"] = "cycle"
        self.rejects(locked(a, b), "another kind")

    def test_no_authority_or_unchecked_ports(self):
        for change in [
            lambda m: m.update(verified=True),
            lambda m: m["identity"].update(owner="demo"),
            lambda m: m["needs"].update(token="private"),
            lambda m: m["needs"].update(effects=[]),
            lambda m: m["needs"].update(skills=[]),
            lambda m: m["needs"]["skills"][0].update(text="instructions"),
            lambda m: m["needs"]["skills"][0].update(dependencies=["studio/no-such-skill"]),
            lambda m: m["needs"]["skills"][0].update(digest="1"*64),
            lambda m: m["needs"]["model"].update(context=True),
            lambda m: m["graph"]["nodes"][-1]["config"]["access"].update(runTools=True),
            lambda m: m["graph"]["nodes"][-1]["config"]["access"].update(tools=["read_source"]),
            lambda m: m["graph"]["nodes"][-1].update(kind="program"),
            lambda m: m["graph"]["nodes"][0].update(kind="dynamic"),
            lambda m: m["graph"]["nodes"][0]["config"].update(required=1),
            lambda m: m["graph"]["edges"][0].update(when="only-true"),
            lambda m: m["graph"]["edges"][0].update(type="array"),
            lambda m: m["ports"]["inputs"][0].update(required=1),
            lambda m: m["ports"]["outputs"][0].update(type="text"),
            lambda m: m["runtime"].update(graph=2),
        ]:
            with self.subTest(change=change):
                self.edit(change)

    def test_hash_and_native_guard(self):
        first = locked(fx.cog(True))
        doc, _ = release.read(first)
        with self.assertRaisesRegex(release.InvalidPackage, "pin changed"):
            release.read(locked(fx.cog(True, "1.1.0")), expected=doc["root"])
        with self.assertRaisesRegex(release.InvalidPackage, "inspection changed"):
            release.read(first, validate=lambda g: g.update(name="altered"))
        with self.assertRaises(release.InvalidPackage) as error:
            release.read(first, validate=lambda g: int("private-error"))
        self.assertNotIn("private-error", str(error.exception))

    def test_expansion_counts_instances_not_unique_releases(self):
        raw = locked(fx.cog())
        for level in range(6):
            raw = wrapper(raw, "layer-" + str(level))
            if level < 5:
                doc, _ = release.read(raw)
                self.assertEqual(len(list(release.uses(doc))), 2 ** (level + 1))
        self.rejects(raw, "expansion")

    def test_tool_definition_is_required(self):
        m = fx.cog(True, connected=True)
        release.read(locked(m))
        m["needs"]["connections"][0]["tools"][0]["effect"] = "write"
        self.rejects(locked(m), "effects")
        m["needs"]["effects"] = ["model", "write-service"]
        release.read(locked(m))
        m["needs"]["connections"][0].update(tenant="personal")
        self.rejects(locked(m))

    def test_cli_never_promotes_or_executes(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "package"
            file.write_bytes(locked(fx.cog()))
            proc = [sys.executable, "-ISB", str(HERE / "clauck_release.py"), str(file)]
            result = json.loads(subprocess.check_output(proc, cwd=tmp))
            self.assertFalse(result["publisherVerified"])
            self.assertEqual(result["status"], "inspected")
            file.write_bytes(b'{"format":2,"access":"hidden"}')
            bad = subprocess.run(proc, cwd=tmp, capture_output=True)
            self.assertEqual(bad.returncode, 2)
            self.assertNotIn(b"hidden", bad.stderr)
            self.assertEqual(list(Path(tmp).iterdir()), [file])


if __name__ == "__main__":
    unittest.main()
