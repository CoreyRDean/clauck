"""Package one reviewed preview. This command has no cloud or deployment step."""
import argparse
from base64 import b64encode
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from build import digest, encode, render, take

TYPES = {".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
         ".json": "application/json", ".py": "text/plain; charset=utf-8",
         ".txt": "text/plain; charset=utf-8", ".zip": "application/zip", ".mp4": "video/mp4", ".png": "image/png"}
MARKER = b"/* APPROVED_PREVIEW */ null"


def reviewed(surface, directory, approved, media):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Use the original preview directory")
    expected = render(surface, media)
    receipt = take(directory / "release.json")
    if digest(receipt) != approved:
        raise ValueError("This is not the selected release")
    hashes = {k: digest(v) for k, v in expected.items()}
    manifest = {"format": 1, "surface": surface, "channel": "private-preview",
                "recording": surface != "store" and media is not None, "files": hashes}
    if receipt != (encode(manifest) + "\n").encode():
        raise ValueError("The selected release and the current source differ")
    extras = {p.name for p in directory.iterdir()} - expected.keys() - {"release.json"}
    if surface == "site" and extras <= {"docs", "store"}:
        for entry in extras:
            if (directory / entry).is_symlink() or not (directory / entry).is_dir():
                raise ValueError("Unexpected preview entry")
    elif extras:
        raise ValueError("Unexpected files in the reviewed preview")
    result = {}
    for name, data in sorted(expected.items()):
        if Path(name).name != name or take(directory / name) != data:
            raise ValueError("Preview file changed: " + name)
        ext = Path(name).suffix
        result[name] = {"data": b64encode(data).decode("ascii"), "size": len(data),
                        "type": TYPES[ext], "download": ext in (".py", ".json", ".txt")}
    return {"surface": surface, "id": approved, "files": result}


def assemble(surface, directory, approved, media, output):
    if output.exists() or output.is_symlink():
        raise ValueError("Use a new package directory")
    release = reviewed(surface, directory, approved, media)
    worker = take(HERE / "worker.mjs")
    config = take(HERE / "cloudflare.config.ts.in")
    if worker.count(MARKER) != 1 or config.count(b"@@SURFACE@@") != 1:
        raise ValueError("Unexpected template")
    package = {"index.mjs": worker.replace(MARKER, encode(release).encode()),
               "cloudflare.config.ts": config.replace(b"@@SURFACE@@", surface.encode())}
    lock = {"format": 1, "channel": "private-preview", "surface": surface,
            "release": approved, "files": {k: digest(v) for k, v in package.items()}}
    package["preview-lock.json"] = (encode(lock) + "\n").encode()
    output.mkdir(mode=0o700)
    for name, data in package.items():
        with (output / name).open("xb") as f:
            f.write(data)
    return digest(package["preview-lock.json"])


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("surface", choices=("site", "docs", "store"))
    cli.add_argument("directory", type=Path, help="Exact directory containing release.json")
    cli.add_argument("approved", help="SHA-256 of release.json from the separate review")
    cli.add_argument("output", type=Path)
    selection = cli.add_mutually_exclusive_group(required=True)
    selection.add_argument("--draft", action="store_true")
    selection.add_argument("--media", type=Path)
    args = cli.parse_args()
    print(assemble(args.surface, args.directory, args.approved, args.media, args.output))
