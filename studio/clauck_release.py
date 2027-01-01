"""Read proposed clauck-release-1 packages without installing or executing them.

A verified digest binds bytes. Only a separate source record can bind an owner.
The preview accepts a constrained subset of Studio graph format 1. Keep the full
native validator on the import path. Never infer grants from package metadata.
"""
import hashlib
import json
import re
from pathlib import Path

FORMAT = "clauck-release-1"
LIMIT = 2_000_000  # Studio graph format 1, also enforced after expansion
VERSION = r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}"
LABEL = r"[a-z0-9][a-z0-9_-]{0,62}"
PORT = r"[A-Za-z][A-Za-z0-9_-]{0,47}"
PIN = r"[a-f0-9]{64}"
HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
ORIGIN = r"https://(?:" + HOST_LABEL + r"\.)+[a-z][a-z0-9-]*[a-z0-9]"
TYPES = ("text", "object", "number", "boolean", "array")
TOOLS = ("list_sources", "read_source", "search_sources")


class InvalidPackage(ValueError):
    """Diagnostics never contain user-provided values."""


def require(ok, why="Unsupported or malformed package field."):
    if not ok:
        raise InvalidPackage(why)


def shape(obj, keys):
    require(type(obj) is dict and set(obj) == set(keys.split()))


def match(value, pattern=LABEL):
    require(type(value) is str and re.fullmatch(pattern, value))


def valid_text(value, limit):
    require(type(value) is str and value.strip() and len(value) <= limit and
            not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", value))


def origin(value):
    match(value, ORIGIN)
    require(len(value) <= 261 and len(value.rsplit(".", 1)[-1]) <= 63)


def names(values, allowed):
    require(type(values) is list and all(type(x) is str and x in allowed for x in values))
    require(values == sorted(set(values)))


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pin(value):
    return sha(encode(value))


def key(identity):
    shape(identity, "source namespace name kind version")
    origin(identity["source"])
    match(identity["namespace"])
    match(identity["name"])
    match(identity["version"], VERSION)
    require(identity["kind"] in ("cog", "cycle"))
    return tuple(identity[k] for k in ("source", "namespace", "name", "kind", "version"))


def _object(pairs):
    out = dict(pairs)
    require(len(out) == len(pairs), "Duplicate package field.")
    return out


def _bad_number(_):
    raise InvalidPackage("Use only integers in a package.")


def _integer(value):
    require(len(value) <= 16)
    number = int(value)
    require(abs(number) <= 9007199254740991)
    return number


def _decode(data):
    require(type(data) is bytes and 0 < len(data) <= LIMIT, "Check the Studio package size.")
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=_object, parse_int=_integer,
                     parse_float=_bad_number, parse_constant=_bad_number)
    require(type(obj) is dict and obj.get("format") == FORMAT,
            "Unsupported package format. Keep the file and check the reader version.")
    shape(obj, "format root members")
    require(data == encode(obj), "Use the original canonical package bytes.")
    return obj


def _skills(skills):
    require(type(skills) is list)
    seen, folded = {}, set()
    refs = []
    for row in skills:
        shape(row, "id origin version digest dependencies")
        origin(row["origin"])
        match(row["id"], r"studio/[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
        match(row["version"], VERSION)
        match(row["digest"], PIN)
        name = row["id"]
        # Dependency-first order gives one exact binding for the whole closure.
        names(row["dependencies"], seen)
        require(name.casefold() not in folded, "Conflicting skill pins.")
        seen[name] = row
        folded.add(name.casefold())
        refs.append(dict(id=name, digest=row["digest"]))
    return refs


def _needs(needs, agent):
    shape(needs, "effects model tools connections skills secrets")
    names(needs["tools"], TOOLS)
    refs = _skills(needs["skills"])
    require(type(needs["connections"]) is list and type(needs["secrets"]) is list)
    slots = set()
    effects = set()
    for row in needs["connections"]:
        shape(row, "slot capability tools")
        match(row["slot"])
        match(row["capability"])
        require(row["slot"] not in slots and type(row["tools"]) is list and row["tools"])
        slots.add(row["slot"])
        used = set()
        for tool in row["tools"]:
            shape(tool, "name digest effect")
            match(tool["name"], PORT)
            match(tool["digest"], PIN)
            require(tool["name"] not in used and tool["effect"] in ("read", "write"))
            used.add(tool["name"])
            effects.add(tool["effect"] + "-service")
    declarations = set()
    for row in needs["secrets"]:
        shape(row, "name purpose use consumer")
        match(row["name"], r"[A-Z][A-Z0-9_]{0,62}")
        valid_text(row["purpose"], 240)
        require(row["use"] in ("required", "when-used") and row["consumer"] in slots)
        require(row["name"] not in declarations)
        declarations.add(row["name"])
    model = needs["model"]
    if agent is None:
        require(model is None and not any((needs["tools"], refs, slots, needs["secrets"])))
    else:
        shape(model, "features context")
        names(model["features"], ("image", "structured", "text", "tools"))
        require("structured" in model["features"] and "text" in model["features"])
        require(type(model["context"]) is int and model["context"] > 0)
        require(agent["access"] == {"instructions": refs, "tools": needs["tools"]},
                "The Agent access and declared pins differ.")
        effects.add("model")
        if needs["tools"]:
            effects.add("read-originals")
        if needs["secrets"]:
            effects.add("secret")
        if slots or needs["tools"]:
            require("tools" in model["features"], "A tool-capable model is required.")
    require(needs["effects"] == sorted(effects), "The declared effects do not match the Cog.")


def _check_node(n):
    shape(n, "id label kind x y out config")
    match(n["id"], PORT)
    valid_text(n["label"], 160)
    require(n["out"] in TYPES and all(type(n[a]) is int and abs(n[a]) <= 100000 for a in ("x", "y")))
    config = n["config"]
    kind = n["kind"]
    if kind == "input":
        require(config == {} or (type(config) is dict and set(config) == {"required"} and
                                 config["required"] is True and n["out"] == "text"))
    elif kind == "cycle":
        shape(config, "pin")
        match(config["pin"], PIN)
    elif kind == "script":
        shape(config, "op arg")
        require(config["op"] in ("lower", "upper", "trim", "collect") and config["arg"] == "",
                "This transform needs a different package reader.")
    elif kind == "agent":
        shape(config, "prompt fields access")
        valid_text(config["prompt"], LIMIT)
        fields = config["fields"]
        require(type(fields) is list and 1 <= len(fields) <= 50 and n["out"] == "object")
        for field in fields:
            match(field, PORT)
        require(len(set(fields)) == len(fields))
    else:
        raise InvalidPackage("The reader cannot check this node type. Keep the original.")


def _ports(definition, children):
    """Require a topologically ordered graph and an explicit result."""
    native = definition["graph"]
    nodes = native["nodes"]
    ids = {n["id"]: n for n in nodes}
    require(len(ids) == len(nodes) and len({i.casefold() for i in ids}) == len(ids),
            "Two steps share a name.")
    inputs, actions, outputs = [], [], []
    incoming = {i: {} for i in ids}
    used = set()
    order = {name: i for i, name in enumerate(ids)}
    require(type(native["edges"]) is list and len(native["edges"]) <= 512)
    for edge in native["edges"]:
        shape(edge, "from to port type when")
        a, b, port = edge["from"], edge["to"], edge["port"]
        match(port, PORT)
        require(a in ids and b in ids and order[a] < order[b] and edge["when"] == "always" and
                edge["type"] == ids[a]["out"] and port not in incoming[b], "Check port types and routes.")
        incoming[b][port] = edge["type"]
        used.add(a)
    for ident, n in ids.items():
        kind = n["kind"]
        config = n["config"]
        wires = incoming[ident]
        if kind == "input":
            require(not wires and ident in used)
            inputs.append(dict(id=ident, type=n["out"], required=config.get("required", False)))
            continue
        require(wires, "An action is missing its input.")
        actions.append(n)
        if kind == "cycle":
            ports = children[ident]["ports"]
            require(wires == {p["id"]: p["type"] for p in ports["inputs"]} and
                    n["out"] == ports["outputs"][0]["type"], "A dependency port changed.")
        if kind == "script":
            if config["op"] == "collect":
                require(n["out"] == "object")
            else:
                require(list(wires.values()) == ["text"] and n["out"] == "text")
        if ident not in used:
            outputs.append(dict(id=ident, type=n["out"]))
    require(inputs and len(outputs) == 1 and
            encode(definition["ports"]) == encode(dict(inputs=inputs, outputs=outputs)),
            "The declared inputs or output do not match the graph.")
    is_cog = definition["identity"]["kind"] == "cog"
    if is_cog:
        require(len(actions) == 1 and not children, "A Cog contains exactly one action.")
    else:
        require(all(n["kind"] != "agent" for n in actions), "Pin each Agent as a Cog.")
    agent = actions[0]["config"] if is_cog and actions[0]["kind"] == "agent" else None
    features = ["agent", "text"] if agent else ["text"]
    require(encode(definition["runtime"]) == encode(dict(graph=1, features=features)),
            "This reader cannot meet the declared runtime.")
    _needs(definition["needs"], agent)


def _expand(doc):
    members = doc["members"]
    root = doc["root"]
    match(root, PIN)
    require(type(members) is dict and 0 < len(members) <= 256)
    claimed = {}
    kinds = {}
    used = set()
    for digest, item in members.items():
        match(digest, PIN)
        require(digest == pin(item), "Content changed. Restore the exact release.")
        shape(item, "identity license runtime ports needs locks graph")
        coordinate = key(item["identity"])
        require(claimed.setdefault(coordinate, digest) == digest, "Version collision.")
        require(kinds.setdefault(coordinate[:3], coordinate[3]) == coordinate[3],
                "This package name already identifies another kind.")
        terms = item["license"]
        shape(terms, "id notice")
        match(terms["id"], r"[A-Za-z0-9][A-Za-z0-9.+-]{0,63}")
        require(terms["id"].lower() not in {"none", "unlicensed", "noassertion"}, "Missing license.")
        valid_text(terms["notice"], LIMIT)
        g = item["graph"]
        shape(g, "format name version nodes edges packages")
        valid_text(g["name"], 120)
        require(type(g["format"]) is int and g["format"] == 1 and g["version"] == coordinate[-1]
                and g["packages"] == {} and type(g["nodes"]) is list and 1 <= len(g["nodes"]) <= 256)
        for n in g["nodes"]:
            _check_node(n)
        refs = {n["id"] for n in g["nodes"] if n["kind"] == "cycle"}
        require(type(item["locks"]) is dict and set(item["locks"]) == refs, "The dependency lock is incomplete.")
        for locked in item["locks"].values():
            match(locked, PIN)
    fuel = 256
    layouts = {}

    def expand(digest, ancestry):
        nonlocal fuel
        require(digest in members, "Missing pinned release. Restore it without substituting another version.")
        item = members[digest]
        used.add(digest)
        g = item["graph"]
        fuel -= len(g["nodes"])
        require(fuel >= 0 and len(ancestry) < 8 and g["name"] not in ancestry,
                "This release exceeds Studio's expansion budget or repeats an ancestor.")
        children = {}
        native = {}
        size = len(encode(g))
        for n in g["nodes"]:
            if n["kind"] != "cycle":
                continue
            lock = item["locks"][n["id"]]
            body, count, child_pin = expand(lock, ancestry + (g["name"],))
            require(n["config"]["pin"] == child_pin, "A native dependency was replaced.")
            if child_pin not in native:
                size += count + 67 + int(bool(native))
                require(size <= LIMIT, "The expanded graph exceeds Studio's byte limit.")
                native[child_pin] = body
            children[n["id"]] = members[lock]
        _ports(item, children)
        value = dict(g, packages=native)
        gid = pin(value)
        require(layouts.setdefault((g["name"], g["version"]), gid) == gid, "Conflicting graph versions.")
        return value, size, gid

    native, size, graph_id = expand(root, ())
    require(used == set(members), "Unreferenced package data.")
    require(size == len(encode(native)), "The expanded size changed.")
    return native, graph_id


def read(data, *, expected=None, validate=None):
    """Inspect exact package bytes. Callers supply any trusted root and native checks."""
    try:
        doc = _decode(data)
        if expected is not None:
            require(doc["root"] == expected, "The selected pin changed.")
        graph, graph_id = _expand(doc)
        if validate is not None:
            validate(graph)
            require(pin(graph) == graph_id, "Native inspection changed the graph.")
        return doc, graph
    except InvalidPackage:
        raise
    except (ValueError, KeyError, TypeError, OverflowError, UnicodeError, RecursionError, IndexError):
        raise InvalidPackage("Cannot verify this package. Keep the original file.") from None


def uses(doc):
    """Per-instance requirements. Do not deduplicate two uses of one Cog."""
    def walk(digest, path):
        item = doc["members"][digest]
        if item["identity"]["kind"] == "cog":
            yield path or ".", digest, item
        for step, locked in sorted(item["locks"].items()):
            yield from walk(locked, (path + "/" if path else "") + step)
    return walk(doc["root"], "")


def report(doc):
    item = doc["members"][doc["root"]]
    return dict(identity=item["identity"], digest=doc["root"], license=item["license"]["id"],
                ports=item["ports"], dependencies=item["locks"],
                instances=[dict(path=path, digest=ref, needs=child["needs"]) for path, ref, child in uses(doc)])


def subset(doc, digest):
    """Serialise one pinned dependency with its own closure and no sibling content."""
    selected = {}

    def add(ref):
        item = doc["members"][ref]
        if ref not in selected:
            selected[ref] = item
            for dep in item["locks"].values():
                add(dep)
    add(digest)
    return encode(dict(format=FORMAT, root=digest, members=selected))


def main():
    import argparse
    import os
    import stat

    cli = argparse.ArgumentParser(description="Inspect an offline release without installing or running it.")
    cli.add_argument("file", type=Path)
    cli.add_argument("--pin", help="Exact root from an independent source")
    args = cli.parse_args()
    try:
        if args.file.is_symlink() or not args.file.is_file():
            raise InvalidPackage("Select a regular package file.")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(args.file, flags), "rb") as f:
            require(stat.S_ISREG(os.fstat(f.fileno()).st_mode), "Select a regular package file.")
            doc, _ = read(f.read(LIMIT + 1), expected=args.pin)
    except OSError:
        cli.error("The local package is unreadable.")
    except InvalidPackage as exc:
        cli.error(str(exc))
    print(json.dumps(dict(status="inspected", publisherVerified=False, release=report(doc)), indent=2))


if __name__ == "__main__":
    main()
