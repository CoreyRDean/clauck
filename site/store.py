"""Assemble only reviewed examples from the same release inventory as Studio."""
import json
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
PACKAGES = ROOT.parent / "contracts" / "packages"
sys.path.insert(0, str(PACKAGES))
import clauck_release as packages

INDEX_SHA = "70c8eb99d8bd0d6b7a9c2181112d7cbb3c8ef2e75a83da42c7c2f1f4fddba2c9"


def render_store(take, encode):
    raw_index = take(PACKAGES / "store.json")
    if packages.sha(raw_index) != INDEX_SHA:
        raise ValueError("Review the example inventory before including it")
    files = {"index.html": take(ROOT / "store.html"), "store.js": take(ROOT / "assets" / "store.js"),
             "store.css": take(ROOT / "assets" / "store.css")}
    for name in ("mark.svg", "surface.css", "review-link.js"):
        files[name] = take(ROOT / "assets" / name)
    for name in ("package-browser.js", "package-browser.css"):
        files[name] = take(PACKAGES / name)
    guidance = take(PACKAGES / "skills.json")
    if packages.sha(guidance) != "9a6c5f6db9e2fcd4b695eae4aa3c541f72b450e08a980cd0e78a0acbf0a7e75f":
        raise ValueError("Review the examples before including their instructions")
    items = []
    for row in json.loads(raw_index)["releases"]:
        name = row["file"]
        if (not re.fullmatch(r"[a-z0-9-]+-[0-9]+\.[0-9]+\.[0-9]+\.json", name) or name in files
                or row["state"] != "available"):
            raise ValueError("Unexpected preview package")
        raw = take(PACKAGES / "fixtures" / name)
        if packages.sha(raw) != row["sha256"]:
            raise ValueError("The package changed")
        doc, native = packages.read(raw, expected=row["digest"])
        if not all(row[key] == value for key, value in packages.report(doc).items()):
            raise ValueError("The description no longer matches the reviewed release")
        files[name] = raw
        skills = [ref for use in row["instances"] for ref in use["needs"]["skills"]]
        example = None
        if skills:
            first = skills[0]
            text = json.loads(guidance)[first["version"]]
            if (not all(s == first for s in skills) or row["license"] != "MIT"
                    or packages.sha(text.encode()) != first["digest"]):
                raise ValueError("The example skill has changed")
            example = dict(first, text=text, ready=False)
        items.append(dict(row, skill=example, title=native["name"], bytes=len(raw),
                          receipt={"pin": packages.pin(native)}, fileText=raw.decode("utf-8"), document=doc))
    files["inventory.js"] = ("window.clauckPackages = " + encode({"items": items}) + ";\n").encode()
    return files
