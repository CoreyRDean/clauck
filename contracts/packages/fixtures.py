"""Reproducible public examples for the proposed release format. No model runs."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = "https://garden.example.invalid"
VERSION = "1.0.0"
FORMAT = "clauck-release-1"
SKILL = "Write a short, concrete heading using only the supplied text.\n"
UPDATE = "Write a short, concrete heading. Keep the spelling of plant names.\n"


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def point(name, type_, **extra):
    return dict(id=name, type=type_, **extra)


def node(name, label, kind, x, y=160, out="text", **config):
    return dict(id=name, label=label, kind=kind, x=x, y=y, out=out, config=config)


def wire(a, b, port="", kind="text"):
    return {"from": a, "to": b, "port": port or a, "type": kind, "when": "always"}


def entry(title, name, version, kind, nodes, edges, locks=None):
    inputs = [point(n["id"], n["out"], required=True) for n in nodes if n["kind"] == "input"]
    outputs = [point(nodes[-1]["id"], nodes[-1]["out"])]
    return dict(identity=dict(source=SOURCE, namespace="seed-library", name=name, version=version, kind=kind),
                license=dict(id="MIT", notice=(ROOT.parents[1] / "LICENSE").read_text(encoding="utf-8")),
                runtime=dict(graph=1, features=["text"]), ports=dict(inputs=inputs, outputs=outputs),
                needs=dict(effects=[], model=None, tools=[], connections=[], skills=[], secrets=[]),
                locks=locks or {},
                graph=dict(format=1, version=version, name=title, nodes=nodes, edges=edges, packages={}))


def cog(agent=False, version=VERSION, connected=False):
    start = node("note", "Garden note", "input", 60, required=True)
    if not agent:
        return entry("Clean a label", "clean-label", version, "cog",
                     [start, node("clean", "Trim spaces", "script", 330, op="trim", arg="")],
                     [wire("note", "clean")])
    skill = dict(id="studio/label-style", origin=SOURCE, version=version,
                 digest=sha((SKILL if version == VERSION else UPDATE).encode()), dependencies=[])
    config = dict(instructions=[dict(id=skill["id"], digest=skill["digest"])], tools=[])
    action = node("heading", "Write a heading", "agent", 330, out="object", fields=["title"],
                  prompt="Write one heading for the garden note.", access=config)
    result = entry("Garden heading", "garden-heading", version, "cog", [start, action],
                   [wire("note", "heading")])
    result["runtime"]["features"] = ["agent", "text"]
    result["needs"].update(skills=[skill], effects=["model"],
                           model=dict(features=["structured", "text"], context=2048))
    if connected:
        result["identity"]["name"] = "feed-heading"
        result["graph"]["name"] = "Heading with feed context"
        result["needs"]["effects"].append("read-service")
        result["needs"]["model"]["features"].append("tools")
        tool = dict(name="list_items", digest=sha(b"sample list_items contract"), effect="read")
        result["needs"]["connections"] = [dict(slot="feed", capability="feed-reader", tools=[tool])]
    return result


def bundle(root, *dependencies):
    return dict(format=FORMAT, root=sha(encode(root)),
                members={sha(encode(r)): r for r in (root,) + dependencies})


def pair(child):
    agent = child["needs"]["model"] is not None
    output = child["ports"]["outputs"][0]["type"]
    release = sha(encode(child))
    native = sha(encode(child["graph"]))
    nodes = []
    edges = []
    for label, key, source, y in [("Seed", "seed", "first", 60), ("Harvest", "harvest", "second", 280)]:
        nodes.append(node(source, label + " note", "input", 60, y, required=True))
        nodes.append(node(key, label + (" heading" if agent else " label"), "cycle", 330, y, output, pin=native))
        edges.extend([wire(source, key, "note"), wire(key, "pair", kind=output)])
    nodes.append(node("pair", "Both results", "script", 600, out="object", op="collect", arg=""))
    parent = entry("Two garden headings" if agent else "Two garden labels",
                   "garden-headings" if agent else "garden-labels", child["identity"]["version"],
                   "cycle", nodes, edges, {"seed": release, "harvest": release})
    return bundle(parent, child)


def examples():
    for agent in (False, True):
        for version in ([VERSION, "1.1.0"] if agent else [VERSION]):
            child = cog(agent, version)
            for packaged in (bundle(child), pair(child)):
                name = packaged["members"][packaged["root"]]["identity"]["name"]
                yield name + "-" + version + ".json", encode(packaged)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, help="Write examples to an empty folder instead of checking them")
    args = cli.parse_args()
    for filename, body in examples():
        file = (args.out or ROOT / "fixtures") / filename
        if args.out:
            with file.open("xb") as stream:
                stream.write(body)
        elif file.read_bytes() != body:
            raise SystemExit("Fixture changed: " + filename)
        print(filename, sha(body))
