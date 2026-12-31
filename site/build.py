"""Build three independent private surfaces without a network or third-party packages."""
import argparse
from base64 import b64encode
import hashlib
import json
import os
from pathlib import Path
import re
import sys

SITE = Path(__file__).resolve().parent
FIXTURE = SITE.parent / "contracts" / "lessons" / "title"
sys.path.insert(0, str(SITE))
from guides import GUIDES
from capture import KITS, GRAPH_ID, TITLE_SHA

LESSON = ("title.json", "inputs.json", "empty.json")
PLANT_FILES = {
    "plant-labels-1.0.0.json": "1d49cbc05332aebf9664810b3656b7b585889ab2c0c3106eea29e96d8a6a4415",
    "plant-labels-2.0.0.json": "e1bfc228ee780219719a79a53fe3b60bb12eca1d315161d631cc06a890c766b0",
}
MEDIA_FILES = ("title-tour.mp4", "tour-poster.png", "label-tour.mp4", "label-poster.png",
               "reader-tour.mp4", "reader-poster.png", "plant-tour.mp4", "plant-poster.png")
PLANT_CLIP = """<figure>
<video controls playsinline preload="metadata" poster="plant-poster.png" aria-label="Inspect and compare two versions of a local Cycle" aria-describedby="plantCaption">
<source src="plant-tour.mp4" type="video/mp4">
</video>
<figcaption id="plantCaption">1 min 9 sec · Silent with on-screen instructions · Studio 0.1.63, build 64 · Sample packages and a simulated lost reply</figcaption>
</figure>"""
READER_CLIP = """<figure>
<video controls playsinline preload="metadata" poster="reader-poster.png" aria-label="Review a reader, save a version and undo" aria-describedby="readerCaption">
<source src="reader-tour.mp4" type="video/mp4">
</video>
<figcaption id="readerCaption">1 min 10 sec · Silent with on-screen instructions · Studio 0.1.62, build 63 · Sample files and simulated picker</figcaption>
</figure>"""
LABEL_CLIP = """<figure>
<video controls playsinline preload="metadata" poster="label-poster.png" aria-label="Recover a changed package and rehearse Two garden labels" aria-describedby="labelCaption">
<source src="label-tour.mp4" type="video/mp4">
</video>
<figcaption id="labelCaption">1 min 4 sec · Silent with on-screen instructions · Store preview and Studio 0.1.60, build 61 · Isolated example</figcaption>
</figure>"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def take(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular file named " + path.name)
    return path.read_bytes()


def reader_exercise():
    """One reviewed graph and twelve synthetic notes. No local inputs."""
    import io
    import zipfile
    graph = take(FIXTURE.parent / "reader" / "reader-example.json")
    if digest(graph) != "ba4b9c0645bd9b18937912e34855164632da85b14f30b076147991e4fed0e410":
        raise ValueError("Review the reader example graph")
    entries = {"reader-example.json": graph}
    for plot in range(1, 7):
        for index, name in enumerate(("Growth", "Rainfall"), start=1):
            entries[f"Plot {plot}/{name}.md"] = (
                f"Synthetic garden notes for plot {plot}, sample {index}.").encode("utf-8")
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        for name, data in entries.items():
            part = zipfile.ZipInfo(name)
            part.create_system = 3
            part.external_attr = 0o100644 << 16
            archive.writestr(part, data)
    return content.getvalue()


def render(surface, media):
    """Both targets can roll independently. Each keeps its matching offline guides."""
    if surface == "store":
        from store import render_store
        return render_store(take, encode)
    docs = surface == "docs"
    if surface not in ("site", "docs"):
        raise ValueError("Unknown surface")
    ref = json.loads(take(SITE / "reference.json"))
    if ref["graph"] != GRAPH_ID or ref["titleSha"] != TITLE_SHA:
        raise ValueError("Review the lesson reference")
    if [(r["version"], (r["build"], r["cli"], r["runner"])) for r in ref["editions"]] != list(KITS.items()):
        raise ValueError("Review the selected preview versions")
    files = {name: take(FIXTURE / name) for name in LESSON}
    if (digest(files["title.json"]) != TITLE_SHA or
            json.loads(files["inputs.json"]) != {"title": " Herb garden "} or
            json.loads(files["empty.json"]) != {"title": "   "}):
        raise ValueError("Unexpected fixture")
    for name, expected in PLANT_FILES.items():
        package = take(FIXTURE.parent / "labels" / name)
        if digest(package) != expected:
            raise ValueError("Review the plant label example")
        files[name] = package
    files["reader-exercise.zip"] = reader_exercise()
    script = take(SITE / "check_title.py.in").decode()
    script = script.replace("@@RUNNERS@@", encode({v: info[2] for v, info in KITS.items()}))
    script = script.replace("@@FIXTURES@@", encode({name: digest(files[name]) for name in LESSON}))
    compile(script, "check_title.py", "exec")
    files["check_title.py"] = script.encode()
    files["LICENSE.txt"] = take(FIXTURE / "LICENSE")
    for name in ("surface.css", "surface.js", "mark.svg", "review-link.js"):
        files[name] = take(SITE / "assets" / name)
    store = "../store/index.html" if docs else "store/index.html"
    templates = dict(GUIDES)
    catalog = dict(templates["catalog"])
    catalog["body"] = catalog["body"].replace("@@STORE@@", store)
    # Keep the step-by-step instructions available in a text-only build.
    catalog["body"] = catalog["body"].replace("<!-- label-recording -->", LABEL_CLIP if media is not None else "")
    templates["catalog"] = catalog
    compare = dict(templates["compare"])
    compare["body"] = compare["body"].replace("<!-- plant-recording -->", PLANT_CLIP if media is not None else "")
    templates["compare"] = compare
    tools = dict(templates["tools"])
    tools["body"] = tools["body"].replace("<!-- reader-recording -->", READER_CLIP if media is not None else "")
    templates["tools"] = tools
    if media is None:
        topic = dict(templates["tour"])
        topic["body"] = "<p>Recording in preparation. <a href=\"#examples\">Try the example</a>.</p>" + topic["body"].split("</figure>", 1)[1]
        templates["tour"] = topic
    else:
        pins = json.loads(take(SITE / "media.json"))
        if set(pins) != set(MEDIA_FILES):
            raise ValueError("Check the media list before building the preview")
        for name in MEDIA_FILES:
            data = take(media / name)
            if digest(data) != pins[name]:
                raise ValueError("Review the recording before including it")
            files[name] = data
    public_ref = {k: ref[k] for k in ("editions", "commands", "actions", "mcp", "titleSha", "graph")}
    # Local previews have opaque file origins. Embed only these verified lesson
    # bytes so browsers can save them without reading another local file.
    public_ref["localDownloads"] = {name: b64encode(files[name]).decode("ascii")
                                    for name in (*LESSON, *PLANT_FILES, "check_title.py")}
    files["edition.js"] = ("window.titleWorkshop = " + encode(public_ref) + ";\n").encode()
    files["topics.js"] = ("window.workshopGuides = " + encode(templates) + ";\n").encode()
    page = take(SITE / "shell.html").decode()
    landing = "" if docs else take(SITE / "landing.html").decode()
    page = page.replace("@@LANDING@@", landing).replace("@@HOME@@", "../index.html" if docs else "")
    page = page.replace("@@GUIDE@@", "").replace("@@SURFACE@@", surface)
    if not docs:
        page = page.replace('<a href="#support">Platform support</a>', '<a href="docs/index.html#guide">Open docs</a>\n<a href="#support">Platform support</a>')
    page = page.replace('<a href="#support">Platform support</a>',
                        '<a href="' + store + '">Store preview</a>\n<a href="#support">Platform support</a>')
    if "@@" in page or "@@" in script:
        raise ValueError("Unresolved placeholder")
    allowed = set(GUIDES) | {"main", "home", "examples"}
    for part in [page] + [t["body"] for t in templates.values()]:
        for href in re.findall(r'href="([^"]*)"', part):
            if (href.split("/")[0].removeprefix("#") in allowed and href.startswith("#")):
                continue
            if href in files or href == store or href in {"https://github.com/CoreyRDean/clauck", "../index.html#home",
                                         "../index.html#examples", "docs/index.html#guide"}:
                continue
            raise ValueError("Unknown page link " + href)
    files["index.html"] = page.encode()
    return files


def build(destination, media, targets):
    if destination.exists() or destination.is_symlink():
        raise ValueError("Use a new output directory")
    outputs = {name: render(name, media) for name in targets}
    destination.mkdir(mode=0o700)
    for surface, files in outputs.items():
        path = destination / surface if surface != "site" else destination
        if path != destination:
            path.mkdir(mode=0o700)
        identity = {"format": 1, "surface": surface, "channel": "private-preview",
                    "recording": surface != "store" and media is not None, "files": {k: digest(v) for k, v in files.items()}}
        for name, data in files.items():
            with (path / name).open("xb") as f:
                f.write(data)
        receipt = (encode(identity) + "\n").encode()
        (path / "release.json").write_bytes(receipt)
        print(surface, digest(receipt), len(files))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--surface", choices=("site", "docs", "store", "both", "all"), default="all")
    assembly = cli.add_mutually_exclusive_group(required=True)
    assembly.add_argument("--media", type=Path, help="Directory with the reviewed recordings and posters")
    assembly.add_argument("--draft", action="store_true", help="Make an offline proof before recording")
    args = cli.parse_args()
    group = {"all": ("site", "docs", "store"), "both": ("site", "docs")}
    build(args.destination, args.media, group.get(args.surface, (args.surface,)))
