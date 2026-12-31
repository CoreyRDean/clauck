"""Verify both example client catalogs against the same in-process review."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "contracts" / "packages"
sys.path.insert(0, str(ROOT / "registry"))
from preview import Registry
import clauck_release as release
import fixtures


def build(studio):
    # Use only a trusted checkout or signed build, never code from a package.
    sys.path.insert(0, str(studio.resolve()))
    import graph
    import privacy

    site = Registry(fixtures.SOURCE, screen=privacy.screen, validate=graph.validate)
    try:
        site.set_fixture_role("seed-library", "studio", "maintainer")
        site.set_fixture_role("seed-library", "browser", "maintainer")
        site.set_fixture_role("seed-library", "reader", "reviewer")
        files = {}
        for i, (file, generated) in enumerate(fixtures.examples()):
            path = BASE / "fixtures" / file
            if path.is_symlink() or path.read_bytes() != generated:
                raise ValueError("Unexpected fixture")
            actor = ("studio", "browser")[(i % 2) ^ ((i // 2) % 2)]
            op = "release-" + str(i)
            review = site.preview(actor, generated, "public")
            site.submit(actor, op, generated, "public", review["review"], rights=True)
            site.decide("reader", actor, op, review["review"], accept=True)
            accepted = site.status(actor, op)
            if accepted["state"] != "accepted" or site.retrieve(accepted["digest"]) != generated:
                raise ValueError("Review did not round-trip")
            files[accepted["digest"]] = file
        index = site.public_index()
        if len(index) != len(files):
            raise ValueError("Index is incomplete")
        return dict(format="clauck-store-preview-1", source=site.origin,
                    releases=[dict(row, file=files[row["digest"]]) for row in index])
    finally:
        site.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("studio", type=Path, help="Trusted Studio source directory")
    cli.add_argument("--out", type=Path, help="New index path for review")
    args = cli.parse_args()
    target = BASE / "store.json"
    data = build(args.studio)
    encoded = (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    if args.out:
        with args.out.open("xb") as out:
            out.write(encoded)
    elif target.read_bytes() != encoded:
        raise SystemExit("Catalog differs from the reviewed release list")
    print(len(data["releases"]), release.sha(encoded))
