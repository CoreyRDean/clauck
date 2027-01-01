"""Offline package examples for the authenticated Studio window.

The window reviews bundled pins and explicitly selected private files. No remote registry, model, tool
or profile is contacted. Keep the complete source alongside its native graph.
"""
import json
import os
from pathlib import Path
import stat

import agent_catalog
import clauck_release as packages
import graph
import privacy
import registry
import retention

HERE = Path(__file__).resolve().parent / "sample_store"
INDEX_SHA = "70c8eb99d8bd0d6b7a9c2181112d7cbb3c8ef2e75a83da42c7c2f1f4fddba2c9"
SKILLS_SHA = "9a6c5f6db9e2fcd4b695eae4aa3c541f72b450e08a980cd0e78a0acbf0a7e75f"
CHANGED = "The package changed. Reopen the store to review the current version."
CONFLICT = "The saved pin differs. Keep that copy and check its source before continuing."
SOURCE = "Offline store preview"


def _index():
    raw = registry.read_file(HERE / "store.json")
    graph.require(packages.sha(raw) == INDEX_SHA, CHANGED)
    return json.loads(raw)["releases"]


def _sample(row):
    raw = registry.read_file(HERE / row["file"])
    graph.require(packages.sha(raw) == row["sha256"], CHANGED)
    doc, native = packages.read(raw, expected=row["digest"], validate=graph.validate)
    privacy.screen(doc)
    graph.require(all(row[k] == v for k, v in packages.report(doc).items()), CHANGED)
    # Format 1 has no local profile or Secret binding. Never drop a requirement
    # in a conversion, even when the rest of the graph is supported.
    for _, _, member in packages.uses(doc):
        needs = member["needs"]
        graph.require(not (needs["connections"] or needs["secrets"] or needs["tools"]), CHANGED)
        if needs["model"]:
            graph.require(needs["model"] == {"features": ["structured", "text"], "context": 2048}
                          and row["identity"]["source"] == member["identity"]["source"], CHANGED)
    return raw, doc, native


def _receipt(row, native):
    identity = row["identity"]
    return dict(source=SOURCE, registry=identity["source"], namespace=identity["namespace"],
                name=identity["name"], version=identity["version"], kind=identity["kind"],
                pin=graph.digest(native), digest=row["digest"], sha256=row["sha256"],
                dependencies=row["dependencies"], license=row["license"])


def _storage(studio, row):
    # Reserve this name and version separately from any local graph title.
    key = packages.pin(row["identity"])
    return studio.home / "store-previews" / (key + ".json")


def _saved(studio, row, payload, native):
    path = _storage(studio, row)
    if os.path.lexists(path.parent):
        info = path.parent.lstat()
        graph.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077, CONFLICT)
    previous = os.path.lexists(path)
    if previous:
        graph.require(registry.read_file(path) == payload, CONFLICT)
    target = studio.library / (graph.digest(native) + ".json")
    if not os.path.lexists(target):
        return False
    graph.require(registry.read_file(target) == graph.encode(native), CONFLICT)
    return previous


def _skill(studio, row):
    # Only example guidance with redistribution rights is included in this app.
    # Never resolve a named reference by reading a local skill for this preview.
    refs = [v for use in row["instances"] for v in use["needs"]["skills"]]
    if not refs:
        return None
    ref = refs[0]
    raw = registry.read_file(HERE / "skills.json")
    graph.require(packages.sha(raw) == SKILLS_SHA and row["license"] == "MIT"
                  and ref["id"] == "studio/label-style" and not ref["dependencies"]
                  and ref["origin"] == row["identity"]["source"]
                  and all(s == ref for s in refs), CHANGED)
    text = json.loads(raw).get(ref["version"])
    graph.require(type(text) is str and packages.sha(text.encode()) == ref["digest"], CHANGED)
    try:
        ready = agent_catalog._version(studio.home, "label-style", ref["digest"])[1] == text
    except FileNotFoundError:
        ready = False
    return dict(ref, text=text, ready=ready)


def _review(studio, row):
    raw, doc, native = _sample(row)
    receipt = _receipt(row, native)
    payload = graph.encode(dict(receipt=receipt, package=doc))
    saved = _saved(studio, row, payload, native)
    skill = _skill(studio, row)
    preview = graph.digest([INDEX_SHA, str(studio.home.resolve()), receipt, saved, skill])
    info = dict(row, saved=saved, preview=preview, receipt=receipt, title=native["name"],
                bytes=len(raw), document=doc, skill=skill)
    return info, payload, native


FILE_SOURCE = "Private file"
BROKEN = "Studio could not verify a saved private release. Check the local copy."
UNSUPPORTED = "This package needs setup that a saved graph cannot preserve. Inspect it here without saving."
UNSAFE = "Studio cannot safely display this file. Keep the original and check its source."


def _file_bytes(data):
    import base64
    import binascii
    encoded = data["content"]
    graph.require(type(encoded) is str and len(encoded) <= 4 * ((packages.LIMIT + 2) // 3), UNSAFE)
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError(UNSAFE) from None
    graph.require(base64.b64encode(raw).decode("ascii") == encoded and
                  packages.sha(raw) == data["sha256"], CHANGED)
    return raw


def _local_bytes(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        info = os.fstat(f.fileno())
        graph.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                      and not info.st_mode & 0o077 and info.st_size <= packages.LIMIT, BROKEN)
        raw = f.read(packages.LIMIT + 1)
        graph.require(len(raw) == info.st_size, BROKEN)
        return raw


def _differences(older, current):
    """Compare the selected file with a saved root, including indirect uses."""
    left, right = (d["members"][d["root"]] for d in (older, current))
    labels = [("ports", "Inputs or result"), ("runtime", "Runtime"), ("locks", "Dependency pins")]
    changed = [label for key, label in labels if left[key] != right[key]]
    if any(left["graph"][k] != right["graph"][k] for k in ("name", "nodes", "edges")):
        changed.append("Graph or steps")

    def contracts(doc):
        items = doc["members"].values()
        return ({(i["identity"]["source"], i["identity"]["namespace"], i["identity"]["name"],
                  packages.pin(i["license"])) for i in items},
                {path: item["needs"] for path, _, item in packages.uses(doc)})

    old_terms, old_needs = contracts(older)
    new_terms, new_needs = contracts(current)
    if old_terms != new_terms:
        changed.append("Sources or licenses")
    if old_needs != new_needs:
        changed.append("Setup or Cog uses")
    return changed


def _history(directory, doc):
    # The raw package is the record, including pins of dependencies which
    # were never saved separately. The filename binds the entire file.
    if not os.path.lexists(directory):
        return [], False
    info = directory.lstat()
    graph.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077, BROKEN)
    current = [(packages.key(item["identity"]), digest) for digest, item in doc["members"].items()]
    family = packages.key(doc["members"][doc["root"]]["identity"])[:4]
    prior, conflict = [], False
    for path in directory.iterdir():
        if path.suffix != ".json":
            continue
        raw = _local_bytes(path)
        graph.require(packages.sha(raw) == path.stem, BROKEN)
        older, _ = packages.read(raw, validate=graph.validate)
        for digest, member in older["members"].items():
            prev = packages.key(member["identity"])
            for key, candidate in current:
                if key[:3] == prev[:3] and (key[3] != prev[3] or (key == prev and digest != candidate)):
                    conflict = True
            if prev[:4] == family and digest == older["root"] and digest != doc["root"]:
                prior.append(dict(version=prev[-1], digest=digest, license=member["license"]["id"],
                                  changes=_differences(older, doc)))
    prior.sort(key=lambda row: tuple(map(int, row["version"].split("."))), reverse=True)
    return prior, conflict


def _check_title(studio, native):
    import examples
    import unicodedata
    def key(g):
        return unicodedata.normalize("NFKC", g["name"]).strip().casefold(), g["version"]
    known = [*examples.library(), *studio.saved_graphs([])]
    if studio.initial:
        known.append(studio.initial)
    graph.require(all(key(g) != key(native) or g == native for g in known),
                  "A different local graph already uses this name and version. Keep the original or request another version.")


def _file_reasons(doc, conflict=False):
    reasons = []
    if conflict:
        reasons.append("A saved version or dependency already uses this identity with different contents.")
    reserved = {r["identity"]["source"] for r in _index()}
    if any(item["identity"]["source"] in reserved for item in doc["members"].values()):
        reasons.append("This file claims the example source. Use Match a download to check the exact file.")
    if any(not item["graph"]["name"].isprintable() or item["graph"]["name"].strip() != item["graph"]["name"]
           for item in doc["members"].values()):
        reasons.append("Ask for a package with clear, printable graph names.")
    # Graph format 1 does not retain arbitrary setup contracts. An untrusted
    # manifest never selects a model, local skill or tool on the user's behalf.
    if any(item["needs"]["effects"] for item in doc["members"].values()):
        reasons.append(UNSUPPORTED)
    return reasons


def _inspect_file(studio, raw):
    doc, native = packages.read(raw, validate=graph.validate)
    privacy.screen(doc)
    checksum = packages.sha(raw)
    row = dict(packages.report(doc), sha256=checksum)
    receipt = dict(_receipt(row, native), source=FILE_SOURCE)
    directory = studio.home / "private-releases"
    path = directory / (checksum + ".json")
    prior, conflict = _history(directory, doc)
    reasons = _file_reasons(doc, conflict)
    try:
        _check_title(studio, native)
    except ValueError as error:
        reasons.append(str(error))
    retained = os.path.lexists(path)
    if retained:
        graph.require(_local_bytes(path) == raw, BROKEN)
    target = studio.library / (receipt["pin"] + ".json")
    present = os.path.lexists(target)
    if present:
        graph.require(_local_bytes(target) == graph.encode(native), CONFLICT)
    preview = graph.digest([FILE_SOURCE, str(studio.home.resolve()), receipt, prior, reasons, retained, present])
    info = dict(row, title=native["name"], receipt=receipt, preview=preview, bytes=len(raw),
                saved=retained and present, prior=prior, reasons=reasons, document=doc)
    return info, path, native


def _private(studio, op, data):
    save = op == "store-save-file"
    graph.shape(data, "content sha256" + (" preview confirmed acceptLicense" if save else ""), "Package file")
    raw = _file_bytes(data)
    item, path, native = _inspect_file(studio, raw)
    if not save:
        return item
    graph.require(data["confirmed"] is True and data["acceptLicense"] is True and
                  not item["saved"] and not item["reasons"] and data["preview"] == item["preview"], CHANGED)
    with registry.locked(path.parent):
        latest, _, _ = _inspect_file(studio, raw)
        graph.require(latest["preview"] == data["preview"], CHANGED)
        if not os.path.lexists(path):
            retention.atomic(path, raw)
        graph.require(_local_bytes(path) == raw, BROKEN)
        pin = studio.save_graph(native, check=lambda: _check_title(studio, native))
        after, _, _ = _inspect_file(studio, raw)
        graph.require(after["saved"] and pin == item["receipt"]["pin"] and not after["reasons"], CONFLICT)
        return dict(graph=native, pin=pin, receipt=item["receipt"], skill=None)


def library_origins(studio):
    """Join receipts by saved content, never by title. No writes, registration or network."""
    import catalog

    rows, unavailable = [], 0
    invalid = (ValueError, TypeError, KeyError, OSError, RecursionError, OverflowError, registry.RegistryError)

    # Keep only identities while scanning. A conflict in a pinned dependency
    # disqualifies both releases even when only one root is still saved.
    kinds, versions, candidates = {}, {}, []

    def retained(row, native, label):
        receipt = _receipt(row, native)
        library = studio.versions.library
        catalog._private(library)
        graph.require(_local_bytes(library / (receipt["pin"] + ".json")) == graph.encode(native), CONFLICT)
        return dict(source=label, **{k: receipt[k] for k in
                                    ("pin", "registry", "namespace", "name", "version", "kind", "digest")})

    def local_file(path):
        raw = _local_bytes(path)
        checksum = packages.sha(raw)
        graph.require(path.name == checksum + ".json", BROKEN)
        doc, native = packages.read(raw, validate=graph.validate)
        keys = []
        for digest, member in doc["members"].items():
            key = packages.key(member["identity"])
            kinds.setdefault(key[:3], set()).add(key[3])
            versions.setdefault(key, set()).add(digest)
            keys.append(key)
        privacy.screen(doc)
        graph.require(not _file_reasons(doc), BROKEN)
        item = retained(dict(packages.report(doc), sha256=checksum), native, "Private file")
        candidates.append((item, keys))

    # A broken or older receipt must not hide ordinary saved Cycles or other packages.
    for directory in ("catalog", "private-releases", "store-previews"):
        root = studio.home / directory
        if not os.path.lexists(root):
            continue
        try:
            catalog._private(root)
            if directory == "store-previews":
                entries = {_storage(studio, row): row for row in _index()}
            for path in sorted(root.iterdir()):
                if path.name.startswith("."):
                    continue
                try:
                    if directory == "catalog":
                        rows.append(catalog.local_origin(studio, path, _local_bytes))
                    elif directory == "private-releases":
                        local_file(path)
                    else:
                        row = entries[path]
                        _, doc, native = _sample(row)
                        payload = graph.encode(dict(receipt=_receipt(row, native), package=doc))
                        graph.require(_local_bytes(path) == payload, CONFLICT)
                        rows.append(retained(row, native, "Store preview"))
                except invalid:
                    unavailable += 1
        except invalid:
            unavailable += 1
    for item, keys in candidates:
        if any(len(kinds[key[:3]]) > 1 or len(versions[key]) > 1 for key in keys):
            unavailable += 1
        else:
            rows.append(item)
    return dict(items=rows, unavailable=unavailable)


def request(studio, op, data):
    with studio.mutex:
        graph.require(not studio.stopping, "Studio is closing.")
        return _request(studio, op, data)


def _request(studio, op, data):
    try:
        if op in ("store-inspect", "store-save-file"):
            return _private(studio, op, data)
        if op == "store-list":
            graph.shape(data, "", "Store")
            items, unavailable = [], []
            for row in _index():
                try:
                    items.append(_review(studio, row)[0])
                except (ValueError, OSError, registry.RegistryError):
                    unavailable.append(row["identity"])
            return dict(source=SOURCE, items=items, unavailable=unavailable)
        graph.require(op in ("store-keep", "store-skill"), "Unknown store action.")
        graph.shape(data, "digest preview confirmed acceptLicense", "Keep package")
        graph.require(data["confirmed"] is True and data["acceptLicense"] is True,
                      "Review and accept this version and its license first.")
        item = next((r for r in _index() if r["digest"] == data["digest"]), None)
        graph.require(item is not None and item["state"] == "available", CHANGED)
        info, payload, native = _review(studio, item)
        graph.require(info["preview"] == data["preview"], CHANGED)
        if op == "store-skill":
            graph.require(info["saved"] and info["skill"], CHANGED)
        path = _storage(studio, item)
        with registry.locked(path.parent):
            info, payload, native = _review(studio, item)
            graph.require(info["preview"] == data["preview"], CHANGED)
            if op == "store-skill":
                skill = info["skill"]
                graph.require(info["saved"] and skill and not skill["ready"], CHANGED)
                agent_catalog.keep_version(studio.home, skill["id"], skill["digest"], skill["text"])
                graph.require(_skill(studio, item) == dict(skill, ready=True), CONFLICT)
                return dict(digest=item["digest"], skill=dict(skill, ready=True))
            if not os.path.lexists(path):
                retention.atomic(path, payload)
            graph.require(registry.read_file(path) == payload, CONFLICT)
            pin = studio.save_graph(native)
            graph.require(pin == info["receipt"]["pin"] and _saved(studio, item, payload, native), CONFLICT)
            updated = _review(studio, item)[0]
            graph.require(updated["saved"] and updated["skill"] == info["skill"], CHANGED)
            return dict(graph=native, pin=pin, receipt=info["receipt"],
                        skill=updated["skill"], preview=updated["preview"])
    except (OSError, registry.RegistryError):
        raise ValueError("Cannot verify the local package. Check Library and the store before trying again.") from None
