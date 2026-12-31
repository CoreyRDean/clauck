"""Build the offline Title workshop reference from trusted Studio kits."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile

BASE = Path(__file__).resolve().parent
FIXTURE = BASE.parent / "contracts" / "lessons" / "title"
TITLE = FIXTURE / "title.json"
TITLE_SHA = "f412e9fc606468b0df7ad0c9dfb7ce0492d26aab62ed051268e09a7c13c7706c"
GRAPH_ID = "172da3267d35581c3a87cb32e14b7d3de6160d10aa665ab701e54665a6227406"
KITS = {
    "0.1.64": (65, "3efb81837afcb9cd1c0eaae1039555be8a9848b2f4bcf6c1b7187b2a27bccd0f",
               "bbb74d66995f130aba9678a4243cbf24c7e6265ff0b7f3eef38288617284f130"),
    "0.1.63": (64, "8b12883876228b15485b040470bdedd3984b1b00638f443fa8fd247f022af38d",
               "b4486443df7791f92af8a08442863ff3bafa2e909ec27f6eb38a30614e22f721"),
    "0.1.62": (63, "5dbc47eb21516732fcf64a9a75745745c760cffa1fe32d8ea26cf88e34c0a47b",
               "36814dcfa88749b5d53eef21f0674cc6a892821e5a5ae55291ea05f3836b1672"),
    "0.1.61": (62, "d0cef852bf5c373faea84b0ba0aec131ef22e7f81c52ab089edfd6d13e1fa4d6",
               "e231ef55f54ca6fabe9d3abdd675e1071635ec65a967a2304aa82164149ac155"),
    "0.1.60": (61, "82dc08a616a29dee2d8d3d6178a60abc5fc5718830db14e62331ed292e7fe9be",
               "d2dc24591ebec88c6e562a144afaa7b34c5a58dd347f6e432aab9fc075288f2a"),
    "0.1.59": (60, "4cc90bbd61781c5bdc5c65772d441260125a00ea4a44c5bb3d12c3cb2453c5a4",
               "0cc74c5dbe7ff7fa21deea8977e7f4807ddbec1cd2610d278a1bd4318a533cfe"),
    "0.1.58": (59, "7464d26be2012dd7cfaf8e87541574570823df6ed4bc4fe3b0bc3189025b82e2",
               "6783f9ef5476ddc95dffca2e120fc7a765abe554454464f71d4707bab4877472"),
}


def require(check, message):
    if not check:
        raise ValueError(message)


def verified(path, digest):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest, "Unexpected bytes for " + path.name)
    return raw


def invoke(path, home, *args, stdin=None, code=0):
    env = dict(HOME=str(home), TMPDIR=str(home), CFFIXED_USER_HOME=str(home),
               PATH="/usr/bin:/bin", LANG="en_US.UTF-8")
    cp = subprocess.run([sys.executable, "-ISB", path, *args], cwd=home, env=env,
                        input=stdin or "", text=True, capture_output=True, check=False)
    require(cp.returncode == code, f"{path.name} {args[0]} returned {cp.returncode}, expected {code}")
    return cp.stdout


def mcp_round_trip(cli, home, graph):
    """Exchange real, local stdio messages. Never point the server at a user workspace."""
    workspace = home / "example"
    env = dict(HOME=str(home), TMPDIR=str(home), CFFIXED_USER_HOME=str(home),
               PATH="/usr/bin:/bin", LANG="en_US.UTF-8")
    ids = iter(range(1, 10000))
    with subprocess.Popen([sys.executable, "-ISB", cli, "mcp", "--home", workspace],
                          cwd=home, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as proc:
        def request(method, **params):
            frame = dict(jsonrpc="2.0", method=method, params=params)
            if not method.startswith("notifications/"):
                frame["id"] = next(ids)
            print(json.dumps(frame), file=proc.stdin, flush=True)
            if "id" not in frame:
                return
            reply = json.loads(proc.stdout.readline())
            require(reply.get("id") == frame["id"] and "result" in reply, method + " failed")
            data = reply["result"]
            require(not data.get("isError"), "MCP tool failed")
            if "structuredContent" in data:
                return data["structuredContent"]
            if "content" in data:
                return json.loads(data["content"][0]["text"])
            return data

        def call(name, **params):
            return request("tools/call", name="studio_" + name, arguments=params)

        try:
            request("initialize", protocolVersion="2024-11-05", capabilities={},
                    clientInfo={"name": "title-workshop", "version": "1"})
            request("notifications/initialized")
            tools = sorted(t["name"] for t in request("tools/list")["tools"])
            checked = call("validate", graph=graph)
            require(checked["digest"] == GRAPH_ID and not checked["effects"], "Wrong MCP graph")
            start = call("start", graph=graph, inputs={"title": " Herb garden "},
                         occurrence="b" * 32, grants=[])
            require(start["created"], "Expected a fresh example")
            # Bound this offline test only. Never resend a start when readback is delayed.
            for _ in range(100):
                read = call("read", id=start["id"])
                if read["status"] not in ("running", "pending", "ready"):
                    break
                time.sleep(.05)
            require(read["status"] == "completed", "Local MCP run did not finish")
            output = read["states"]["card"]["output"]
        finally:
            proc.stdin.close()
    require(proc.returncode == 0, "MCP process failed to close")
    return tools, output


def capture(kit, version):
    build, cli_id, runner_id = KITS[version]
    graph = json.loads(verified(TITLE, TITLE_SHA))
    with tempfile.TemporaryDirectory() as name:
        root = Path(name)
        # Execute only the verified copies, even if the supplied directory changes.
        runner = root / "clauck-run.pyz"
        archive = root / "clauck-cli.zip"
        runner.write_bytes(verified(kit / runner.name, runner_id))
        archive.write_bytes(verified(kit / archive.name, cli_id))
        with zipfile.ZipFile(archive) as package:
            package.extractall(root)
        cli = root / "clauck-cli" / "clauck"
        help_text = invoke(runner, root, "--help")
        actions = re.findall(r"^  ([a-z][a-z-]+)\s{2,}([^\n]+)$", help_text, re.M)
        require([k for k, _ in actions] == ["validate", "pin", "run-to-plan", "rehearse", "run"],
                "Review standalone command changes")
        info = json.loads(invoke(cli, root, "commands", "--json"))
        commands = [{"name": x["name"], "title": x["title"], "mode": x["mode"],
                     "required": x["inputSchema"].get("required", [])} for x in info]
        outputs = []
        samples = [json.loads((FIXTURE / p).read_bytes())["title"] for p in ("inputs.json", "empty.json")]
        samples += ["  Field notes  ", "Straße", "A🪴B", " \u00a0 ", " x  y ", "e\u0301",
                    "\ufefftitle\ufeff", "\u001cfield\u001f", "０１２", "  <title>  "]
        for title in samples:
            value = title.strip()
            expected = f"{value.upper()} · Source length {len(value)}" if value else None
            for path in (cli, runner):
                payload = json.dumps({"title": title}) + "\n"
                r = json.loads(invoke(path, root, "run", "--graph", TITLE, "--input", "-",
                                      "--stable", "--json", stdin=payload, code=0 if value else 3))
                require(r["digest"] == GRAPH_ID and r["expanded"] == 8 and
                        not r["retained"] and r["callLimit"] == 0, "Unexpected run behavior")
                if value:
                    require(r["status"] == "completed" and r["outputs"] == {"card": expected}
                            and not r["issues"], "Unexpected card")
                else:
                    require(r["status"] == "failed" and not r["outputs"] and
                            r["issues"][0]["node"] == "clean/valid", "Bad blank-title recovery")
            outputs.append({"input": title, "output": expected})
        tools, output = mcp_round_trip(cli, root, graph)
        require(output == outputs[0]["output"] == "HERB GARDEN · Source length 11", "MCP mismatch")
        return dict(version=version, build=build, cli=cli_id, runner=runner_id,
                    commands=commands, actions=actions, mcp=tools, mcpOutput=output, cases=outputs)


def build_reference(kits):
    """Keep old pairs reproducible. A full preview requires all editions in build.py."""
    require(2 <= len(kits) <= len(KITS), "Use at least two distinct, reviewed kits")
    selected = []
    for kit in kits:
        path = kit.resolve()
        identity = hashlib.sha256((path / "clauck-cli.zip").read_bytes()).hexdigest()
        matches = [v for v, info in KITS.items() if info[1] == identity]
        require(len(matches) == 1, "Expected a known CLI package")
        version = matches[0]
        build, _, runner = KITS[version]
        verified(path / "clauck-run.pyz", runner)
        require(not selected or KITS[selected[-1][1]][0] > build,
                "Give each kit once, newest build first")
        selected.append((path, version))

    records = [capture(path, ver) for path, ver in selected]
    shared = {}
    # Compare every edition. Do not project the newest permissions onto an older kit.
    for key in ("commands", "mcp", "actions", "cases", "mcpOutput"):
        values = [x.pop(key) for x in records]
        for record, value in zip(records[1:], values[1:]):
            require(values[0] == value, f"Give {key} its own edition for {record['version']}")
        shared[key] = values[0]
    return {"titleSha": TITLE_SHA, "graph": GRAPH_ID, "editions": records, **shared}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--older", type=Path, default=[], action="append",
                        help="Include another trusted kit, in descending build order. Repeat for earlier kits.")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    ref = build_reference([args.current, args.previous, *args.older])
    with args.out.open("x", encoding="utf-8") as out:
        json.dump(ref, out, indent=2, ensure_ascii=False)
        out.write("\n")
    print([e["version"] for e in ref["editions"]], len(ref["commands"]), len(ref["mcp"]), len(ref["cases"]))


if __name__ == "__main__":
    main()
