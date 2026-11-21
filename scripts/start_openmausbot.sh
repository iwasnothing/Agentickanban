#!/usr/bin/env bash
# Start OpenMausBot (worker engine, spawns `opencode acp` workers) with the user's
# OpenRouter key from the root-restricted key file.
#
# The key file ALWAYS wins over any inherited OPENROUTER_API_KEY (a stale value in
# the tmux global environment broke AK-12 workers with HTTP 401 on 2026-11-21).
# The key is never passed on the command line and never printed.
#
# Overrides: AIBOTS_CONTROL_ROOT, KANBAN_ROOT, KANBAN_SECRETS_DIR,
# OPENROUTER_KANBAN_KEY_FILE, OPENMAUSBOT_BIN, OMB_PORT, OMB_LOG.
#
# Usage (tmux):
#   tmux new-session -d -s openmausbot "$AIBOTS_CONTROL_ROOT/scripts/start_openmausbot.sh"
set -euo pipefail
umask 077
# shellcheck source=lib/control_root.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/control_root.sh"
CONTROL_ROOT="$AIBOTS_CONTROL_ROOT"
SECRETS_DIR="$KANBAN_SECRETS_DIR"
KEYFILE="${OPENROUTER_KANBAN_KEY_FILE:-$SECRETS_DIR/openrouter-user.key}"
if [[ ! -r "$KEYFILE" ]]; then
  echo "start_openmausbot: missing key file" >&2
  exit 1
fi
# Drop any inherited value first so a stale key can never leak through.
unset OPENROUTER_API_KEY OPENROUTER_KANBAN_API_KEY
# Trim whitespace/newlines only; do not print the value.
OPENROUTER_API_KEY="$(tr -d '\n\r' < "$KEYFILE")"
if [[ -z "$OPENROUTER_API_KEY" ]]; then
  echo "start_openmausbot: key file is empty" >&2
  exit 1
fi
export OPENROUTER_API_KEY
export OPENROUTER_KANBAN_API_KEY="$OPENROUTER_API_KEY"
# Same guard as start_dsh_superagent.sh for broken GIT_CONFIG_* pairs.
if [ -n "${GIT_CONFIG_COUNT:-}" ] && [ -z "${GIT_CONFIG_KEY_0:-}" ]; then
  unset GIT_CONFIG_COUNT GIT_CONFIG_VALUE_0
fi
OPENMAUSBOT_BIN="${OPENMAUSBOT_BIN:-$(command -v openmausbot 2>/dev/null || true)}"
if [[ -z "$OPENMAUSBOT_BIN" || ! -x "$OPENMAUSBOT_BIN" ]]; then
  echo "start_openmausbot: openmausbot executable not found (set OPENMAUSBOT_BIN)" >&2
  exit 1
fi
mkdir -p "$CONTROL_ROOT/.state"
LOG="${OMB_LOG:-$CONTROL_ROOT/.state/openmausbot-serve.log}"
echo "start_openmausbot: $(date '+%F %T %Z') serving on 127.0.0.1:${OMB_PORT:-8799} (key from file)" >>"$LOG"
exec > >(tee -a "$LOG") 2>&1
exec "$OPENMAUSBOT_BIN" serve --local --no-open --no-pair --port "${OMB_PORT:-8799}" "$@"
