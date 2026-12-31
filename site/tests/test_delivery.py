"""Exercise the delivery controller without any account, credential, checkout or network."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

SITE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SITE / "staging"), str(SITE), str(SITE / "tests")]
import build
import bundle
from bundle import capture, compile_worker, digest, target
import deliver
from deliver import reconcile
from github_source import GitHub, Plan, CI, PROJECT, ROOT, EXPECTED, extract
from preview_provider import Cloud
from private_host import downloaded_module
from transport import DeliveryError, API

A, B = "a" * 40, "b" * 40
READY = Plan(41, A, "ready", 123, 1)
CLOSED = Plan(41, A, "retired")


def archive(rows):
    buf = BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        for name, value in rows:
            z.writestr(name, value)
    return buf.getvalue()


class Source:
    def __init__(self, data, plan=READY):
        self.data, self.plan, self.reports = data, plan, []

    def current(self, pr):
        if pr != self.plan.pr:
            raise AssertionError("Cross-PR request")
        return self.plan

    def download(self, plan):
        if plan != self.plan or plan.state != "ready":
            raise AssertionError("Do not download unchecked data")
        return self.data

    def report(self, plan, status):
        if plan != self.plan:
            raise AssertionError("Stale status")
        self.reports.append((plan, status))


class Lifecycle(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        build.build(cls.root / "basic", None, list(bundle.SURFACES))
        cls.data = capture(cls.root / "basic")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.source = Source(self.data)
        self.cloud = Cloud()

    def sync(self):
        return reconcile(self.source, self.cloud.target, 41)

    def test_worker_responses(self):
        local = "local-" + digest(self.data)
        for name, pr, revision, state in [
            ("test", None, local, "ready"), ("pr41", 41, A, "ready"), ("other", 42, B, "ready"),
            ("back", None, local, "rollback"), ("wait", 41, A, "waiting"), ("failed", 41, "c" * 40, "failed")
        ]:
            module = compile_worker(self.data if state in ("ready", "rollback") else None,
                                    pr=pr, revision=revision, state=state)
            (self.root / (name + ".mjs")).write_bytes(module)
        subprocess.run(["node", str(SITE / "tests" / "preview-delivery.mjs"), str(self.root)], check=True)

    def test_review_link_on_hosted_origins_only(self):
        subprocess.run(["node", str(SITE / "tests" / "review-link.mjs"), str(self.root / "basic")], check=True)

    def test_repeat_refresh_wait_failure_and_retire(self):
        result = self.sync()
        self.assertEqual(self.cloud.writes, ["protect", "deny", "disable aliases", "attach", "deploy",
                                            "disable aliases"])
        self.assertEqual(self.sync(), result)
        self.assertEqual(len(self.cloud.writes), 6)
        self.assertEqual(self.source.reports[-1], (READY, "success"))
        other = Cloud(42)
        neighbor = reconcile(Source(self.data, Plan(42, B, "ready", 124, 1)), other.target, 42)
        self.assertNotEqual(neighbor["url"], result["url"])
        self.assertNotEqual(other.app["aud"], self.cloud.app["aud"])
        for state in ("waiting", "failed", "ready"):
            self.source.plan = Plan(41, B, state, 125, 1)
            now = self.sync()
            self.assertEqual(now["url"], result["url"])
            self.assertNotEqual(now["version"], result["version"])
            self.assertEqual(now["revision"], B)
            data = self.data if state == "ready" else None
            self.assertEqual(downloaded_module(self.cloud.raw, self.cloud.mime),
                             compile_worker(data, pr=41, revision=B, state=state))
        self.source.plan = CLOSED
        self.assertEqual(self.sync()["state"], "retired")
        self.assertEqual(self.cloud.writes[-3:], ["detach", "remove Worker", "remove Access"])
        count = len(self.cloud.writes)
        self.sync()
        self.assertEqual(len(self.cloud.writes), count)
        self.assertEqual(neighbor["version"], other.version)

    def test_uploaded_identifiers_match_their_own_objects(self):
        self.sync()
        self.assertNotEqual(self.cloud.version, self.cloud.deployment)
        self.cloud.target.worker({"deployment_id": self.cloud.version.replace("-", "")})
        self.cloud.target.worker({"deployment_id": self.cloud.deployment})
        for receipt in ({}, {"version_id": self.cloud.deployment},
                        {"version_id": self.cloud.version, "deployment_id": "f" * 32},
                        {"deployment_id": self.cloud.deployment, "version_id": "f" * 32}):
            with self.assertRaises(DeliveryError):
                self.cloud.target.worker(receipt)

    def test_compiled_size_checked_before_any_candidate_upload(self):
        self.sync()
        self.source.plan = Plan(41, B, "ready", 124, 1)
        candidate = compile_worker(self.data, pr=41, revision=B)
        with patch("deliver.WORKER_LIMIT", len(candidate) - 1):
            with self.assertRaisesRegex(DeliveryError, "final Worker size"):
                self.sync()
        self.assertEqual(self.source.reports[-1][1], "failure")
        self.cloud.target.verify_module(compile_worker(None, pr=41, revision=B, state="failed"))

    def test_interrupted_publication_and_recovery(self):
        for when in ("protect", "deny", "disable aliases", "attach", "deploy"):
            with self.subTest(when=when):
                self.cloud = Cloud()
                self.cloud.interrupt(when)
                with self.assertRaisesRegex(DeliveryError, "Lost response"):
                    self.sync()
                self.assertIsNotNone(self.cloud.app)
                self.assertEqual(self.sync()["state"], "ready")
                self.assertEqual(self.cloud.writes.count("deploy"), 1)

    def test_interrupted_retirement_keeps_access_until_last(self):
        for when in ("detach", "remove Worker", "remove Access"):
            with self.subTest(when=when):
                self.source.plan, self.cloud = READY, Cloud()
                self.sync()
                self.source.plan = CLOSED
                self.cloud.interrupt(when)
                with self.assertRaisesRegex(DeliveryError, "Lost response"):
                    self.sync()
                if when != "remove Access":
                    self.assertIsNotNone(self.cloud.app)
                self.sync()
                self.assertFalse(self.cloud.app or self.cloud.version or self.cloud.link)

    def test_reopening_while_cleanup_is_running(self):
        self.sync()
        self.source.plan = CLOSED

        def reopen(op):
            if op == "detach":
                self.source.plan = Plan(41, B, "waiting")

        self.cloud.after_write = reopen
        self.assertEqual(self.sync()["state"], "waiting")
        self.assertIsNotNone(self.cloud.app)
        self.assertNotIn("remove Worker", self.cloud.writes)
        self.assertEqual(self.cloud.writes[-5:], ["deny", "disable aliases", "attach", "deploy", "disable aliases"])

    def test_push_during_publication(self):
        new = Plan(41, B, "ready", 124, 1)

        def advance(op):
            if op == "deploy":
                self.source.plan = new

        self.cloud.after_write = advance
        self.assertEqual(self.sync()["revision"], B)
        self.assertEqual(self.source.reports, [(new, "success")])

    def test_corrupt_data_hides_the_previous_head(self):
        self.sync()
        self.source.plan, self.source.data = Plan(41, B, "ready", 124, 1), b"{}"
        with self.assertRaises(ValueError):
            self.sync()
        self.assertEqual(self.source.reports[-1][1], "failure")
        self.cloud.target.verify_module(compile_worker(None, pr=41, revision=B, state="failed"))

    def test_protected_staging(self):
        stage = Cloud(None)
        for status in ("waiting", "failed"):
            obj = Source(self.data, Plan(None, A, status))
            self.assertEqual(reconcile(obj, stage.target, None)["state"], "staging unchanged")
            self.assertFalse(stage.writes)
        obj = Source(self.data, Plan(None, A, "ready", 13, 2))
        selected = reconcile(obj, stage.target, None)
        self.assertEqual(selected["url"], "https://preview.clauck.app/_preview")
        obj.plan = Plan(None, B, "failed")
        reconcile(obj, stage.target, None)
        self.assertEqual(selected["version"], stage.version)
        with self.assertRaises(DeliveryError):
            stage.target.retire(lambda: None)

    def test_do_not_adopt_unrelated_resources(self):
        for change in (
            lambda c: c.routes.append(dict(pattern="*.clauck.app/*", script="another")),
            lambda c: c.app.update(domain="other.clauck.app"),
            lambda c: c.app.update(aud="different"),
            lambda c: c.app["policies"][0].update(include=[{"everyone": {}}]),
            lambda c: c.link.update(service="different"),
            lambda c: c.settings.update(tags=["unrelated"]),
            lambda c: c.aliases.update(previews_enabled=True),
            lambda c: c.settings["bindings"].append(dict(type="kv_namespace", name="OTHER")),
            lambda c: setattr(c, "account", "other"),
        ):
            self.source.plan, self.cloud = READY, Cloud()
            self.sync()
            change(self.cloud)
            before = self.cloud.writes[:]
            for plan in (READY, CLOSED):
                self.source.plan = plan
                with self.assertRaises(DeliveryError):
                    self.sync()
                self.assertEqual(self.cloud.writes, before)

    def test_untrusted_bundle_is_inert(self):
        for value in (0, False, "../", "42", -1):
            with self.assertRaises(ValueError):
                target(value)
        for name in ("../data.js", "release.json", "file.exe", "index.html?foo", "x/y.js", "x.js\n"):
            with self.assertRaises(ValueError):
                bundle.valid_name(name)
        record = json.loads(self.data)
        record["site"]["files"]["index.html"] = "SGVsbG8="
        with self.assertRaises(ValueError):
            compile_worker(bundle.pack(record), pr=41, revision=A)
        with self.assertRaises(ValueError):
            compile_worker(self.data, pr=41, revision=B, state="rollback")
        with self.assertRaises(ValueError):
            compile_worker(self.data, pr=41, revision="local-" + digest(self.data))

    def test_each_surface_can_be_restored_in_isolation(self):
        from base64 import b64encode, b64decode
        from restore_surface import restore
        before = bundle.unpack(self.data)
        older = bundle.unpack(self.data)
        for key, item in older.items():
            item["files"]["index.html"] = b64encode(b"<title>Older edition</title>").decode()
            pins = {name: digest(b64decode(data)) for name, data in item["files"].items()}
            item["id"] = bundle.pin(bundle.manifest(key, pins, item["recording"]))
        raw = bundle.pack(older)
        for key in bundle.SURFACES:
            data, module = restore(self.data, raw, key, digest(self.data), digest(raw))
            self.assertEqual(bundle.unpack(data), {**before, key: older[key]})
            self.assertEqual(module, compile_worker(data, pr=None, revision="local-" + digest(data),
                                                    state="rollback"))
            with self.assertRaises(ValueError):
                restore(self.data, raw, key, digest(raw), digest(self.data))
        with self.assertRaises(ValueError):
            restore(raw, raw, "site", digest(raw), digest(raw))


class GitReplies:
    def __init__(self):
        self.base = {"id": 1, "full_name": PROJECT}
        self.fork = {"id": 2, "full_name": "reviewer/example"}
        self.pull = dict(number=41, created_at="2026-01-15T00:00:00Z", state="open", head=dict(sha=A, repo=self.fork, ref="proposal"),
                         base=dict(ref="main", repo=self.base))
        self.run = dict(created_at="2026-01-15T02:00:00Z", event="pull_request", head_sha=A, head_repository=self.fork, head_branch="proposal",
                        repository=self.base, path=".github/workflows/ci.yml", status="completed",
                        conclusion="success", id=123, run_attempt=1, pull_requests=[])
        self.runs = [self.run]
        self.jobs = [dict(name=k, conclusion="success") for k in EXPECTED]
        self.zip = archive([("surfaces.json", b"static")])
        self.art = dict(expired=False, id=19, name="surfaces-123-1-" + A, size_in_bytes=len(self.zip),
                        workflow_run=dict(id=123, head_sha=A), digest="sha256:" + digest(self.zip))
        self.statuses = []

    def request(self, method, path, *, query=None, body=None):
        if method == "POST" and path == ROOT + "/statuses/" + A:
            self.statuses.append(body)
            return {}
        if method != "GET" or not path.startswith(ROOT):
            raise AssertionError("Unexpected origin")
        key = path[len(ROOT):]
        cases = {
            "": self.base,
            "/pulls/41": self.pull,
            "/git/ref/heads/main": {"object": {"sha": A}},
            "/commits/" + A + "/pulls": [self.pull],
            CI: dict(total_count=len(self.runs), workflow_runs=self.runs),
            "/actions/runs/123/attempts/1/jobs": dict(total_count=len(self.jobs), jobs=self.jobs),
            "/actions/runs/123/artifacts": dict(total_count=1, artifacts=[self.art]),
        }
        return cases[key]

    def download(self, url):
        if url != ROOT + "/actions/artifacts/19/zip":
            raise AssertionError("Wrong artifact")
        return self.zip


class SourceChecks(TestCase):
    def setUp(self):
        self.replies = GitReplies()
        self.gh = GitHub(self.replies)

    def test_fork_no_embedded_pull_and_current_main(self):
        event = dict(workflow_run=self.replies.run)
        self.assertEqual(self.gh.targets(event), [41])
        self.assertEqual(self.gh.current(41), READY)
        self.assertEqual(self.gh.download(READY), b"static")
        self.gh.report(READY, "success")
        self.assertEqual(self.replies.statuses[0]["target_url"], READY.url)
        self.replies.run.update(head_repository=self.replies.base, head_branch="main", event="push")
        self.assertEqual(self.gh.targets(event), [0])
        self.assertEqual(self.gh.current(None), Plan(None, A, "ready", 123, 1))
        self.assertEqual(self.gh.current(41).state, "waiting")
        self.replies.run.update(head_branch="other")
        self.assertEqual(self.gh.targets(event), [])
        self.assertEqual(self.gh.current(None).state, "waiting")

    def test_retarget_and_reused_fork_branch(self):
        self.replies.pull["base"]["ref"] = "other"
        self.assertEqual(self.gh.current(41), CLOSED)
        self.replies.pull["base"]["ref"] = "main"
        self.replies.runs = []
        self.assertEqual(self.gh.current(41).state, "waiting")
        # The same branch and commit also belonged to an older, now closed PR.
        self.replies.runs.append(dict(self.replies.run, created_at="2026-01-14T23:59:59Z"))
        self.assertEqual(self.gh.current(41).state, "waiting")
        self.replies.runs.append(self.replies.run)
        self.assertEqual(self.gh.current(41), READY)

    def test_stale_run_and_partial_retry(self):
        for field in (dict(head_sha=B), dict(head_repository=None), dict(head_branch="other"),
                      dict(path=".github/workflows/unrelated.yml"), dict(pull_requests=[{"number": 42}])):
            self.replies.runs = [dict(self.replies.run, **field)]
            self.assertEqual(self.gh.current(41).state, "waiting")
        self.replies.runs = [dict(self.replies.run, id=501, status="in_progress"), self.replies.run]
        self.assertEqual(self.gh.current(41).state, "waiting")
        self.replies.runs[0].update(status="completed", conclusion="cancelled")
        self.assertEqual(self.gh.current(41).state, "failed")
        self.replies.runs.pop(0)
        self.replies.jobs[0]["conclusion"] = "skipped"
        self.assertEqual(self.gh.current(41).state, "failed")
        self.replies.jobs.pop(0)
        self.assertEqual(self.gh.current(41).state, "failed")
        self.replies.pull["base"]["ref"] = "another"
        self.assertEqual(self.gh.current(41), CLOSED)
        self.replies.pull["state"] = "closed"
        self.assertEqual(self.gh.current(41), CLOSED)

    def test_immutable_artifact_and_single_regular_file(self):
        for change in (dict(digest="sha256:" + A), dict(expired=True), dict(workflow_run=dict(id=1, head_sha=A)),
                       dict(workflow_run=dict(id=123, head_sha=B)), dict(name="surfaces-123-2-" + A)):
            self.replies.art = dict(GitReplies().art, **change)
            with self.assertRaises(DeliveryError):
                self.gh.download(READY)
        for rows in [[("../surfaces.json", b"ignored")], [("surfaces.json", b"ok"), ("tool.py", b"0")],
                     [("surfaces.json", b"")]]:
            zipped = archive(rows)
            with self.assertRaises(DeliveryError):
                extract(zipped, "sha256:" + digest(zipped))

    def test_dispatch_only_accepts_a_number(self):
        self.assertEqual(self.gh.targets({"inputs": {"number": "41"}}), [41])
        for n in ("0", "-2", "../main", "1/2", "1\n", "x", "    41", "041"):
            with self.assertRaises(DeliveryError):
                self.gh.targets({"inputs": {"number": n}})

    def test_redirect_drops_token_and_refuses_other_origins(self):
        api = API("api.github.com", "synthetic")
        path = ROOT + "/actions/artifacts/19/zip"
        with patch("transport.get_bytes") as fetch:
            for url in ("http://a.blob.core.windows.net/x", "https://example.invalid/download",
                        "https://a.blob.core.windows.net.example.invalid/x", "https://a.blob.core.windows.net:8080/x"):
                fetch.return_value = (302, url, b"", "")
                with self.assertRaises(DeliveryError):
                    api.download(path)
            fetch.side_effect = [(302, "https://x.blob.core.windows.net/a?b=c", b"", ""),
                                 (200, None, b"data", "application/zip")]
            self.assertEqual(api.download(path), b"data")
            self.assertEqual(fetch.call_args[0], ("x.blob.core.windows.net", "/a?b=c", {}))

    def test_privileged_workflow_has_no_pr_checkout_or_shared_cache(self):
        workflows = SITE.parent / ".github" / "workflows"
        control = (workflows / "preview-delivery.yml").read_text()
        event = (workflows / "preview-lifecycle.yml").read_text()
        ci = (workflows / "ci.yml").read_text()
        self.assertIn("pull_request_target:", event)
        self.assertIn("workflow_run:", control)
        self.assertEqual(control.count("ref: " + "$" + "{{ github.sha }}"), 2)
        self.assertEqual(control.count("persist-credentials: false"), 2)
        self.assertIn("github.ref == 'refs/heads/main'", control)
        self.assertIn("actions/upload-artifact@", ci)
        self.assertIn("types: [opened, synchronize, reopened, edited]", ci)
        self.assertNotIn("secrets.", ci)
        for needle in ["uses:", "checkout@", "secrets.", "head.sha", "head.ref", "pull_request.title"]:
            self.assertNotIn(needle, event)
        for needle in ["pull_request_target:", "pull_request.head", "head_branch", "actions/cache", "production"]:
            self.assertNotIn(needle, control)


if __name__ == "__main__":
    main()
