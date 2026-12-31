"""One private hostname per pull request, separate from the shared review host."""
import json
from email.parser import BytesParser
from email.policy import default
import re
from uuid import uuid4

from bundle import target, digest
from transport import check, WORKER_LIMIT

DENY = b'export default {async fetch(){return new Response(null,{status:403,headers:{"Cache-Control":"private, no-store","X-Robots-Tag":"noindex"}})}};\n'


def upload(module, bindings, tag):
    check(0 < len(module) <= WORKER_LIMIT, "Check the compiled Worker size")
    meta = {"main_module": "index.mjs", "compatibility_date": "2026-12-01",
            "bindings": [{"type": "plain_text", "name": k, "text": v} for k, v in bindings.items()],
            "observability": {"enabled": False}, "tags": ["clauck-private", tag]}
    boundary = uuid4().hex.encode()
    parts = [b'--' + boundary, b'Content-Disposition: form-data; name="metadata"', b'', json.dumps(meta).encode(),
             b'--' + boundary, b'Content-Disposition: form-data; name="index.mjs"; filename="index.mjs"',
             b'Content-Type: application/javascript+module', b'', module, b'--' + boundary + b'--', b'']
    return b"\r\n".join(parts), "multipart/form-data; boundary=" + boundary.decode()


def downloaded_module(raw, content_type):
    if content_type.startswith("multipart/"):
        msg = BytesParser(policy=default).parsebytes(b"Content-Type: " + content_type.encode("ascii") +
                                                      b"\r\nMIME-Version: 1.0\r\n\r\n" + raw)
        files = [p for p in msg.iter_parts() if p.get_filename() == "index.mjs" or
                 p.get_param("name", header="content-disposition") == "index.mjs"]
        check(len(files) == 1, "Check the deployed module")
        return files[0].get_payload(decode=True)
    return raw


def identifier(value):
    check(type(value) is str and re.fullmatch("[a-f0-9-]{16,64}", value), "Check the provider ID")
    return value


class PrivateHost:
    def __init__(self, api, account, zone, reviewer, pr):
        self.api, self.pr = api, pr
        self.host, self.name = target(pr)
        self.a = "/accounts/" + identifier(account)
        self.z = "/zones/" + identifier(zone)
        self.zone, self.account = zone, account
        self.script = self.a + "/workers/scripts/" + self.name
        self.apps = self.a + "/access/apps"
        self.domains = self.a + "/workers/domains"
        self.title = ("Clauck · private PR %d" % pr) if pr else "Clauck · private staging"
        self.tag = "clauck-pr" if pr else "clauck-staging"
        check(re.fullmatch(r"[^\s@,*]+@[^\s@,*]+", reviewer), "Select a single reviewer")
        self.reviewer = reviewer

    def get(self, path, **query):
        return self.api.request("GET", path, query=query)

    def validate_zone(self):
        zone = self.get(self.z)
        check(zone.get("name") == "clauck.app" and zone["id"] == self.zone and
              zone["account"]["id"] == self.account and zone["status"] == "active", "Check the preview zone")
        routes = self.get(self.z + "/workers/routes")
        check(not any(row.get("script") == self.name or self.host in row["pattern"] or
                      "*.clauck.app" in row["pattern"] for row in routes), "Review existing Worker routes")

    def application(self, create=False, guard=None):
        providers = [p for p in self.get(self.a + "/access/identity_providers") if p["type"] == "onetimepin"]
        check(len(providers) == 1, "Check the reviewer identity provider")
        pin = providers[0]["id"]
        matches = []
        for existing in self.get(self.apps, per_page=100):
            domains = [existing.get("domain")] + [x.get("uri") for x in existing.get("destinations") or []]
            if existing["name"] == self.title or any(u and (u.split("/")[0] in (self.host, "*.clauck.app"))
                                                     for u in domains):
                matches.append(existing)
        if not matches:
            if not create:
                return None
            body = dict(type="self_hosted", name=self.title, domain=self.host, app_launcher_visible=False,
                        session_duration="1h", allowed_idps=[pin], http_only_cookie_attribute=True,
                        options_preflight_bypass=False, allow_authenticate_via_warp=False, enable_binding_cookie=True,
                        policies=[dict(name=self.title + " owner", decision="allow", precedence=1,
                                       include=[{"email": {"email": self.reviewer}}], exclude=[], require=[])])
            guard()
            created = self.api.request("POST", self.apps, body=body)
            confirmed = self.application(False)
            check(confirmed and confirmed["id"] == created["id"], "Check the new Access application")
            return confirmed
        check(len(matches) == 1, "Check all matching Access applications")
        path = self.apps + "/" + identifier(matches[0]["id"])
        app = self.get(path)
        policies = self.get(path + "/policies")
        check(app["name"] == self.title and app["type"] == "self_hosted" and app["domain"] == self.host and
              all(d["uri"] == self.host for d in app.get("destinations") or []) and app.get("aud") and
              app.get("allowed_idps") == [pin] and not app.get("allow_authenticate_via_warp") and
              not app.get("options_preflight_bypass") and app.get("http_only_cookie_attribute") and
              app.get("session_duration") == "1h" and app.get("enable_binding_cookie"),
              "Check preview identity restrictions")
        check(len(policies) == 1 and policies[0]["decision"] == "allow" and
              policies[0]["include"] == [{"email": {"email": self.reviewer}}] and
              not policies[0].get("require") and not policies[0].get("exclude"), "Check reviewer-only access")
        return app

    def domain(self):
        hits = [d for d in self.get(self.domains, zone_id=self.zone)
                if d["service"] == self.name or d["hostname"] == self.host]
        if not hits:
            check(not self.get(self.z + "/dns_records", name=self.host), "Existing hostname needs review")
            return None
        d = hits[0]
        check(len(hits) == 1 and d["hostname"] == self.host and d["service"] == self.name
              and d["zone_id"] == self.zone and d["enabled"] is True and d["previews_enabled"] is False,
              "Check the selected hostname and aliases")
        return d

    def exists(self):
        return any(i["id"] == self.name for i in self.get(self.a + "/workers/scripts"))

    def worker(self, upload_result=None):
        settings = self.get(self.script + "/settings")
        check(set(settings.get("tags") or []) == {"clauck-private", self.tag} and
              all(t["type"] == "plain_text" and t["name"] in
                  {"CHANNEL","PREVIEW_HOST","PREVIEW_SURFACE","PREVIEW_AUD","STAGED_HASH","STAGED_REVISION"}
                  for t in settings.get("bindings") or []), "Refuse to change an unrelated Worker")
        options = self.get(self.script + "/subdomain")
        check(options["enabled"] is False and options["previews_enabled"] is False,
              "Disable both workers.dev and preview URLs")
        active = self.get(self.script + "/deployments")["deployments"][0]
        versions = active["versions"]
        check(len(versions) == 1 and versions[0]["percentage"] == 100, "Review split deployments first")
        version = identifier(versions[0]["version_id"])
        if upload_result is not None:
            # Some single-script PUTs return a compact version UUID under deployment_id.
            # A distinct deployment ID must identify the active deployment record.
            def normalized(value):
                return identifier(value).replace("-", "")
            uploaded = upload_result.get("version_id")
            deployed = upload_result.get("deployment_id")
            check(uploaded or deployed, "The upload has no identifier")
            if uploaded:
                check(normalized(uploaded) == normalized(version), "The serving version changed")
            if deployed:
                check(normalized(deployed) in {normalized(active["id"]), normalized(version)},
                      "The serving deployment changed")
        detail = self.get(self.script + "/versions/" + version)
        check(detail["id"] == version, "Check the currently serving version")
        active_bindings = detail["resources"]["bindings"]
        check(all(b["type"] == "plain_text" for b in active_bindings), "Check the active Worker bindings")
        bindings = {b["name"]: b["text"] for b in active_bindings}
        check(len(bindings) == len(active_bindings) and (not bindings or (
            set(bindings) == {"CHANNEL", "PREVIEW_HOST", "PREVIEW_SURFACE", "PREVIEW_AUD",
                              "STAGED_HASH", "STAGED_REVISION"} and
            bindings["CHANNEL"] == "private-preview" and bindings["PREVIEW_HOST"] == self.host and
            bindings["PREVIEW_SURFACE"] == "bundle")), "Refuse to change another preview")
        return version, bindings

    def verify_module(self, module):
        raw, mime = self.api.request("GET", self.script + "/content/v2", binary=True)
        check(downloaded_module(raw, mime) == module, "The deployed code differs from the review")

    def put(self, module, config):
        raw, mime = upload(module, config, self.tag)
        result = self.api.request("PUT", self.script, body=raw, content_type=mime)
        check(result["id"] == self.name, "Verify the selected Worker")
        self.api.request("POST", self.script + "/subdomain", body={"enabled": False, "previews_enabled": False})
        version, bindings = self.worker(result)
        check(bindings == config, "The serving bindings differ from the upload")
        self.verify_module(module)
        return version

    def prepare(self, guard):
        self.validate_zone()
        prior = self.domain()
        present = self.exists()
        check(not prior or present, "Check the existing domain owner")
        app = self.application(not prior and not present, guard)
        check(app, "Require reviewer protection before routing a host")
        if present:
            version, bindings = self.worker()
            check(not bindings or bindings["PREVIEW_AUD"] == app["aud"], "Check the active audience")
        if not prior:
            # Never attach an orphan that might still hold an earlier revision.
            guard()
            version = self.put(DENY, {})
            check(not self.domain() and self.application()["id"] == app["id"], "The target changed")
            guard()
            result = self.api.request("PUT", self.domains, body=dict(service=self.name, hostname=self.host,
                                      zone_id=self.zone, enabled=True, previews_enabled=False))
            prior = self.domain()
            check(prior and prior["id"] == result["id"], "Check the new hostname")
        return app, prior, version

    def deploy(self, plan, module, guard):
        check(self.pr == plan.pr, "Check the preview slot")
        guard()
        app, domain, version = self.prepare(guard)
        config = dict(CHANNEL="private-preview", PREVIEW_HOST=self.host, PREVIEW_SURFACE="bundle",
                      PREVIEW_AUD=app["aud"], STAGED_REVISION=plan.revision, STAGED_HASH=digest(module))
        current, active = self.worker()
        check(current == version, "A different Worker version is active")
        guard()
        if active == config:
            self.verify_module(module)
        else:
            current = self.put(module, config)
        check(self.domain()["id"] == domain["id"] and self.application(False)["aud"] == app["aud"]
              and self.worker() == (current, config), "Check live access and the active version")
        guard()
        return current

    def retire(self, guard):
        check(self.pr is not None, "Staging cannot be retired through a PR")
        self.validate_zone()
        domain, present = self.domain(), self.exists()
        app = self.application(False)
        if not (domain or present or app):
            return
        check(app and (present or not domain), "Check ownership before retirement")
        if present:
            version, bindings = self.worker()
            check(not bindings or bindings["PREVIEW_AUD"] == app["aud"], "Check the preview audience")
        if domain:
            guard()
            self.api.request("DELETE", self.domains + "/" + identifier(domain["id"]))
            check(not self.domain(), "Keep Access while the hostname is attached")
        if present:
            check(self.worker()[0] == version and not self.domain(), "A new deployment arrived")
            guard()
            self.api.request("DELETE", self.script)
            check(not self.exists(), "Keep Access until the Worker is gone")
        check(not self.domain() and not self.exists() and self.application(False)["id"] == app["id"],
              "Keep Access while any resource remains")
        guard()
        self.api.request("DELETE", self.apps + "/" + identifier(app["id"]))
        check(not self.application(False), "Check retirement")
