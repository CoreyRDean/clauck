"""Bound HTTPS transports for the private delivery job. No process or redirect inherits a token."""
import http.client
import json
import re
from urllib.parse import urlsplit, urlencode

# The preview compiles into one Worker. Check the final size again after assembly.
WORKER_LIMIT = 64 * 1024 * 1024


class DeliveryError(Exception):
    """Only fixed messages and numeric response codes may leave the controller."""


def check(condition, message):
    if not condition:
        raise DeliveryError(message)


def get_bytes(host, path, headers, *, method="GET", body=None, limit=WORKER_LIMIT):
    check(path.startswith("/") and not path.startswith("//"), "Check the API path")
    conn = http.client.HTTPSConnection(host, timeout=60)
    try:
        conn.request(method, path, headers=headers, body=body)
        r = conn.getresponse()
        raw = r.read(limit + 1)
        check(len(raw) <= limit, "Review the response size before deployment")
        return r.status, r.getheader("Location"), raw, r.getheader("Content-Type", "")
    finally:
        conn.close()


class API:
    def __init__(self, host, token):
        check(host in ("api.cloudflare.com", "api.github.com") and token.strip(), "Check deployment settings")
        self.host = host
        self.headers = {"Authorization": "Bearer " + token, "User-Agent": "clauck-private-delivery"}
        if host == "api.github.com":
            self.headers["Accept"] = "application/vnd.github+json"

    def request(self, method, path, *, body=None, query=None, content_type=None, binary=False):
        headers = dict(self.headers)
        if body is not None:
            headers["Content-Type"] = content_type or "application/json"
            if not content_type:
                body = json.dumps(body).encode()
        if query:
            path += "?" + urlencode(query)
        prefix = "/client/v4" if self.host == "api.cloudflare.com" else ""
        status, _, raw, content = get_bytes(self.host, prefix + path, headers, method=method, body=body)
        check(200 <= status < 300, "Provider rejected a request (HTTP %s). Check status before retrying" % status)
        if binary:
            return raw, content
        if status == 204:
            return None
        data = json.loads(raw)
        if not prefix:
            return data
        check(data.get("success") is True and not data.get("errors"), "Check provider state before retrying")
        info = data.get("result_info") or {}
        check((info.get("total_pages") or 1) <= 1, "Review all matching resources before changing a target")
        return data["result"]

    def download(self, path):
        check(self.host == "api.github.com" and re.fullmatch(
            r"/repos/CoreyRDean/clauck/actions/artifacts/[0-9]+/zip", path), "Unknown artifact origin")
        status, location, _, _ = get_bytes(self.host, path, self.headers)
        check(status == 302 and location, "Obtain a fresh artifact location")
        url = urlsplit(location)
        check(url.scheme == "https" and url.hostname and not url.username and not url.password and
              url.port in (None, 443) and not url.fragment and url.hostname.endswith((
                  ".blob.core.windows.net", ".githubusercontent.com", ".actions.githubusercontent.com")),
              "Review the artifact host")
        # The signed URL is for one artifact. Never log it or forward GitHub credentials.
        path = url.path + (("?" + url.query) if url.query else "")
        status, _, data, _ = get_bytes(url.hostname, path, {})
        check(status == 200, "Artifact download failed")
        return data
