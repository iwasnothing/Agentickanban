#!/usr/bin/env python3
"""Publish the illustrative GraphicWalker fixture to an existing ticket.

Example data only — not official Hong Kong property-price statistics.
Does not start kanban-bridge, Superagent, or a Simular box.

  python scripts/submit_sample_visualization.py --ticket-id <id>

With no token, GitHub sync is a dry run. This overwrites attachments/<id>/a2ui-v1.json
if a snapshot already exists.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.config import load_settings
from scripts.ticket_sync.store import TicketStore

FIXTURE = ROOT / "tests/fixtures/a2ui/graphicwalker-example.json"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ticket-id", required=True, help="Existing ticket id to publish the fixture onto")
    args = p.parse_args()
    messages = json.loads(FIXTURE.read_text(encoding="utf-8"))
    st = TicketStore(load_settings())
    result = st.submit_visualization(
        args.ticket_id,
        messages=messages,
        component="GraphicWalker",
        reason="Illustrative exploratory chart of example district figures (not official statistics).",
    )
    print(json.dumps({k: v for k, v in result.items() if k != "github" or not isinstance(v, dict)}, indent=2, default=str))
    if result.get("github"):
        mode = result["github"].get("mode") if isinstance(result["github"], dict) else result["github"]
        print("github_sync:", mode, file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
