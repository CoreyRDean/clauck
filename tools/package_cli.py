"""Build two headless distributions from reviewed source. No installer or downloads."""
import argparse
import hashlib
import io
from pathlib import Path
import stat
import zipfile


ROOT = Path(__file__).resolve().parent.parent
# Explicit inventories. New local files, tests, settings and workspaces stay out.
# Comment edits, activity display, input search and local correction handlers
# need authenticated window requests. Updates and native recovery dialogs also require the installed app.
# Neither the headless bridge nor the offline runner exposes those operations.
# The runner can validate and rehearse local plans. Dispatch and retained
# approvals are available only in the full CLI and the Mac app.
RUNNER = frozenset("""
    audit build_id evidence_scope call_limit review_rounds review_links cli cli_human dependencies dynamic_cycle proposal_ids engine gates graph plan_inspection result_routes requirement_check
    api_call api_consent initial_evidence intake halts local_script script_readiness packet portable privacy program rehearsal retention run_to service_messages structured
""".split())
CLI = RUNNER | frozenset("""
    cli_help service_diagnostics evidence_requests plan_session dynamic_runtime review_recheck builder_evidence builder_resources evidence_history evidence_media evidence_git evidence_reader
    capability_preview evidence_readiness evidence_report evidence_session evidence_url
    inspection activity_meta activity_store app appearance archive_reader bridge builder builder_task builder_checks catalog
    clock_rules codex_adapter codex_path consumers cycles decision_contract decisions delivery drafts
    edits events examples foreground_access foreground_store interrupted_manual long_calls call_retry gallery handoffs legacy legacy_import
    mcp one_use proposals provider provider_review publish quiescence recovery_evidence recovery_preview
    ref_archive ref_files ref_grants ref_search ref_tools registry schedules studio_launcher
    suggestions transfers trial_state unknown_actions unknown_snapshot unknown_store
    agent_access agent_catalog agent_files agent_search public_research agent_mcp stdio_broker https_broker script_consent local_services run_queue run_outputs source_checks run_guidance showcase workspace
""".split())

SHEBANG = b'#!/usr/bin/env -S python3 -I -S -B\n'
CHECK = b'''import sys
if sys.version_info < (3, 9):
    sys.exit("Clauck requires Python 3.9 or newer.")
'''
MAIN = CHECK + b'''from build_id import BUILD, VERSION
if sys.argv[1:] in (["--version"], ["version"], ["-V"]):
    print(f"Clauck Runner {VERSION} (build {BUILD})")
    sys.exit(0)
import cli
sys.exit(cli.main(runner=True))
'''
COMMAND = SHEBANG + CHECK + b'''import os
from pathlib import Path

if os.name != "posix":
    sys.exit("Saved runs need a POSIX filesystem. Use clauck-run.pyz for offline work.")
root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "runtime"))
from build_id import BUILD, VERSION
from studio_launcher import arguments
try:
    args = arguments(Path(sys.argv[0]).name, sys.argv[1:])
except ValueError as error:
    sys.exit(str(error))
if args in (["--version"], ["version"], ["-V"]):
    print(f"Clauck CLI {VERSION} (build {BUILD})")
    sys.exit(0)
import cli
sys.exit(cli.main(args))
'''


def source(root, name):
    path = root / name
    if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError('Use a regular, unlinked file for ' + name)
    return path.read_bytes()


def hashes(files):
    return ''.join(hashlib.sha256(data).hexdigest() + '  ' + name + '\n'
                   for name, data in sorted(files.items())).encode()


def archive(files, *, runner=False):
    files = dict(files, SHA256SUMS=hashes(files))
    blob = io.BytesIO()
    if runner:
        blob.write(SHEBANG)
    with zipfile.ZipFile(blob, 'w') as z:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(('' if runner else 'clauck-cli/') + name)
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | (0o755 if name == 'clauck' else 0o644)) << 16
            z.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return blob.getvalue()


def build(root=ROOT):
    """Keep identical module bytes for the interpreter, the bridge and the offline runner."""
    modules = {key: source(root, 'studio/' + key + '.py') for key in sorted(CLI)}
    license_text = source(root, 'LICENSE')
    small = {key + '.py': modules[key] for key in RUNNER}
    small.update({'LICENSE': license_text, '__main__.py': MAIN})
    full = {'runtime/' + key + '.py': modules[key] for key in CLI}
    full.update({'LICENSE': license_text, 'clauck': COMMAND,
                 'README.md': source(root, 'docs/headless.md')})
    return {'clauck-run.pyz': archive(small, runner=True), 'clauck-cli.zip': archive(full)}


def write(destination):
    files = build()
    destination.mkdir(mode=0o700)
    for name, data in dict(files, SHA256SUMS=hashes(files)).items():
        target = destination / name
        with target.open('xb') as out:
            out.write(data)
        if name == 'clauck-run.pyz':
            target.chmod(0o755)
        if target.read_bytes() != data:
            raise ValueError('Readback failed for ' + name)
    return hashes(files).decode()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('new_directory', type=Path)
    print(write(parser.parse_args().new_directory), end='')
