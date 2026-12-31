"""Build a local rollback candidate from two independently recorded staging artifacts."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bundle import compile_worker, digest, pack, read, require, SURFACES, unpack


def restore(current, previous, surface, current_hash, previous_hash):
    require(surface in SURFACES and digest(current) == current_hash and digest(previous) == previous_hash,
            "Check both independently recorded artifact hashes and the selected surface")
    for raw in (current, previous):
        compile_worker(raw, pr=None, revision="local-" + digest(raw))
    picked = unpack(current)
    older = unpack(previous)
    require(picked[surface] != older[surface], "The two editions already match")
    picked[surface] = older[surface]
    combined = pack(picked)
    revision = "local-" + digest(combined)
    module = compile_worker(combined, pr=None, revision=revision, state="rollback")
    return combined, module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("surface", choices=SURFACES)
    parser.add_argument("current", type=Path)
    parser.add_argument("current_hash")
    parser.add_argument("previous", type=Path)
    parser.add_argument("previous_hash")
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()
    result, module = restore(read(args.current), read(args.previous), args.surface,
                             args.current_hash, args.previous_hash)
    args.output_directory.mkdir(mode=0o700)
    for name, data in (("surfaces.json", result), ("index.mjs", module)):
        with (args.output_directory / name).open("xb") as stream:
            stream.write(data)
        print(name, digest(data))
    for key, item in unpack(result).items():
        print(key, item["id"])


if __name__ == "__main__":
    main()
