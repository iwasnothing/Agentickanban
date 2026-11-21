"""Read-only self-check for a worker's visualization snapshot file.

Usage (from the control-plane root):
    .venv/bin/python -m scripts.ticket_sync.check_snapshot /abs/path/to/.ticket/visualization.json

Validates the file exactly like publishing would (A2UI v1.0 + kanban-viz catalog,
size limits, secret scan) but writes nothing and does not touch the ticket.
Prints "ok <component> <bytes>" or the list of errors; exit code 0/1.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.config import load_settings  # noqa: E402
from scripts.ticket_sync import visualization as viz  # noqa: E402


def check(path: Path) -> tuple[bool, list[str], str | None]:
    if path.suffix.lower() != ".json" or not path.is_file():
        return False, ["snapshot must be an existing .json file"], None
    size = path.stat().st_size
    if size > viz.MAX_SUBMIT_FILE_BYTES:
        return False, [f"{size} bytes exceeds {viz.MAX_SUBMIT_FILE_BYTES}; aggregate or sample the data"], None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return False, [f"not valid JSON: {e}"], None
    if isinstance(data, dict) and data.get("skipped"):
        ok = bool((data.get("skip_reason") or "").strip())
        return ok, ([] if ok else ["skip_reason is required"]), "skipped"
    if not isinstance(data, dict) or not data.get("ticket_id"):
        return False, ['expected {"ticket_id", "component", "reason", "messages"}'], None
    parsed, err = viz.parse_messages(data.get("messages"))
    if err:
        return False, [err], None
    res = viz.validate_snapshot(parsed, component=data.get("component"), reason=data.get("reason"),
                                root=load_settings().root, ticket_id=data["ticket_id"])
    return (not res.errors), list(res.errors), data.get("component")


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print(__doc__.strip())
        return 2
    p = Path(args[0])
    ok, errors, comp = check(p)
    if ok:
        print(f"ok {comp} {p.stat().st_size} bytes (not published; the control plane publishes after the turn)")
        return 0
    for e in errors:
        print(f"error: {e}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
