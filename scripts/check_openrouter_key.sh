#!/usr/bin/env bash
# Verify that OpenMausBot and its OpenCode workers run with the OpenRouter key from
# the key file, comparing sha256 fingerprints only (the key is never printed).
#   scripts/check_openrouter_key.sh          # fingerprints + OpenRouter /key status
#   scripts/check_openrouter_key.sh --auth   # also a tiny OpenCode AUTH_OK on the free model
# Exit 0 when every running openmausbot/opencode process matches the file key.
set -euo pipefail
umask 077
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/control_root.sh"
KEYFILE="${OPENROUTER_KANBAN_KEY_FILE:-$KANBAN_SECRETS_DIR/openrouter-user.key}"
[[ -r "$KEYFILE" ]] || { echo "missing key file" >&2; exit 1; }
fp() { sha256sum | cut -c1-10; }
FILE_FP="$(tr -d '\n\r' < "$KEYFILE" | fp)"
echo "key file fingerprint: $FILE_FP"
rc=0
for pid in $(pgrep -f "openmausbot serve|opencode acp|opencode serve" || true); do
  env_fp="$(tr '\0' '\n' < "/proc/$pid/environ" 2>/dev/null | sed -n 's/^OPENROUTER_API_KEY=//p' | tr -d '\n' | fp)"
  cmd="$(ps -o args= -p "$pid" | cut -c1-60)"
  if [[ "$env_fp" == "$FILE_FP" ]]; then mark=ok; else mark=STALE; rc=1; fi
  echo "$mark pid=$pid fp=$env_fp $cmd"
done
code="$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $(tr -d '\n\r' < "$KEYFILE")" https://openrouter.ai/api/v1/key || true)"
echo "OpenRouter /api/v1/key with file key: HTTP $code"
[[ "$code" == 200 ]] || rc=1
if [[ "${1:-}" == "--auth" ]]; then
  OC="${OPENCODE_BIN:-$(command -v opencode || echo /home/box/.opencode/bin/opencode)}"
  MODEL="${OPENCODE_CHECK_MODEL:-openrouter/nvidia/nemotron-3-ultra-550b-a55b:free}"
  # --standalone: never attach to a background `opencode serve --service` that may hold an old env.
  out="$(cd /tmp && OPENROUTER_API_KEY="$(tr -d '\n\r' < "$KEYFILE")" timeout 180 "$OC" run --standalone -m "$MODEL" "Reply with exactly: AUTH_OK" 2>&1 | tail -3 || true)"
  if grep -q AUTH_OK <<<"$out"; then echo "OpenCode $MODEL: AUTH_OK"; else echo "OpenCode $MODEL: FAILED"; rc=1; fi
fi
exit $rc
