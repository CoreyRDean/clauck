"""Compare a selected trusted Studio checkout with the proposed package examples."""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument("studio", type=Path, help="Trusted Studio source directory")
args = cli.parse_args()
sys.path.insert(0, str(args.studio.resolve()))
import graph
import registry
import portable
sys.path.insert(0, str(ROOT))
import clauck_release as release
import fixtures

def require(value, message):
    if not value:
        raise SystemExit(message)


def check():
    path = ROOT.parent / "lessons" / "title" / "title.json"
    raw = path.read_bytes()
    stamp = path.stat().st_mtime_ns
    digest = hashlib.sha256(raw).hexdigest()
    entry = dict(name="title", version="1.0.1", license="MIT", revoked=False,
                 commit="a" * 40, sha256=digest)
    catalog = dict(format="registry-v1", packages=[entry])
    record = registry.catalog(catalog)[("title", "1.0.1")]
    value = registry.compatible(registry.graph(raw, record["sha256"]), record["version"])
    require(graph.digest(value) == "172da3267d35581c3a87cb32e14b7d3de6160d10aa665ab701e54665a6227406",
            "Legacy graph changed")
    require(path.read_bytes() == raw and path.stat().st_mtime_ns == stamp, "Legacy package changed")
    print("Unchanged private registry-v1 control", digest)
    for name, reviewed in fixtures.examples():
        path = ROOT / "fixtures" / name
        body = path.read_bytes()
        require(body == reviewed, "Unexpected fixture")
        try:
            registry.compatible(body, "1.0.0")
        except registry.RegistryError as error:
            require("Unsupported" in str(error), "Expected unsupported graph")
        else:
            raise SystemExit("An older reader accepted a release as a bare graph")
        doc, material = release.read(body, validate=graph.validate)
        require(release.encode(doc) == body, "Failed a canonical round trip")
        top = doc["members"][doc["root"]]
        print(path.name, graph.digest(material))
        if top["identity"]["name"] == "garden-labels":
            example = portable.run(material, {"first": " Mint ", "second": " Basil "}, ephemeral=True)
            require(example[0] == 0 and example[1]["callLimit"] == 0 and
                    example[1]["outputs"] == {"pair": {"seed": "Mint", "harvest": "Basil"}},
                    "The portable label result changed")
            print("Offline labels", example[1]["outputs"])


if __name__ == "__main__":
    check()
