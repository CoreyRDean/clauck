"""Resolve deployment intent from the live base repository. No files from a PR are run here."""
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED
import re
import stat

from bundle import digest, target
from transport import check, WORKER_LIMIT

PROJECT = "CoreyRDean/clauck"
ROOT = "/repos/" + PROJECT
CI = "/actions/workflows/ci.yml/runs"
EXPECTED = {"check", "lint", "Check the private preview"}


def number(value):
    check(type(value) is int and 0 < value <= 2**63 - 1, "Check the numeric identifier")
    return value


def commit(value):
    check(type(value) is str and re.fullmatch("[a-f0-9]{40}", value), "Check the exact commit")
    return value


def belongs_to(run, pull):
    linked = run.get("pull_requests")
    if linked:
        return any(p["number"] == pull["number"] for p in linked)
    # GitHub omits PR links on some fork runs. Require the same live head, repo
    # and branch (checked by current), and exclude a previous PR on that branch.
    def created(value):
        stamp = datetime.fromisoformat(value["created_at"].replace("Z", "+00:00"))
        check(stamp.utcoffset() is not None, "Check the creation time")
        return stamp.astimezone(timezone.utc)
    return created(run) >= created(pull)


def extract(archive, expected):
    check(expected == "sha256:" + digest(archive), "The GitHub artifact digest changed")
    with ZipFile(BytesIO(archive)) as z:
        files = z.infolist()
        check(len(files) == 1, "Expected just the preview data")
        info = files[0]
        mode = stat.S_IFMT(info.external_attr >> 16)
        check(info.orig_filename == "surfaces.json" and mode in (0, stat.S_IFREG)
              and not info.flag_bits & 1 and info.compress_type in (ZIP_STORED, ZIP_DEFLATED)
              and 0 < info.file_size <= WORKER_LIMIT, "The preview archive is not a single data file")
        with z.open(info) as stream:
            data = stream.read(WORKER_LIMIT + 1)
        check(len(data) == info.file_size, "The preview file is incomplete")
        return data


@dataclass(frozen=True)
class Plan:
    pr: object
    revision: str
    state: str
    run: int = 0
    attempt: int = 0

    @property
    def url(self):
        return "https://" + target(self.pr)[0] + "/_preview"


class GitHub:
    def __init__(self, api):
        self.api = api

    def get(self, relative, **query):
        return self.api.request("GET", ROOT + relative, query=query)

    def targets(self, event):
        """Dispatch only numeric IDs. Zero denotes the separate main deployment."""
        if "workflow_run" not in event:
            selected = event["inputs"]["number"]
            check(re.fullmatch("[1-9][0-9]{0,17}", selected), "Select a pull request")
            return [number(int(selected))]
        run = event["workflow_run"]
        check(run["repository"]["full_name"] == PROJECT and run["path"] == ".github/workflows/ci.yml",
              "Check the triggering workflow")
        if run["event"] == "push":
            return [0] if run["head_branch"] == "main" else []
        if run["event"] != "pull_request":
            return []
        sha = commit(run["head_sha"])
        pulls = run.get("pull_requests") or self.get("/commits/" + sha + "/pulls", per_page=100)
        return sorted({number(p["number"]) for p in pulls if p["base"]["ref"] == "main" and
                       p["head"]["sha"] == sha and p["base"]["repo"]["id"] == run["repository"]["id"]})

    def current(self, pr):
        if pr is None:
            branch, event = "main", "push"
            sha = commit(self.get("/git/ref/heads/main")["object"]["sha"])
            repo = self.get("")["id"]
        else:
            pull = self.get("/pulls/%d" % number(pr))
            check(pull["number"] == pr and pull["base"]["repo"]["full_name"] == PROJECT, "Wrong base")
            sha = commit(pull["head"]["sha"])
            if pull["state"] == "closed" or pull["base"]["ref"] != "main" or not pull["head"]["repo"]:
                return Plan(pr, sha, "retired")
            check(pull["state"] == "open", "Confirm the current PR")
            repo, branch, event = pull["head"]["repo"]["id"], pull["head"]["ref"], "pull_request"
        runs = self.get(CI, head_sha=sha, event=event, per_page=100)
        check(runs["total_count"] == len(runs["workflow_runs"]), "Review all candidate runs")
        matches = [r for r in runs["workflow_runs"] if r["event"] == event and
                   r["repository"]["full_name"] == PROJECT and (r.get("head_repository") or {}).get("id") == repo and
                   r["path"] == ".github/workflows/ci.yml" and r["head_sha"] == sha and r["head_branch"] == branch and
                   (pr is None or belongs_to(r, pull))]
        if not matches:
            return Plan(pr, sha, "waiting")
        newest = max(matches, key=lambda item: number(item["id"]))
        run, attempt = number(newest["id"]), number(newest["run_attempt"])
        if newest["status"] != "completed":
            return Plan(pr, sha, "waiting", run, attempt)
        if newest["conclusion"] != "success":
            return Plan(pr, sha, "failed", run, attempt)
        jobs = self.get("/actions/runs/%d/attempts/%d/jobs" % (run, attempt), per_page=100)
        ok = (len(jobs["jobs"]) == jobs["total_count"] and EXPECTED <= {j["name"] for j in jobs["jobs"]} and
              all(j["conclusion"] == "success" for j in jobs["jobs"]))
        return Plan(pr, sha, "ready" if ok else "failed", run, attempt)

    def download(self, plan):
        check(plan.state == "ready" and plan.run and plan.attempt, "Check CI before downloading")
        name = "surfaces-%d-%d-%s" % (plan.run, plan.attempt, plan.revision)
        listing = self.get("/actions/runs/%d/artifacts" % plan.run, name=name, per_page=100)
        check(listing["total_count"] == len(listing["artifacts"]) == 1, "Get one matching artifact")
        item = listing["artifacts"][0]
        check(not item["expired"] and item["name"] == name and item["workflow_run"]["id"] == plan.run and
              item["workflow_run"]["head_sha"] == plan.revision and 0 < item["size_in_bytes"] <= WORKER_LIMIT,
              "Verify the artifact against this run and commit")
        url = ROOT + "/actions/artifacts/%d/zip" % number(item["id"])
        return extract(self.api.download(url), item["digest"])

    def report(self, plan, state):
        if plan.pr is None or plan.state == "retired":
            return
        words = {"success": "Private preview is ready", "pending": "Checking this revision",
                 "failure": "Preview unavailable. Check CI and review the delivery job."}
        self.api.request("POST", ROOT + "/statuses/" + commit(plan.revision),
                         body={"state":state, "target_url":plan.url, "context":"Clauck preview / PR %d" % plan.pr,
                               "description":words[state]})
