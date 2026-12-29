"""Reproducible source bundle for macOS. Uses an explicit public file list."""
import argparse
import hashlib
import io
from pathlib import Path
import stat
import zipfile

ROOT = Path(__file__).resolve().parent.parent
FILES = [
    'Clauck.command', 'LICENSE', 'README.md', 'docs/studio.png', 'docs/gates.png',
    'studio/ARCHITECTURE.md', 'studio/GUIDE.md', 'studio/CHANGES.md',
    'studio/NODES.md', 'studio/test_operator_flow.py', 'studio/test_packaging.py',
    'studio/GATES.md', 'studio/ADAPTER.md', 'studio/ENGINE.md', 'studio/REGISTRY.md',
    'studio/provider.py', 'studio/test_provider_choice.py',
    'studio/update_mac.py', 'studio/test_update_mac.py',
    'studio/build_mac.py', 'studio/package_mac.py', 'studio/mac/Icon.swift', 'studio/mac/Main.swift',
    'studio/decisions.py', 'studio/gates.py', 'studio/structured.py', 'studio/test_gate_contract.py', 'studio/test_decisions.py',
    'studio/USABILITY.md', 'studio/test_nested_limits.py',
    'studio/test_launch.py', 'studio/call_limit.py', 'studio/test_call_limit.py',
    'studio/archive_reader.py', 'studio/test_archive_reader.py', 'studio/web/archive.js',
    'studio/web/roadmap.js', 'studio/web/roadmap.css',
    'studio/audit.py', 'studio/app.py', 'studio/examples.py', 'studio/builder.py',
    'studio/retention.py', 'studio/test_retention.py',
    'studio/delivery.py', 'studio/inspection.py', 'studio/engine.py', 'studio/graph.py', 'studio/program.py',
    'studio/privacy.py', 'studio/test_privacy.py',
    'studio/shadow.py', 'studio/test_shadow.py',
    'studio/intake.py', 'studio/legacy.py', 'studio/registry.py',
    'studio/codex_adapter.py', 'studio/trial_state.py', 'studio/packet.py',
    'studio/dependencies.py', 'studio/test_dependencies.py',
    'studio/web/sources.js', 'studio/test_sources.py',
    'studio/web/evidence.js', 'studio/web/contracts.js', 'studio/test_contracts.py',
    'studio/web/forms.js', 'studio/web/inbox.js', 'studio/web/decisions.css',
    'studio/web/index.html', 'studio/web/studio.css', 'studio/web/studio.js',
    'studio/web/program-editor.js', 'studio/web/steps.js', 'studio/web/steps.css',
    'studio/test_first_send.py', 'studio/test_numbered_zip.py',
    'studio/web/library.js', 'studio/web/library.css', 'studio/test_builder_files.py',
    'studio/web/cycles.js', 'studio/web/cycles.css',
    'studio/web/runs.js', 'studio/web/runs.css', 'studio/test_monitor.py',
    'studio/cycles.py', 'studio/test_cycles.py',
    'studio/consumers.py', 'studio/test_runtime_portability.py', 'studio/test_composition.py',
    'studio/test_registry_lifecycle.py', 'studio/test_mixed_parity.py',
    'studio/test_mixed_limits.py', 'studio/test_provider_pair.py',
    'studio/test_audit.py', 'studio/test_codex_adapter.py', 'studio/test_engine.py', 'studio/test_graph.py',
    'studio/test_delivery.py', 'studio/test_inspection.py', 'studio/test_integration.py', 'studio/test_repeat.py', 'studio/test_registry.py', 'studio/test_safety.py',
]


def build(root=ROOT):
    data = {}
    for name in FILES:
        source = root / name
        if source.resolve() != source or not source.is_file():
            raise ValueError('Expected a regular source file ' + name)
        data[name] = source.read_bytes()
    manifest = ''.join(hashlib.sha256(data[k]).hexdigest() + '  ' + k + '\n' for k in sorted(data))
    data['SHA256SUMS'] = manifest.encode()
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as archive:
        for name, content in sorted(data.items()):
            info = zipfile.ZipInfo('Clauck Studio/' + name)
            info.create_system = 3
            mode = 0o755 if name == 'Clauck.command' else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            archive.writestr(info, content)
    return output.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    artifact = build()
    with args.destination.open('xb') as stream:
        stream.write(artifact)
    if args.destination.read_bytes() != artifact:
        raise ValueError('Archive readback failed')
    print(hashlib.sha256(artifact).hexdigest())
