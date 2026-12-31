"""Run only on a trusted workflow from the upstream main branch."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bundle import compile_worker
from github_source import GitHub, PROJECT
from private_host import PrivateHost
from transport import API, check, DeliveryError, WORKER_LIMIT


class Changed(DeliveryError):
    pass


def reconcile(source, dest, pr):
    seen = set()
    while True:
        plan = source.current(pr)
        check(plan not in seen, "The target changed repeatedly. Refresh against its current head")
        seen.add(plan)

        def guard():
            if source.current(pr) != plan:
                raise Changed("A newer revision or decision arrived")

        def put(work, state):
            guard()
            module = compile_worker(work, pr=pr, revision=plan.revision, state=state)
            return dest.deploy(plan, module, guard)

        try:
            if plan.state == "retired":
                dest.retire(guard)
                guard()
                return {"number": pr, "state": "retired"}
            if pr is None and plan.state != "ready":
                return {"state": "staging unchanged", "revision": plan.revision}
            if plan.state == "ready":
                try:
                    raw = source.download(plan)
                    # Validate the artifact before provisioning or sending any of its contents.
                    module = compile_worker(raw, pr=pr, revision=plan.revision)
                    check(0 < len(module) <= WORKER_LIMIT, "Check the final Worker size")
                except Exception:
                    if pr is not None:
                        put(None, "failed")
                        source.report(plan, "failure")
                    raise
                version = dest.deploy(plan, module, guard)
                status = "success"
            else:
                version = put(None, plan.state)
                status = "pending" if plan.state == "waiting" else "failure"
            guard()
            source.report(plan, status)
            return dict(number=pr, revision=plan.revision, url=plan.url, version=version, state=plan.state)
        except Changed:
            # A superseding push can arrive during provider readback. Select only the live decision.
            continue


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("targets", "publish"))
    args = parser.parse_args()
    env = os.environ
    check(env["GITHUB_REPOSITORY"] == PROJECT and env["GITHUB_REF"] == "refs/heads/main" and
          env["GITHUB_WORKFLOW_REF"] == PROJECT + "/.github/workflows/preview-delivery.yml@refs/heads/main"
          and env["GITHUB_EVENT_NAME"] in ("workflow_run", "workflow_dispatch"),
          "Use the trusted workflow on main")
    gh = GitHub(API("api.github.com", env["GH_TOKEN"]))
    if args.action == "targets":
        ids = gh.targets(json.loads(Path(env["GITHUB_EVENT_PATH"]).read_bytes()))
        permitted = [n for n in ids if (n and env.get("PR_ENABLED") == "enabled") or
                     (n == 0 and env.get("STAGING_ENABLED") == "enabled")]
        with open(env["GITHUB_OUTPUT"], "a") as f:
            print("targets=" + json.dumps(permitted, separators=(",", ":")), file=f)
        return
    n = int(env["PREVIEW_NUMBER"])
    check(n >= 0 and env["CHANNEL"] == ("clauck-preview" if n else "clauck-staging"),
          "Check the protected environment")
    check(n or env["GITHUB_EVENT_NAME"] == "workflow_run", "Shared staging requires a push CI run")
    cf = PrivateHost(API("api.cloudflare.com", env["CF_TOKEN"]), env["CF_ACCOUNT"], env["CF_ZONE"],
                     env["PREVIEW_OWNER"], n or None)
    print(json.dumps(reconcile(gh, cf, n or None), sort_keys=True))


if __name__ == "__main__":
    try:
        run()
    except DeliveryError as issue:
        raise SystemExit(str(issue)) from None
    except Exception:
        raise SystemExit("Check active delivery and the provider response. Do not retry a write blindly.") from None
