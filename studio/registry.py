"""Private, opt-in graph registry. Validate data without running any node."""

import argparse
import base64
import contextlib
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

import graph as model
import privacy


LIMIT = 1_000_000
NAME = r"[a-z0-9][a-z0-9_-]{0,62}"
LOGIN = r"[A-Za-z0-9][A-Za-z0-9-]{0,38}"
REPO = LOGIN + r"/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}"
VERSION = r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}"
COMMIT = r"[0-9a-f]{40}"
DIGEST = r"[0-9a-f]{64}"
ENTRY = {"name", "version", "commit", "sha256", "license", "revoked"}


class RegistryError(Exception):
    pass


def require(ok, message="Invalid registry data"):
    if not ok:
        raise RegistryError(message)


def match(pattern, value):
    require(isinstance(value, str) and re.fullmatch(pattern, value),
            "Invalid identifier or pin")
    return value


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result


def finite(value):
    number = float(value)
    require(math.isfinite(number), "Invalid JSON number")
    return number


def decode(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=finite, parse_float=finite)
    except (ValueError, RecursionError):
        raise RegistryError("Invalid UTF-8 JSON") from None


def graph(raw, expected):
    require(len(raw) <= LIMIT and hashlib.sha256(raw).hexdigest() == expected,
            "Graph size or SHA-256 mismatch")
    require(isinstance(decode(raw), dict), "Expected a JSON object")
    return raw


def screen(value):
    try:
        privacy.screen(value)
    except privacy.Sensitive:
        raise RegistryError("Possible credential in catalog material") from None


def compatible(raw, version):
    """Inspect only the Studio definition and its transitive embedded pins."""
    try:
        definition = model.loads(raw)
        screen(definition)
        model.validate(definition)
    except (TypeError, KeyError, OverflowError, ValueError, RecursionError):
        # A validator diagnostic can echo untrusted private content.
        raise RegistryError("Unsupported graph or dependency") from None
    require(definition['version'] == version, "Graph and catalog version differ")
    return definition


def materialize(args, raw, item, record, source, head, revision):
    """Export a previously reviewed standalone definition with its provenance."""
    require(type(revision) is int and revision > 0, "Unknown consumer revision")
    screen([args.namespace, args.consumer, source, record, head, item])
    definition = compatible(raw, item["version"])
    require(args.commit == item["commit"] and args.sha256 == item["sha256"],
            "Select the reviewed pin")
    args.output.mkdir(mode=0o700)
    destination = args.output / "graph.json"
    with destination.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    require(read_file(destination) == raw, "Graph copy failed readback")
    copy = dict(format="copy-v1", namespace=args.namespace, consumer=args.consumer,
                repo_id=source["repo_id"], repository=source["repo"], pin=record, revision=revision,
                checked_catalog=head, definition=model.digest(definition),
                effects=model.effects(definition), untrusted=True)
    save(args.output / "source.json", copy)
    return copy


def entry(item, staged=False):
    screen(item)
    require(isinstance(item, dict) and set(item) == (ENTRY - {"commit"} if staged else ENTRY))
    match(NAME, item["name"])
    match(VERSION, item["version"])
    if not staged:
        match(COMMIT, item["commit"])
    match(DIGEST, item["sha256"])
    require(type(item["revoked"]) is bool)
    notice = item["license"]
    require(isinstance(notice, str) and notice.strip() and len(notice) <= 4096
            and not re.search(r"[\x00\ud800-\udfff]", notice)
            and notice.strip().lower() not in ("none", "unlicensed", "noassertion"),
            "Missing license notice")
    return item["name"], item["version"]


def catalog(data):
    require(isinstance(data, dict) and set(data) == {"format", "packages"}
            and data["format"] == "registry-v1" and isinstance(data["packages"], list))
    result = {}
    for item in data["packages"]:
        key = entry(item)
        require(key not in result, "Conflicting package versions")
        result[key] = item
    return result


def api(endpoint):
    # Use the active stored github.com account. Never select or switch accounts.
    require(not any(key in os.environ for key in ("GH_TOKEN", "GITHUB_TOKEN")),
            "Token overrides are unsupported")
    try:
        response = subprocess.run(
            ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=30, check=True, env=dict(os.environ, GH_PROMPT_DISABLED="1",
                                             GH_NO_UPDATE_NOTIFIER="1", GH_PAGER="cat"))
    except (OSError, subprocess.SubprocessError):
        raise RegistryError("GitHub read failed. Check existing personal access") from None
    return decode(response.stdout)


def identity(value, key, pattern):
    require(isinstance(value, dict) and type(value.get("id")) is int and value["id"] > 0)
    return match(pattern, value.get(key)).lower(), value["id"]


def verify_source(source):
    account = api("user")
    require(identity(account, "login", LOGIN) == (source["login"], source["user_id"])
            and account.get("type") == "User", "Personal identity mismatch")
    repo = api("repos/" + source["repo"])
    require(identity(repo, "full_name", REPO) == (source["repo"], source["repo_id"])
            and repo.get("private") is True and repo.get("visibility") == "private",
            "Expected the registered private repository")


def content(source, path, commit):
    prefix = "repos/" + source["repo"]
    result = api(prefix + "/contents/" + path + "?ref=" + match(COMMIT, commit))
    require(isinstance(result, dict) and result.get("type") == "file"
            and result.get("path") == path and result.get("encoding") == "base64"
            and type(result.get("size")) is int and 0 < result["size"] <= LIMIT
            and isinstance(result.get("content"), str))
    try:
        raw = base64.b64decode(result["content"].replace("\n", ""), validate=True)
    except ValueError:
        raise RegistryError("Invalid file encoding") from None
    header = ("blob %d\0" % len(raw)).encode()
    require(len(raw) == result["size"] and
            hashlib.sha1(header + raw).hexdigest() == result.get("sha"),
            "Git blob mismatch")
    return raw


def catalog_head(source):
    heads = api("repos/" + source["repo"] + "/commits?per_page=1")
    require(isinstance(heads, list) and len(heads) == 1 and isinstance(heads[0], dict))
    return match(COMMIT, heads[0].get("sha"))


def confirm_read(source, head):
    verify_source(source)
    require(catalog_head(source) == head, "Registry changed during read. Review again")


def discover(source):
    verify_source(source)
    head = catalog_head(source)
    return head, catalog(decode(content(source, "registry.json", head)))


def fetch(source, item):
    require(not item["revoked"], "Package revoked")
    commit = item["commit"]
    info = api("repos/" + source["repo"] + "/git/commits/" + commit)
    require(isinstance(info, dict) and info.get("sha") == commit,
            "Commit unavailable or mismatched")
    path = "packages/{name}/{version}.json".format(**item)
    return graph(content(source, path, commit), item["sha256"])


def private_dir(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and not info.st_mode & 0o077, "Use a private directory owned by you")


def read_file(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        require(stat.S_ISREG(os.fstat(f.fileno()).st_mode), "Expected regular file")
        raw = f.read(LIMIT + 1)
        require(len(raw) <= LIMIT, "File too large")
        return raw


def save(path, data):
    raw = json.dumps(data, indent=2, sort_keys=True).encode() + b"\n"
    require(len(raw) <= LIMIT, "Lock file too large")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


@contextlib.contextmanager
def locked(root):
    private_dir(root)
    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(root / ".lock", flags, 0o600), "r+") as handle:
        require(stat.S_ISREG(os.fstat(handle.fileno()).st_mode))
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def validate(state, namespace):
    require(isinstance(state, dict) and set(state) ==
            {"format", "namespace", "source", "revoked", "pins"}
            and state["format"] == "lock-v1" and state["namespace"] == namespace
            and type(state["revoked"]) is bool and isinstance(state["pins"], dict))
    source = state["source"]
    require(isinstance(source, dict) and set(source) == {"login", "user_id", "repo", "repo_id"})
    match(LOGIN, source["login"])
    match(REPO, source["repo"])
    for key in ("user_id", "repo_id"):
        require(type(source[key]) is int and source[key] > 0)
    seen = {}
    for consumer, history in state["pins"].items():
        match(NAME, consumer)
        require(isinstance(history, list) and history)
        for record in history:
            require(isinstance(record, dict) and set(record) == {"catalog", "package"})
            match(COMMIT, record["catalog"])
            item = record["package"]
            key = entry(item)
            require(not item["revoked"] and seen.setdefault(key, item) == item,
                    "Version changed. Use a new version")
            require(item["name"] == history[0]["package"]["name"],
                    "Consumer already pins another package")


def stage(args):
    require(args.authorized_redistribution is True, "Distribution permission required")
    require(args.file.suffix == ".json", "Expected .json file")
    raw = graph(read_file(args.file), match(DIGEST, args.sha256))
    item = dict(name=args.name, version=args.version, license=args.license,
                sha256=args.sha256, revoked=False)
    entry(item, staged=True)
    compatible(raw, item['version'])
    args.output.mkdir(mode=0o700)
    directory = args.output / "packages" / args.name
    directory.mkdir(parents=True)
    with (directory / (args.version + ".json")).open("xb") as handle:
        handle.write(raw)
    save(args.output / "entry.json", item)
    return item


def register(args):
    source = dict(login=match(LOGIN, args.login).lower(), repo=match(REPO, args.repo).lower(),
                  user_id=args.user_id, repo_id=args.repo_id)
    state = dict(format="lock-v1", namespace=args.namespace, source=source,
                 revoked=False, pins={})
    validate(state, args.namespace)
    verify_source(source)
    return state


def online(args, state, path):
    source = state["source"]
    require(not state["revoked"], "Subscription revoked")
    require(match(LOGIN, args.login).lower() == source["login"], "Wrong account")
    if args.command == "discover":
        head, items = discover(source)
        confirm_read(source, head)
        return dict(catalog=head, packages=list(items.values()), untrusted=True)

    consumer = match(NAME, args.consumer)
    history = state["pins"].setdefault(consumer, [])
    if args.command == "pin":
        key = match(NAME, args.name), match(VERSION, args.version)
        match(COMMIT, args.commit)
        match(DIGEST, args.sha256)
    else:
        require(history, "Unknown consumer")
        index = args.revision if args.command == "rollback" else len(history)
        require(1 <= index <= len(history), "Unknown revision")
        previous = history[index - 1]["package"]
        key = entry(previous)

    head, items = discover(source)
    item = items.get(key)
    require(item and not item["revoked"], "Package missing or revoked")
    if args.command == "pin":
        require(item["license"] == args.accept_license, "License notice changed")
        require(item["commit"] == args.commit and item["sha256"] == args.sha256,
                "Catalog does not match requested pin")
    else:
        require(item == previous, "Catalog changed since pin")
    record = dict(catalog=head, package=item)
    if args.command not in ("inspect", "copy"):
        history.append(record)
        validate(state, args.namespace)
    raw = fetch(source, item)
    compatible(raw, item["version"])
    confirm_read(source, head)
    if args.command == "copy":
        return materialize(args, raw, item, history[-1], source, head, len(history))
    if args.command == "inspect":
        return dict(untrusted=True, source=source, pin=history[-1], revision=len(history),
                    checked_catalog=head, text=raw.decode("utf-8"))
    save(path, state)
    return dict(consumer=consumer, revision=len(history), pin=record, untrusted=True, repo_id=source["repo_id"])


def run(args):
    if args.command == "stage":
        return stage(args)
    namespace = match(NAME, args.namespace)
    path = args.root / (namespace + ".lock.json")
    with locked(args.root):
        if args.command == "subscribe":
            require(not os.path.lexists(path), "Namespace already registered")
            state = register(args)
            save(path, state)
            return state
        state = decode(read_file(path))
        validate(state, namespace)
        if args.command == "remove":
            path.unlink()
            return {"removed": True}
        if args.command == "status":
            return state
        if args.command == "revoke":
            state["revoked"] = True
            save(path, state)
            return {"revoked": True}
        return online(args, state, path)


def parser():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", type=Path, default=Path.home() / ".clauck-registries")
    commands = cli.add_subparsers(dest="command", required=True)
    for name in ("subscribe", "discover", "pin", "inspect", "copy", "rollback", "status",
                 "revoke", "remove", "stage"):
        sub = commands.add_parser(name, allow_abbrev=False)
        if name != "stage":
            sub.add_argument("namespace")
        if name in ("subscribe", "discover", "pin", "inspect", "copy", "rollback"):
            sub.add_argument("--login", required=True)
        if name == "subscribe":
            sub.add_argument("repo")
            sub.add_argument("--user-id", required=True, type=int)
            sub.add_argument("--repo-id", required=True, type=int)
        if name in ("pin", "inspect", "copy", "rollback"):
            sub.add_argument("consumer")
        if name in ("pin", "stage"):
            sub.add_argument("name")
            sub.add_argument("version")
            sub.add_argument("--sha256", required=True)
        if name == "copy":
            sub.add_argument("output", type=Path)
            sub.add_argument("--sha256", required=True)
        if name in ("pin", "copy"):
            sub.add_argument("--commit", required=True)
        if name == "pin":
            sub.add_argument("--accept-license", required=True, metavar="NOTICE")
        if name == "rollback":
            sub.add_argument("revision", type=int)
        if name == "stage":
            sub.add_argument("file", type=Path)
            sub.add_argument("output", type=Path)
            sub.add_argument("--license", required=True)
            sub.add_argument("--authorized-redistribution", required=True, action="store_true")
    return cli


def main(argv=None):
    try:
        result = run(parser().parse_args(argv))
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
        return 0
    except RegistryError as error:
        print(str(error), file=sys.stderr)
    except OSError:
        print("Local file unavailable or unsafe", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
