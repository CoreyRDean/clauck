"""Compile trusted private routing around inert files from an isolated build."""
import argparse
from base64 import b64decode, b64encode
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
SURFACES = ("site", "docs", "store")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml",
         ".mp4": "video/mp4", ".png": "image/png", ".zip": "application/zip",
         ".txt": "text/plain; charset=utf-8", ".py": "text/plain; charset=utf-8"}
MARKER = b"/* APPROVED_PREVIEW */ null"
STATES = {"ready": "Ready for review", "waiting": "Checks are running",
          "failed": "Checks did not pass", "rollback": "Previous build restored"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def pack(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def read(path):
    require(not path.is_symlink() and path.is_file(), "Expected a regular file")
    return path.read_bytes()


def pin(data):
    return digest(pack(data) + b"\n")


def unpack(raw):
    value = json.loads(raw)
    require(type(value) is dict and pack(value) == raw, "Use the canonical bundle, without duplicate keys")
    return value


def target(pr):
    if pr is None:
        return "preview.clauck.app", "clauck-stage-review"
    require(type(pr) is int and pr > 0 and len(str(pr)) <= 18, "Check the PR number")
    return "pr-%s-preview.clauck.app" % pr, "clauck-review-pr-%s" % pr


def manifest(surface, files, recording):
    return dict(channel="private-preview", files=files, format=1, recording=recording, surface=surface)


def capture(root, approved=None):
    """Run without credentials. Only the fixed output tree travels."""
    result = {}
    require(root.is_dir() and not root.is_symlink(), "Check the preview root")
    for key in SURFACES:
        folder = root if key == "site" else root / key
        require(folder.is_dir() and not folder.is_symlink(), "Check the preview directory")
        raw = read(folder / "release.json")
        if approved is not None:
            require(approved[key] == digest(raw), "The approved receipt changed")
        receipt = json.loads(raw)
        require(set(p.name for p in folder.iterdir()) ==
                set(receipt["files"]) | {"release.json"} | ({"docs", "store"} if key == "site" else set()),
                "Review every file")
        encoded = {}
        for name, value in receipt["files"].items():
            valid_name(name)
            data = read(folder / name)
            require(digest(data) == value, "A file changed after the build")
            encoded[name] = b64encode(data).decode("ascii")
        require(raw == pack(manifest(key, receipt["files"], receipt["recording"])) + b"\n",
                "Check release format and destination")
        result[key] = dict(id=digest(raw), recording=receipt["recording"], files=encoded)
    return pack(result)


def valid_name(name):
    require(type(name) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name)
            and ".." not in name and Path(name).suffix in TYPES and name != "release.json",
            "Unexpected file name or type")


def index(pr, revision, state, pages):
    label = "PR %s" % pr if pr else "Staging"
    source = "Local snapshot" if revision.startswith("local-") else "Commit"
    desc = "Only the selected snapshot is available here. Nothing is published."
    if pr:
        desc = "This preview includes unmerged code. Use sample inputs and inspect downloads before opening them."
    if not pages:
        desc = "The previous preview is hidden. Check the latest run on GitHub."
    elif state == "rollback":
        desc = "This is an earlier snapshot. Compare its revision before continuing."
    links = ""
    for key, name, copy in (("site", "Home", "Start a Title workshop"),
                            ("docs", "Guides", "Try a lesson or check a command"),
                            ("store", "Store", "Inspect a Cog or Cycle")):
        if pages:
            path = "/" if key == "site" else "/" + key + "/"
            links += (f'<a href="{path}"><span><strong>{name}</strong><small>{copy}</small></span>'
                      f'<span><code>{pages[key]["id"][:10]}</code> →</span></a>')
    nav = f'<nav aria-label="Review pages">{links}</nav>' if links else ""
    return (f'<!doctype html><html lang="en"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{label} · Clauck private preview</title><link href="/_preview.css" rel="stylesheet">'
            f'<main><header><strong>Clauck</strong><b>Private · {label}</b></header>'
            f'<h1>{STATES[state]}</h1><p>{desc}</p>{nav}'
            f'<small>{source}</small><code>{revision}</code></main></html>').encode()


def compile_worker(raw, *, pr, revision, state="ready"):
    """The trusted job uses only its own module and fixed metadata. Treat all PR bytes as data."""
    host, _ = target(pr)
    require(type(revision) is str and (re.fullmatch("[a-f0-9]{40}", revision) or
            (pr is None and raw is not None and revision == "local-" + digest(raw))),
            "Supply the exact commit or staging snapshot")
    require(state in STATES and (raw is None) == (state in ("waiting", "failed")),
            "Check the requested state and artifact")
    require(state != "rollback" or pr is None, "PRs always follow their current head")
    blobs = {}

    def file(name, data):
        valid_name(name)
        tag = digest(data)
        if tag not in blobs:
            blobs[tag] = b64encode(data).decode("ascii")
        suffix = Path(name).suffix
        return dict(pin=tag, size=len(data), type=TYPES[suffix], download=suffix in (".txt",".py",".json",".zip"))

    pages = None
    if raw is not None:
        contents = unpack(raw)
        require(set(contents) == set(SURFACES), "All three surfaces must match the revision")
        pages = {}
        for key, item in contents.items():
            require(type(item) is dict and set(item) == {"id", "recording", "files"} and
                    type(item["files"]) is dict and "index.html" in item["files"] and
                    type(item["recording"]) is bool, "Check the surface receipt")
            files = {}
            for name, value in item["files"].items():
                require(type(value) is str, "Expected base64 data")
                data = b64decode(value, validate=True)
                files[name] = file(name, data)
                require(blobs[files[name]["pin"]] == value, "Unexpected file encoding")
            pins = {name: meta["pin"] for name, meta in files.items()}
            expected = pin(manifest(key, pins, item["recording"]))
            require(expected == item["id"], "A release file changed")
            pages[key] = dict(id=expected, files=files, surface=key)

    html = index(pr, revision, state, pages)
    css = read(HERE / "preview.css")
    note = {"files": {"index.html": file("index.html", html), "preview.css": file("preview.css", css)},
            "id": digest(html)}
    module = read(HERE / "worker.mjs")
    require(module.count(MARKER) == 1, "Check the trusted worker template")
    meta = dict(surface="bundle", hostname=host, state=state, revision=revision,
                surfaces=pages, index=note, blobs=blobs)
    meta["id"] = digest(pack(meta))
    return module.replace(MARKER, pack(meta))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    payload = capture(args.root)
    with args.output.open("xb") as f:
        f.write(payload)
    print(digest(payload))
