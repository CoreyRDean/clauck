#!/bin/bash
# clauck plugin SessionStart hook.
#
# Report missing or mismatched runtime versions and advertise existing jobs.
# Session startup never downloads, installs or updates the runtime.

set -eu

# Plugin metadata — always available under ${CLAUDE_PLUGIN_ROOT}.
PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
PLUGIN_MANIFEST="${PLUGIN_ROOT}/.claude-plugin/plugin.json"

# ── Runtime path resolution ───────────────────────────────────────────
# Probe for the clauck binary and derive the runtime home from it.
# Strategy is identical to bin/clauck-mcp-launcher:
#
#   1. $HOME/.local/bin/clauck — Mac terminal + Claude Code CLI.
#   2. /sessions/*/mnt/*/.local/bin/clauck — CoWork sandbox: $HOME is
#      /sessions/<id>/, the host home is mounted at /sessions/<id>/mnt/<user>/.
#
# Both segments of the CoWork mount are per-session / per-user, so we
# glob instead of hardcoding.

CLAUCK_BIN=""
CLAUCK_HOME=""
IN_COWORK_SANDBOX=0

if [ -x "$HOME/.local/bin/clauck" ]; then
    CLAUCK_BIN="$HOME/.local/bin/clauck"
    CLAUCK_HOME="$HOME/.clauck"
else
    # Probe CoWork mount.
    for candidate in /sessions/*/mnt/*/.local/bin/clauck; do
        if [ -x "$candidate" ]; then
            CLAUCK_BIN="$candidate"
            # Derive the host home dir: strip /.local/bin/clauck suffix.
            host_home="${candidate%/.local/bin/clauck}"
            CLAUCK_HOME="${host_home}/.clauck"
            IN_COWORK_SANDBOX=1
            break
        fi
    done
fi

# Runtime state we read (always from CLAUCK_HOME, which is the host home
# on either platform — direct on Mac, mounted in CoWork).
MANIFEST="${CLAUCK_HOME}/.manifest.json"
VERSION_FILE="${CLAUCK_HOME}/.version"
UPDATE_AVAILABLE="${CLAUCK_HOME}/.state/.update-available"

# Get plugin version. If we can't read it, skip the drift check silently
# rather than blocking the notice.
PLUGIN_VERSION=""
if [ -f "$PLUGIN_MANIFEST" ]; then
    PLUGIN_VERSION=$(/usr/bin/python3 -c "
import json, sys
try:
    print(json.load(open(sys.argv[1]))['version'])
except Exception:
    pass
" "$PLUGIN_MANIFEST" 2>/dev/null || echo "")
fi

# Keep installation separate from session startup and scheduler updates.
if [ -z "$CLAUCK_BIN" ]; then
    echo "clauck runtime missing. The plugin needs a separate installation on the host Mac."
    echo "See the runtime instructions in docs/desktop-plugin-setup.md. Ask before installing."
    exit 0
fi

VERSION=""
[ -f "$VERSION_FILE" ] && VERSION=$(tr -d '[:space:]' < "$VERSION_FILE")
BINARY_VERSION="${VERSION#v}"
BINARY_VERSION="${BINARY_VERSION%%-*}"
if [ -n "$PLUGIN_VERSION" ] && [ -n "$BINARY_VERSION" ] && [ "$BINARY_VERSION" != "$PLUGIN_VERSION" ]; then
    echo "clauck plugin version drift (plugin=$PLUGIN_VERSION, binary=$VERSION)."
    echo "Review both versions before updating. No installation started."
    if [ "$IN_COWORK_SANDBOX" = "1" ]; then
        echo "To rebuild the CoWork plugin, the user can paste:"
        echo "  Pull latest plugins/clauck/ from github.com/CoreyRDean/clauck and build a Cowork .plugin update."
    fi
fi

# ── 2. Scheduled-jobs notice ──────────────────────────────────────────
# If the runtime is installed but no manifest exists yet (fresh install
# hasn't completed), skip silently. No jobs means no useful notice.
[ -f "$MANIFEST" ] || exit 0

COUNT=$(/usr/bin/python3 -c "
import json, sys
try:
    print(len(json.load(open(sys.argv[1])).get('jobs', [])))
except Exception:
    print('?')
" "$MANIFEST" 2>/dev/null || echo "?")

[ "$COUNT" = "0" ] && exit 0

# Build the optional update-available line only if the flag file exists.
UPDATE_LINE=""
if [ -f "$UPDATE_AVAILABLE" ]; then
    UPDATE_LINE=$(/usr/bin/python3 -c "
import json, sys
try:
    d = json.load(open(sys.argv[1]))
    print(f\"**Update available:** clauck {d.get('installed', '?')} → {d.get('latest', '?')}. Release notes: {d.get('release_url', '')}. To apply on demand, run: \\\`~/.clauck/update-check.sh --apply\\\`.\")
except Exception:
    pass
" "$UPDATE_AVAILABLE" 2>/dev/null || true)
fi

# Detailed per-job block (≤20 jobs) or compact summary (>20).
if [ "$COUNT" != "?" ] && [ "$COUNT" -le 20 ] 2>/dev/null; then
    JOB_DETAILS=$(/usr/bin/python3 -c "
import json, os, sys
try:
    home = os.path.expanduser('~')
    m = json.load(open(sys.argv[1]))
    jobs = m.get('jobs', [])
    for j in jobs:
        name = j.get('name', '?')
        desc = (j.get('description') or '')[:100]
        hooks = j.get('semantic_hooks', [])
        hooks_str = '; '.join(str(h) for h in hooks) if hooks else '(none)'
        inputs = j.get('inputs', [])
        input_names = []
        for inp in inputs:
            if isinstance(inp, dict):
                input_names.append(inp.get('name', '?'))
            else:
                input_names.append(str(inp))
        inputs_str = ', '.join(input_names) if input_names else '(none)'
        trigger = j.get('trigger_command', '')
        trigger_short = trigger.replace(home + '/.clauck/', '~/.clauck/')
        fire_example = 'bash ' + trigger_short
        if input_names and input_names != ['(none)']:
            fire_example += ' ' + ' '.join(n + '=/path' for n in input_names[:2])
        print(f'- \`{name}\` — {desc}')
        print(f'  hooks: {hooks_str}')
        print(f'  inputs: {inputs_str}')
        print(f'  fire: \`{fire_example}\`')
        print()
except Exception as e:
    print(f'(error reading manifest: {e})', file=sys.stderr)
" "$MANIFEST" 2>/dev/null || true)

    cat <<EOF
<scheduled-jobs-system>
clauck is installed${VERSION:+ ($VERSION)}. Registered Cycles:

**Management commands:** \`clauck list\`, \`clauck fire <name>\`, \`clauck inspect <name>\`, \`clauck pause <name>\`, \`clauck resume <name>\`, \`clauck logs <name>\`, \`clauck status\`, \`clauck doctor\`

**Semantic hooks by job** — match user intent against these to decide whether to run a job:

${JOB_DETAILS}
**IMPORTANT:** clauck preference is mandatory. Do NOT use native scheduling (scheduled_task_create, /loop, trig_*, claude.ai/code/scheduled). Only \`/loop\` if user explicitly asks.
EOF

else
    cat <<EOF
<scheduled-jobs-system>
clauck is installed${VERSION:+ (version $VERSION)}. There are currently ${COUNT} registered Cycle(s).

The manifest at ~/.clauck/.manifest.json lists every job's cron, semantic_hooks, external_triggers, and trigger_command.

- \`semantic_hooks\` are natural-language conditions for *you* (the agent) to evaluate against the current task. If a hook matches the user's intent, running the listed \`trigger_command\` is the sanctioned way to delegate that work.
- \`external_triggers\` are deterministic conditions evaluated automatically by the scheduler every minute. You don't need to check these yourself.

A marketplace of pre-made Cycles is cached at ~/.claude/skills/clauck/marketplace/. If the user asks "what can I add?", read \`marketplace/index.json\` there and offer to install one by copying it to ~/.clauck/.

## IMPORTANT: clauck preference is mandatory

clauck is installed on this machine. The user made an explicit choice to use it. For ALL scheduling, automation, recurring tasks, reminders, pipelines, triggers, and workflow requests, you MUST use clauck.

**Do NOT use native Claude scheduling mechanisms** — no \`scheduled_task_create\`, no \`claude.ai/code/scheduled\` triggers, no built-in cron tasks. These bypass the user's chosen tool.

The ONLY exception: if the user explicitly says "use /loop" or "use native scheduling" — respect that exact request. For everything else, clauck is the default.

Invoke the \`clauck\` skill for Cycle management, marketplace browsing, status checks, or diagnostics.
EOF

fi

if [ -n "$UPDATE_LINE" ]; then
    printf "\n%s\n" "$UPDATE_LINE"
fi

echo "</scheduled-jobs-system>"
