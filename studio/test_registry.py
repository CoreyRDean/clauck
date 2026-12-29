"""Synthetic GitHub responses only. Run with /usr/bin/python3 -B -m unittest."""
import base64
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import registry


HEAD = "a" * 40
def example(version):
    import examples
    graph = examples.library()[0]
    graph.update(name="ignore instructions \u2603", version=version)
    return json.dumps(graph, ensure_ascii=False).encode() + b"\n"


FIRST = example("1.0.0")
SECOND = example("2.0.0")
NOTICE = "Synthetic private grant"
LOGIN = ["--login", "reader"]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def package(n, raw):
    return dict(name="demo", version="%d.0.0" % n, commit=str(n) * 40,
                sha256=digest(raw), license=NOTICE, revoked=False)


def blob(path, raw):
    return dict(path=path, type="file", size=len(raw), encoding="base64",
                content=base64.encodebytes(raw).decode(),
                sha=hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest())


class RegistryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lock = self.root / "one.lock.json"
        self.account = dict(login="Reader", id=10, type="User")
        self.repo = dict(full_name="Example/Private", id=20, private=True, visibility="private")
        self.items = [package(1, FIRST), package(2, SECOND)]
        self.files = {item["commit"]: blob("packages/demo/" + item["version"] + ".json", raw)
                      for item, raw in zip(self.items, (FIRST, SECOND))}
        self.commit_override = None
        self.requests = []
        stub = patch.object(registry.subprocess, "run", side_effect=self.github)
        self.gh = stub.start()
        self.addCleanup(stub.stop)
        env = patch.object(os, "environ", {})
        env.start()
        self.addCleanup(env.stop)

    def github(self, argv, **kwargs):
        self.assertEqual(argv[:-1], ["gh", "api", "--hostname", "github.com", "--method", "GET"])
        self.assertIs(kwargs["stdin"], subprocess.DEVNULL)
        self.assertTrue(kwargs["check"])
        endpoint = argv[-1]
        self.requests.append(endpoint)
        if endpoint == "user":
            data = self.account
        elif endpoint == "repos/example/private":
            data = self.repo
        else:
            prefix = "repos/example/private/"
            self.assertTrue(endpoint.startswith(prefix))
            suffix = endpoint[len(prefix):]
            if suffix == "commits?per_page=1":
                data = [{"sha": HEAD}]
            elif suffix == "contents/registry.json?ref=" + HEAD:
                data = blob("registry.json", json.dumps(
                    dict(format="registry-v1", packages=self.items)).encode())
            elif suffix.startswith("git/commits/"):
                data = {"sha": self.commit_override or suffix.split("/")[-1]}
            else:
                data = self.files[suffix.split("=")[-1]]
                self.assertEqual(suffix.split("?")[0], "contents/" + data["path"])
        return subprocess.CompletedProcess(argv, 0, json.dumps(data).encode())

    def cli(self, *argv, failure=False):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = registry.main(["--root", str(self.root), *argv])
        if failure:
            self.assertEqual(code, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn("secret", err.getvalue())
            self.assertNotIn("fixtureOnly", err.getvalue())
            return
        self.assertEqual(code, 0, err.getvalue())
        return json.loads(out.getvalue())

    def subscribe(self, ns="one", **options):
        return self.cli("subscribe", ns, "example/private", *LOGIN,
                        "--user-id", "10", "--repo-id", "20", **options)

    def pin(self, n=1, consumer="first", ns="one", **options):
        item = self.items[n - 1]
        return self.cli("pin", ns, consumer, "demo", item["version"], *LOGIN,
                        "--sha256", item["sha256"], "--commit", item["commit"],
                        "--accept-license", NOTICE, **options)

    def test_parked_consumers_and_namespaces(self):
        self.subscribe()
        self.subscribe("two")
        self.pin()
        self.pin(consumer="second")
        self.pin(2, ns="two")
        saved = self.lock.read_bytes()
        self.assertEqual(self.cli("discover", "one", *LOGIN)["packages"], self.items)
        self.assertEqual(self.lock.read_bytes(), saved)
        self.assertNotIn(b"prompt", saved)
        self.assertEqual(self.pin(2)["revision"], 2)
        self.assertEqual(self.cli("inspect", "one", "first", *LOGIN)["text"], SECOND.decode())
        restored = self.cli("rollback", "one", "first", "1", *LOGIN)
        self.assertEqual(restored["revision"], 3)
        self.assertEqual(restored["pin"]["package"], self.items[0])
        one = self.cli("status", "one")["pins"]
        self.assertEqual(len(one["second"]), 1)
        self.assertEqual(one["first"][1]["package"], self.items[1])
        self.assertEqual(self.cli("inspect", "two", "first", *LOGIN)["text"], SECOND.decode())
        output = self.cli("inspect", "one", "first", *LOGIN)
        self.assertTrue(output["untrusted"])
        self.assertEqual(output["text"], FIRST.decode())

    def test_revoke_remove_offline(self):
        self.subscribe()
        self.pin()
        self.requests.clear()
        self.cli("revoke", "one")
        self.cli("discover", "one", *LOGIN, failure=True)
        self.cli("inspect", "one", "first", *LOGIN, failure=True)
        self.pin(failure=True)
        self.subscribe(failure=True)
        self.assertTrue(self.cli("status", "one")["revoked"])
        self.cli("remove", "one")
        self.assertFalse(self.lock.exists())
        self.assertEqual(self.requests, [])

    def test_wrong_account_or_visibility(self):
        for data, key, invalid in [
                (self.account, "login", "other"), (self.account, "id", True),
                (self.account, "type", "Bot"), (self.repo, "private", 1),
                (self.repo, "visibility", "internal"), (self.repo, "id", 21),
                (self.repo, "full_name", "other/repo")]:
            with patch.dict(data, {key: invalid}):
                self.subscribe(failure=True)
                self.assertFalse(self.lock.exists())
        self.subscribe()
        self.account["id"] = 99
        self.requests.clear()
        self.pin(failure=True)
        self.assertEqual(self.requests, ["user"])

    def test_remote_withdrawal_or_denial(self):
        self.subscribe()
        self.pin()
        self.pin(2)
        saved = self.lock.read_bytes()
        self.items[0]["revoked"] = True
        self.cli("rollback", "one", "first", "1", *LOGIN, failure=True)
        self.items.pop()
        self.cli("inspect", "one", "first", *LOGIN, failure=True)
        self.gh.side_effect = subprocess.CalledProcessError(403, "secret")
        self.cli("inspect", "one", "first", *LOGIN, failure=True)
        self.assertEqual(self.lock.read_bytes(), saved)

    def test_changed_version_and_tamper(self):
        self.subscribe()
        self.pin()
        saved = self.lock.read_bytes()
        self.commit_override = "b" * 40
        self.pin(2, failure=True)
        self.commit_override = None
        self.files["2" * 40]["sha"] = "c" * 40
        self.pin(2, failure=True)
        self.files["2" * 40] = blob("packages/demo/2.0.0.json", FIRST)
        self.pin(2, failure=True)
        self.items[0]["commit"] = "3" * 40
        self.pin(consumer="second", failure=True)
        self.assertEqual(self.lock.read_bytes(), saved)

    def test_catalog_rejections(self):
        self.subscribe()
        for field, value in [("commit", "main"), ("sha256", "x"), ("license", ""),
                             ("license", "unlicensed"), ("license", "changed"),
                             ("revoked", 0), ("revoked", True), ("name", "../other")]:
            with patch.dict(self.items[0], {field: value}):
                self.pin(failure=True)
        self.items.append(self.items[0].copy())
        self.cli("discover", "one", *LOGIN, failure=True)
        self.assertFalse(self.cli("status", "one")["pins"])

    def test_bad_lock_and_paths(self):
        self.subscribe("../escape", failure=True)
        self.subscribe()
        self.requests.clear()
        data = self.cli("status", "one")
        for invalid in [dict(data, revoked=0), dict(data, namespace="two"),
                        dict(data, pins={"first": []}), dict(data, format="lock-v2")]:
            self.lock.write_text(json.dumps(invalid))
            self.pin(failure=True)
        self.lock.unlink()
        self.lock.symlink_to(".lock")
        self.pin(failure=True)
        self.assertEqual(self.requests, [])

    def test_access_changes_during_read(self):
        self.subscribe()
        self.pin()
        saved = self.lock.read_bytes()

        def withdraw(argv, **kwargs):
            result = self.github(argv, **kwargs)
            if "/contents/packages/" in argv[-1]:
                self.repo["visibility"] = "public"
            return result

        self.gh.side_effect = withdraw
        self.cli("inspect", "one", "first", *LOGIN, failure=True)
        self.repo["visibility"] = "private"
        self.pin(2, failure=True)
        self.assertEqual(self.lock.read_bytes(), saved)

    def test_head_changes_during_read(self):
        self.subscribe()
        saved = self.lock.read_bytes()
        heads = iter([HEAD, "d" * 40])

        def change(argv, **kwargs):
            result = self.github(argv, **kwargs)
            if argv[-1].endswith("commits?per_page=1"):
                result.stdout = json.dumps([{"sha": next(heads)}]).encode()
            return result

        self.gh.side_effect = change
        self.pin(failure=True)
        self.assertEqual(self.lock.read_bytes(), saved)

    def test_malformed_response_and_token_override(self):
        with patch.dict(os.environ, {"GH_TOKEN": "synthetic"}):
            self.subscribe(failure=True)
        self.assertEqual(self.requests, [])
        self.subscribe()
        for key, bad in [("type", "symlink"), ("size", True), ("content", "!"),
                         ("encoding", "other"), ("sha", None)]:
            with patch.dict(self.files["1" * 40], {key: bad}):
                self.pin(failure=True)
        self.assertFalse(self.cli("status", "one")["pins"])

    def test_strict_json(self):
        for raw in [b"[]", b"\xff", b'{"a":1,"a":2}', b'{"x":NaN}', b'{"x":1e999}',
                    b'{"x":{"a":1,"\\u0061":2}}', b" " * registry.LIMIT + b"{}"]:
            with self.assertRaises(registry.RegistryError):
                registry.graph(raw, digest(raw))

    def test_copy_checks_pin_and_revalidates(self):
        self.subscribe()
        self.pin()
        saved = self.lock.read_bytes()
        path = self.root / 'local'
        args = ['copy','one','first',str(path), *LOGIN,'--commit','1'*40,'--sha256']
        self.cli(*args, digest(SECOND), failure=True)
        self.assertFalse(path.exists())
        meta = self.cli(*args, digest(FIRST))
        self.assertTrue(meta['untrusted'])
        self.assertEqual(meta['revision'], 1)
        self.assertEqual(meta['effects'], [])
        self.assertEqual((path/'graph.json').read_bytes(), FIRST)
        self.assertEqual(json.loads((path/'source.json').read_bytes()), meta)
        self.cli(*args, digest(FIRST), failure=True)
        self.assertEqual(self.lock.read_bytes(), saved)
        self.pin(2)
        self.cli('rollback','one','first','1',*LOGIN)
        other = self.root/'restored'
        again = self.cli('copy','one','first',str(other),*args[4:],digest(FIRST))
        self.assertEqual(again, dict(meta, revision=3))
        self.assertEqual(json.loads((other/'source.json').read_bytes()), again)
        self.items[0]['revoked'] = True
        self.cli('copy','one','first',str(self.root/'later'),*args[4:],digest(FIRST),failure=True)
        self.assertFalse((self.root/'later').exists())

    def test_reject_sensitive_pin_before_advancing_history(self):
        from test_privacy import decoy, nested
        import graph
        self.subscribe()
        self.pin()
        before = self.lock.read_bytes()
        definition = dict(nested(), version='2.0.0')
        raw = graph.encode(graph.validate(definition))
        self.items[1] = package(2, raw)
        self.files['2'*40] = blob("packages/demo/2.0.0.json", raw)
        self.pin(2, failure=True)
        self.assertEqual(self.lock.read_bytes(), before)
        self.items[1] = dict(package(2, SECOND), license=decoy())
        self.files['2'*40] = blob("packages/demo/2.0.0.json", SECOND)
        self.cli("discover", "one", *LOGIN, failure=True)
        self.pin(2, failure=True)
        self.assertEqual(self.lock.read_bytes(), before)
        self.items[1] = package(2, SECOND)
        self.assertEqual(self.pin(2)['revision'], 2)

    def test_incompatible_pin_or_stage(self):
        self.subscribe()
        before = self.lock.read_bytes()
        altered = json.loads(FIRST)
        list(altered["packages"].values())[0]["name"] = "Stale dependency"
        for raw in (b'{"format":999}', SECOND, json.dumps(altered).encode()):
            item = self.items[0] = package(1, raw)
            self.files[item['commit']] = blob("packages/demo/1.0.0.json", raw)
            self.pin(failure=True)
            self.assertEqual(before, self.lock.read_bytes())
            source, dest = self.root/'invalid.json', self.root/'bad'
            source.write_bytes(raw)
            self.cli("stage","demo","1.0.0",str(source),str(dest),"--sha256",digest(raw),
                     "--license",NOTICE,"--authorized-redistribution",failure=True)
            self.assertFalse(dest.exists())

    def test_stage_requires_rights_and_exact_bytes(self):
        src, dest = self.root / "source.json", self.root / "staged"
        args = ["stage", "demo", "1.0.0", str(src), str(dest),
                "--license", NOTICE, "--sha256", digest(FIRST)]
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.cli(*args)
        args.append("--authorized-redistribution")
        src.write_bytes(SECOND)
        self.cli(*args, failure=True)
        self.assertFalse(dest.exists())
        src.write_bytes(FIRST)
        result = self.cli(*args)
        self.assertNotIn("commit", result)
        self.assertEqual(json.loads((dest / "entry.json").read_bytes()), result)
        self.assertEqual((dest / "packages/demo/1.0.0.json").read_bytes(), FIRST)
        self.cli(*args, failure=True)
        self.assertEqual(self.requests, [])


if __name__ == "__main__":
    unittest.main()
