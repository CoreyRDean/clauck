#!/bin/bash
# uninstall.sh — remove clauck from this machine.
#
# Safe to re-run. Any file that's already gone is silently skipped.
#
# By default, preserves user-created job prompts and their logs so you don't
# lose work. Pass --wipe to delete everything including job files and logs.

set -euo pipefail

if [ -t 1 ]; then
    C_OK=$'\033[0;32m'; C_WARN=$'\033[0;33m'; C_ERR=$'\033[0;31m'
    C_BOLD=$'\033[1m'; C_RESET=$'\033[0m'
else
    C_OK=""; C_WARN=""; C_ERR=""; C_BOLD=""; C_RESET=""
fi

say()  { printf "%s→%s %s\n" "$C_BOLD" "$C_RESET" "$*"; }
ok()   { printf "  %s✓%s %s\n" "$C_OK" "$C_RESET" "$*"; }
warn() { printf "  %s!%s %s\n" "$C_WARN" "$C_RESET" "$*"; }

WIPE=0
if [ "${1:-}" = "--wipe" ]; then
    WIPE=1
fi

[ "$(uname -s)" = "Darwin" ] || { echo "macOS only" >&2; exit 1; }
[ -n "${HOME:-}" ] && [ -n "${USER:-}" ] || { echo "HOME/USER not set" >&2; exit 1; }

# Check affected parent directories before the first removal or service change.
case "$HOME" in
    /|*//*|*/./*|*/.|*/../*|*/..) echo "Unsafe home directory" >&2; exit 1 ;;
    /*) ;;
    *) echo "Expected an absolute home directory" >&2; exit 1 ;;
esac
case "$USER" in */*) echo "Invalid username" >&2; exit 1 ;; esac
# Check every home component, including links higher in the path.
parent="$HOME"
while [ -n "$parent" ] && [ "$parent" != "/" ]; do
    if [ -L "$parent" ]; then
        echo "Uninstall stopped before changes. Review the symbolic link at $parent" >&2
        exit 1
    fi
    parent="${parent%/*}"
done
PLIST="$HOME/Library/LaunchAgents/com.$USER.claude-scheduler.plist"
for target in "$HOME" "$HOME/Library" "$HOME/Library/LaunchAgents" "$PLIST" \
    "$HOME/.clauck" "$HOME/.local" "$HOME/.local/bin" "$HOME/.claude" \
    "$HOME/.claude/hooks" "$HOME/.claude/skills" "$HOME/.claude/skills/clauck" \
    "$HOME/.claude/settings.json"; do
    if [ -L "$target" ]; then
        echo "Uninstall stopped before changes. Review the symbolic link at $target" >&2
        exit 1
    fi
done

say "Unloading and removing LaunchAgent"
if [ -f "$PLIST" ]; then
    launchctl unload "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    ok "removed: $PLIST"
else
    warn "plist not found (already removed?): $PLIST"
fi

say "Removing runtime scripts and legacy integration files"
FILES=(
    "$HOME/.clauck/log_history.py"
    "$HOME/.clauck/scheduler.py"
    "$HOME/.clauck/sizing.py"
    "$HOME/.clauck/run-job.sh"
    "$HOME/.clauck/trigger-job.sh"
    "$HOME/.clauck/update-check.sh"
    "$HOME/.clauck/dag-runner.py"
    "$HOME/.clauck/uninstall.sh"
    "$HOME/.clauck/.version"
    "$HOME/.clauck/prompt.md"
    # Legacy artifacts from pre-plugin installs — removed if present.
    # Current installs don't create these, but users upgrading from older
    # versions will have them sitting around.
    "$HOME/.clauck/clauck.mcpb"
    "$HOME/.claude/hooks/scheduled-jobs-notice.sh"
    "$HOME/.claude/skills/clauck/SKILL.md"
    "$HOME/.local/bin/clauck"
)
for f in "${FILES[@]}"; do
    if [ -e "$f" ]; then
        rm -f "$f"
        ok "removed: $f"
    fi
done

# Unregister Claude Code integrations, in preference order:
#   1. Plugin uninstall + marketplace removal (current install path).
#   2. Legacy `claude mcp remove` (pre-plugin installs wrote a direct
#      `claude mcp add` registration).
# Both are best-effort; a missing `claude` CLI or absent registration is
# not a fatal uninstall error.
if command -v claude >/dev/null 2>&1; then
    # 1. Plugin path
    # NOTE: `claude plugin list --json` identifies entries by `id` (of the
    # form "plugin@marketplace"), NOT by `name`. This is asymmetric with
    # marketplace list, which uses `name`.
    if claude plugin list --json 2>/dev/null | /usr/bin/python3 -c "
import json, sys
try:
    data = json.load(sys.stdin)
    entries = data if isinstance(data, list) else []
    for e in entries:
        if not isinstance(e, dict):
            continue
        pid = e.get('id', '')
        if pid == 'clauck' or pid.startswith('clauck@'):
            sys.exit(0)
    sys.exit(1)
except Exception:
    sys.exit(1)
" 2>/dev/null; then
        # Use fully-qualified form + explicit scope to avoid ambiguity when
        # another marketplace also exposes a 'clauck' plugin. Capture stderr
        # so uninstall failures surface with their actual reason.
        uninstall_err="$(claude plugin uninstall clauck@clauck -s user 2>&1)"
        uninstall_rc=$?
        if [ "$uninstall_rc" -eq 0 ]; then
            ok "uninstalled clauck plugin from Claude Code"
        else
            warn "plugin uninstall returned ${uninstall_rc}: ${uninstall_err}"
        fi
    fi

    # The marketplace can host other plugins too, so we remove it only if
    # the user passed --wipe. Otherwise leave it — a future `clauck install`
    # or manual `claude plugin install clauck@clauck` can reuse it.
    if [ "$WIPE" -eq 1 ]; then
        if claude plugin marketplace list --json 2>/dev/null | /usr/bin/python3 -c "
import json, sys
try:
    data = json.load(sys.stdin)
    if isinstance(data, list):
        names = [m.get('name') for m in data if isinstance(m, dict)]
    elif isinstance(data, dict):
        names = list(data.keys())
    else:
        names = []
    sys.exit(0 if 'clauck' in names else 1)
except Exception:
    sys.exit(1)
" 2>/dev/null; then
            if claude plugin marketplace remove clauck >/dev/null 2>&1; then
                ok "removed clauck marketplace from Claude Code"
            fi
        fi
    fi

    # 2. Legacy mcp path
    if claude mcp get clauck >/dev/null 2>&1; then
        if claude mcp remove clauck -s user >/dev/null 2>&1; then
            ok "removed legacy claude mcp clauck registration"
        fi
    fi
fi
# Marketplace dir (cached copy of the curated job catalog).
if [ -d "$HOME/.claude/skills/clauck/marketplace" ]; then
    rm -rf "$HOME/.claude/skills/clauck/marketplace"
    ok "removed: ~/.claude/skills/clauck/marketplace"
fi
# Try to clean the skill dir if empty
[ -d "$HOME/.claude/skills/clauck" ] \
    && rmdir "$HOME/.claude/skills/clauck" 2>/dev/null \
    && ok "removed empty dir: ~/.claude/skills/clauck"

say "Unregistering SessionStart hook from ~/.claude/settings.json"
SETTINGS="$HOME/.claude/settings.json"
if [ -f "$SETTINGS" ]; then
    /usr/bin/python3 - "$SETTINGS" <<'PYEOF'
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
try:
    data = json.loads(path.read_text())
except Exception as e:
    print(f"  ! settings.json unparseable ({e}); leaving untouched", file=sys.stderr)
    sys.exit(0)

hooks = data.get("hooks", {})
ss = hooks.get("SessionStart", [])
changed = False
for block in ss:
    if not isinstance(block, dict):
        continue
    before = len(block.get("hooks", []))
    block["hooks"] = [
        h for h in block.get("hooks", [])
        if not (isinstance(h, dict) and "scheduled-jobs-notice.sh" in h.get("command", ""))
    ]
    if len(block["hooks"]) != before:
        changed = True

# Drop empty blocks
hooks["SessionStart"] = [b for b in ss if b.get("hooks") or b.get("matcher") != "startup"]
if not hooks["SessionStart"]:
    del hooks["SessionStart"]
if not hooks:
    data.pop("hooks", None)

if changed:
    path.write_text(json.dumps(data, indent=2) + "\n")
    print("  ✓ unregistered scheduled-jobs-notice.sh from SessionStart hooks")
else:
    print("  ! no matching hook entry found; settings.json untouched")
PYEOF
else
    warn "settings.json not found"
fi

if [ "$WIPE" -eq 1 ]; then
    say "Removing job files, state, config, and logs (--wipe)"
    rm -rf "$HOME/.clauck"
    ok "removed: $HOME/.clauck"
    # Legacy cleanup: remove old path if it still exists
    if [ -d "$HOME/.claude/scheduled-jobs" ]; then
        rm -rf "$HOME/.claude/scheduled-jobs"
        ok "removed legacy dir: $HOME/.claude/scheduled-jobs"
    fi
    # Also try to clean an empty hooks dir
    [ -d "$HOME/.claude/hooks" ] && rmdir "$HOME/.claude/hooks" 2>/dev/null && ok "removed empty dir: ~/.claude/hooks"
else
    warn "Kept job files, state, config and logs under ~/.clauck/."
    warn "Newer logs stay in logs/, logs/dag/ and logs/scheduler/. Older logs stay in place."
    if [ -e "$HOME/.clauck/clauck-mcp" ]; then
        warn "Retained ~/.clauck/clauck-mcp. Check its origin before removing it."
    fi
fi

printf "\n%s%s✓ clauck uninstalled%s\n\n" "$C_BOLD" "$C_OK" "$C_RESET"
