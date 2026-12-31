"""In-memory responses for one preview. Fails any unexpected provider call."""
from email.parser import BytesParser
from email.policy import default
import json
from uuid import uuid4

from private_host import PrivateHost
from transport import DeliveryError

OWNER = "owner@example.invalid"


class Cloud:
    def __init__(self, pr=41):
        self.account, self.zone = uuid4().hex, uuid4().hex
        self.target = PrivateHost(self, self.account, self.zone, OWNER, pr)
        self.app = self.link = self.version = self.settings = None
        self.routes, self.dns, self.writes = [], [], []
        self.aliases = {"enabled": False, "previews_enabled": False}
        self.receipt = lambda version, deployment: dict(id=self.target.name, version_id=version, deployment_id=deployment)
        self.after_write = lambda op: None
        self.before = lambda method, path: None

    def changed(self, op, result=None):
        self.writes.append(op)
        self.after_write(op)
        return result

    def request(self, method, path, *, query=None, binary=False, body=None, content_type=None):
        t = self.target
        self.before(method, path)
        if method == "GET":
            if path == t.z:
                return dict(id=self.zone, account={"id": self.account}, name="clauck.app", status="active")
            if path == t.z + "/workers/routes":
                return self.routes
            if path == t.z + "/dns_records" and query == {"name": t.host}:
                return self.dns
            if path == t.a + "/access/identity_providers":
                return [{"type": "onetimepin", "id": "pin"}]
            if path == t.apps:
                return [self.app] if self.app else []
            if self.app and path == t.apps + "/" + self.app["id"]:
                return self.app
            if self.app and path == t.apps + "/" + self.app["id"] + "/policies":
                return self.app["policies"]
            if path == t.domains:
                return [self.link] if self.link else []
            if path == t.a + "/workers/scripts":
                return [{"id": t.name}] if self.version else []
            if self.version:
                if path == t.script + "/settings":
                    return self.settings
                if path == t.script + "/subdomain":
                    return self.aliases
                if path == t.script + "/deployments":
                    return {"deployments": [{"id": self.deployment, "versions": [{"version_id": self.version, "percentage": 100}]}]}
                if path == t.script + "/versions/" + self.version:
                    return {"id": self.version, "resources": self.settings}
                if binary and path == t.script + "/content/v2":
                    return self.raw, self.mime
        if method == "POST":
            if path == t.apps and not self.app:
                self.app = dict(body, id=str(uuid4()), aud=uuid4().hex)
                return self.changed("protect", self.app)
            if path == t.script + "/subdomain" and self.version:
                self.aliases = body
                return self.changed("disable aliases", body)
        if method == "PUT":
            if path == t.script and self.app:
                msg = BytesParser(policy=default).parsebytes(
                    b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body)
                meta, script = msg.iter_parts()
                self.settings = json.loads(meta.get_payload(decode=True))
                if self.settings["main_module"] != "index.mjs" or script.get_filename() != "index.mjs":
                    raise AssertionError("Check Worker entry point")
                self.raw, self.mime, self.version = body, content_type, str(uuid4())
                op = "deploy" if self.settings["bindings"] else "deny"
                self.deployment = str(uuid4())
                return self.changed(op, self.receipt(self.version, self.deployment))
            if path == t.domains and self.app and self.version and not self.link and not self.settings["bindings"]:
                self.link = dict(body, id=uuid4().hex)
                return self.changed("attach", self.link)
        if method == "DELETE":
            if self.link and path == t.domains + "/" + self.link["id"]:
                self.link = None
                return self.changed("detach")
            if self.version and path == t.script and not self.link and self.app:
                self.version = self.settings = None
                return self.changed("remove Worker")
            if self.app and path == t.apps + "/" + self.app["id"] and not self.link and not self.version:
                self.app = None
                return self.changed("remove Access")
        raise AssertionError((method, path))

    def interrupt(self, when):
        def once(op):
            if op == when:
                self.after_write = lambda op: None
                raise DeliveryError("Lost response after write")
        self.after_write = once
