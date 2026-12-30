"""Reproducible source bundle for macOS. Uses an explicit public file list."""
import argparse
import hashlib
import io
from pathlib import Path
import stat
import zipfile

ROOT = Path(__file__).resolve().parent.parent
FILES = [
    'studio/unknown_actions.py', 'studio/test_unknown_actions.py',
    'studio/decision_contract.py', 'studio/test_decision_contract.py',
    'studio/quiescence.py', 'studio/test_quiescence.py',
    'studio/unknown_native.py', 'studio/test_unknown_native.py',
    'studio/unknown_snapshot.py', 'studio/test_unknown_snapshot.py',
    'studio/unknown_store.py', 'studio/test_unknown_store.py',
    'studio/one_use.py', 'studio/test_one_use.py',
    'studio/web/unknown.js', 'studio/web/unknown.css',
    'studio/test_quarantine_exit.py',
    'studio/test_quarantine_retention.py',
    'studio/test_worker_quarantine.py',
    'studio/recovery_evidence.py',
    'studio/test_nested_replay_cli.py',
    'studio/test_quarantine_routes.py',
    'studio/test_recovery_evidence.py',
    'studio/test_workspace_allowance.py',
    'studio/recovery_preview.py',
    'studio/test_builder_titles.py',
    'studio/test_cli_compound_retry.py',
    'studio/test_consumer_omissions.py',
    'studio/test_continue_replay.py',
    'studio/test_default_selection.py',
    'studio/test_doc_corpus.py',
    'studio/test_effect_corpus.py',
    'studio/test_extract_placement.py',
    'studio/test_model_replay.py',
    'studio/test_nested_corpus.py',
    'studio/test_recovery_preview.py',
    'studio/test_rehearsal_consumers.py',
    'examples/portable/release-note/README.md',
    'examples/portable/release-note/check-note.yaml.example',
    'examples/portable/release-note/check.py',
    'examples/portable/release-note/cycle.json',
    'examples/portable/release-note/note.md',
    'Clauck.command', 'LICENSE', 'README.md', 'docs/studio.png', 'docs/gates.png',
    'studio/ARCHITECTURE.md', 'studio/GUIDE.md', 'studio/CHANGES.md',
    'studio/NODES.md', 'studio/test_operator_flow.py', 'studio/test_packaging.py',
    'studio/GATES.md', 'studio/ADAPTER.md', 'studio/ENGINE.md', 'studio/REGISTRY.md',
    'studio/provider.py', 'studio/test_provider_choice.py', 'studio/test_provider_comparison.py',
    'studio/test_brief_protocol.py', 'studio/test_catalog_updates.py', 'studio/test_copy_repair.py',
    'studio/test_failure_trace.py', 'studio/test_pending_admission.py', 'studio/test_trial_inspection.py',
    'studio/test_schedule_provider_hold.py', 'studio/test_step_styles.py',
    'studio/web/form-issues.js', 'studio/web/form-picker.css', 'studio/web/prefill-inventory.js',
    'studio/web/prefill-picker.js', 'studio/web/rehearsal.css', 'studio/web/rehearsal.js',
    'studio/rehearsal.py', 'studio/test_rehearsal.py', 'studio/test_rehearsal_budget.py',
    'studio/test_rehearsal_nested.py', 'studio/test_rehearsal_paths.py', 'studio/test_rehearsal_samples.py',
    'studio/test_cli_rehearsal.py', 'studio/test_mcp_rehearsal.py',
    'studio/update_mac.py', 'studio/test_update_mac.py',
    'studio/build_mac.py', 'studio/package_mac.py', 'studio/mac/Icon.swift', 'studio/mac/Main.swift',
    'studio/decisions.py', 'studio/gates.py', 'studio/structured.py', 'studio/test_gate_contract.py', 'studio/test_decisions.py',
    'studio/USABILITY.md', 'studio/test_nested_limits.py',
    'studio/test_design_system.py', 'studio/test_launch.py', 'studio/call_limit.py', 'studio/test_call_limit.py',
    'studio/archive_reader.py', 'studio/test_archive_reader.py', 'studio/web/archive.js',
    'studio/web/roadmap.js', 'studio/web/roadmap.css',
    'studio/audit.py', 'studio/app.py', 'studio/examples.py', 'studio/builder.py',
    'studio/run_to.py', 'studio/test_run_to.py',
    'studio/rerun_node.py', 'studio/test_rerun_node.py',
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

    # Studio and portable guides
    'studio/FIRST-RUN.md', 'studio/PORTABLE.md',

    # Portable examples and their local input files
    'examples/portable/check.sh', 'examples/portable/github-actions.yml',
    'examples/portable/inputs.json', 'examples/portable/run.sh', 'examples/portable/title.json',
    'examples/portable/trays/README.md', 'examples/portable/trays/cycle.json',
    'examples/portable/trays/inputs.json', 'examples/studio/README.md',
    'examples/studio/cue-order.json', 'examples/studio/decision-desk.json',
    'examples/studio/kit-return.json', 'examples/studio/inputs/decision-desk.json',
    'examples/studio/inputs/match.json', 'examples/studio/inputs/rehearsal.json',
    'examples/studio/inputs/return.json',
    'examples/studio/library-welcome.json', 'examples/studio/inputs/library-welcome.json',
    'examples/studio/stamped-greeting.json', 'examples/studio/inputs/stamped-greeting.json',

    # Studio modules and command-line entry points
    'studio/activity.py', 'studio/activity_meta.py', 'studio/activity_store.py',
    'studio/appearance.py', 'studio/benchmark_graph.py', 'studio/bridge.py', 'studio/catalog.py',
    'studio/cli.py', 'studio/cli_human.py', 'studio/clock_rules.py', 'studio/codex_path.py',
    'studio/drafts.py', 'studio/edits.py', 'studio/events.py', 'studio/gallery.py',
    'studio/handoffs.py', 'studio/legacy_import.py', 'studio/mcp.py', 'studio/portable.py',
    'studio/proposals.py', 'studio/provider_review.py', 'studio/publish.py',
    'studio/ref_archive.py', 'studio/ref_files.py', 'studio/ref_grants.py', 'studio/ref_search.py',
    'studio/ref_tools.py', 'studio/schedules.py', 'studio/service_diagnostics.py',
    'studio/suggestions.py', 'studio/workspace.py',

    # Editor scripts and styles
    'studio/web/activity-controller.js', 'studio/web/activity.css', 'studio/web/activity.js',
    'studio/web/arrange.js', 'studio/web/cards.css', 'studio/web/cards.js',
    'studio/web/catalog.css', 'studio/web/catalog.js', 'studio/web/commands.css',
    'studio/web/commands.js', 'studio/web/compare.css', 'studio/web/compare.js',
    'studio/web/decision-form.css', 'studio/web/empty.css', 'studio/web/empty.js',
    'studio/web/evidence-presenter.css', 'studio/web/evidence-presenter.js',
    'studio/web/form-designer.css', 'studio/web/legacy.css', 'studio/web/legacy.js',
    'studio/web/layout-tour.css', 'studio/web/layout-tour.js',
    'studio/web/motion.css', 'studio/web/motion.js',
    'studio/web/plan-summary.css', 'studio/web/replay.css',
    'studio/web/run-actions.css', 'studio/web/run-sheet.css',
    'studio/web/provider-hold.css', 'studio/web/provider-hold.js', 'studio/web/recovery.css',
    'studio/web/recovery.js', 'studio/web/references.css', 'studio/web/references.js',
    'studio/web/returns.css', 'studio/web/returns.js', 'studio/web/routing.js',
    'studio/web/schedules.css', 'studio/web/schedules.js', 'studio/web/themes.css',
    'studio/web/themes.js', 'studio/web/update-draft.js', 'studio/web/values.css',
    'studio/web/values.js', 'studio/web/welcome.css', 'studio/web/welcome.js',

    # Offline test sources and synthetic transport
    'studio/test_activity.py', 'studio/test_activity_get.py', 'studio/test_activity_integrity.py',
    'studio/test_activity_mcp.py', 'studio/test_activity_meta.py',
    'studio/test_activity_recovery.py', 'studio/test_activity_sessions.py',
    'studio/test_activity_store.py', 'studio/test_activity_targets.py',
    'studio/test_agent_turns.py', 'studio/test_blank_builder.py', 'studio/test_bridge.py',
    'studio/test_bridge_grants.py', 'studio/test_builder_attempt_plan.py',
    'studio/test_builder_clarification.py', 'studio/test_builder_journey.py',
    'studio/test_builder_map_matrix.py', 'studio/test_builder_pin_size.py',
    'studio/test_builder_zip_source.py', 'studio/test_cancel_journal.py', 'studio/test_catalog.py',
    'studio/test_catalog_boundaries.py', 'studio/test_check_revision.py', 'studio/test_cli.py',
    'studio/test_cli_handoff.py', 'studio/test_cli_human.py', 'studio/test_cli_repairs.py',
    'studio/test_codex_path.py', 'studio/test_comparison_choice.py', 'studio/test_contains.py',
    'studio/test_decision_desk.py', 'studio/test_decision_window.py', 'studio/test_dispatch.py',
    'studio/test_drafts.py', 'studio/test_edited_recovery.py', 'studio/test_edits.py',
    'studio/test_edited_occurrence.py', 'studio/test_first_step_examples.py',
    'studio/test_graph_required.py', 'studio/test_inspection_inputs.py',
    'studio/test_layout_tour.py', 'studio/test_legacy_inspection.py',
    'studio/test_operator_log.py', 'studio/test_portable_required.py',
    'studio/test_ref_checkpoint_failure.py', 'studio/test_ref_interrupt.py',
    'studio/test_ref_picker.py', 'studio/test_required_audit.py',
    'studio/test_required_inputs.py', 'studio/test_required_tooling.py',
    'studio/test_snapshot_history.py', 'studio/test_source_timeline.py',
    'studio/test_gallery.py', 'studio/test_gate_journey.py', 'studio/test_handoff_decisions.py',
    'studio/test_input_aliases.py', 'studio/test_interactive_run.py',
    'studio/test_journal_exit.py', 'studio/test_journal_size.py', 'studio/test_journal_sizes.py',
    'studio/test_legacy_fidelity.py', 'studio/test_legacy_import.py',
    'studio/test_manual_revision.py', 'studio/test_mcp.py', 'studio/test_mcp_guidance.py',
    'studio/test_mcp_handoff.py', 'studio/test_mcp_transport.py',
    'studio/test_occurrence_races.py', 'studio/test_package_execution.py',
    'studio/test_portable.py', 'studio/test_portable_samples.py', 'studio/test_portable_shell.py',
    'studio/test_proposal_drift.py', 'studio/test_proposals.py', 'studio/test_provider_review.py',
    'studio/test_publish.py', 'studio/test_ref_adapter.py', 'studio/test_ref_archive.py',
    'studio/test_ref_cancel_send.py', 'studio/test_ref_files.py', 'studio/test_ref_grants.py',
    'studio/test_ref_jsonl.py', 'studio/test_ref_long_text.py', 'studio/test_ref_recovery.py',
    'studio/test_ref_run_audit.py', 'studio/test_ref_run_drift.py',
    'studio/test_ref_run_identity.py', 'studio/test_ref_search.py',
    'studio/test_ref_selection_limit.py', 'studio/test_ref_tools.py',
    'studio/test_reference_path.py', 'studio/test_reference_selection.py',
    'studio/test_registry_workflow.py', 'studio/test_replay_story.py',
    'studio/test_route_isolation.py', 'studio/test_schedule_fidelity.py',
    'studio/test_schedule_recovery.py', 'studio/test_schedules.py',
    'studio/test_service_diagnostics.py', 'studio/test_service_failures.py',
    'studio/test_service_hold.py', 'studio/test_source_picker.py', 'studio/test_suggestions.py',
    'studio/test_surface_matrix.py', 'studio/test_theme_contrast.py', 'studio/test_tray_sample.py',
    'studio/test_workspace_drafts.py', 'studio/test_workspace_schedules.py', 'studio/transport.py',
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
