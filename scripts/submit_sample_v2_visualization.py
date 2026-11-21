#!/usr/bin/env python3
"""Publish clearly fictional kanban-viz/v2 snapshots for local board testing.

Example / fixture data only — not official statistics, not a real project plan,
and not a production architecture. Does not start kanban-bridge, Superagent,
or a Simular box.

  # Create a new fictional ticket and publish the named widget (recommended):
  AIBOTS_GITHUB_SYNC=0 python scripts/submit_sample_v2_visualization.py --create --kind geomap

  # Or publish onto an existing ticket you are willing to update:
  AIBOTS_GITHUB_SYNC=0 python scripts/submit_sample_v2_visualization.py --ticket-id <id> --kind gantt

Kinds: geomap, gantt, mermaid.

Refuses to run if GITHUB_TOKEN is set, so a publish cannot accidentally sync
to GitHub. Unset the token (and prefer AIBOTS_GITHUB_SYNC=0) before running.
This overwrites attachments/<id>/a2ui-v1.json if a snapshot already exists.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.config import load_settings
from scripts.ticket_sync import visualization as viz
from scripts.ticket_sync.store import TicketStore

V2 = viz.KANBAN_VIZ_CATALOG_ID_V2


def _surface(component: str, data_model: dict, widget_props: dict) -> list[dict]:
    return [{
        "version": "1.0",
        "createSurface": {
            "surfaceId": "viz_placeholder_final",
            "catalogId": viz.BASIC_CATALOG_ID,
            "sendDataModel": False,
            "components": [
                {"id": "root", "component": "Column", "children": ["title", "chart"]},
                {
                    "id": "title",
                    "component": "Text",
                    "text": "Illustrative example data only — not official statistics or a real project.",
                    "variant": "caption",
                },
                {"id": "chart", "component": component, "@catalogId": V2, **widget_props},
            ],
            "dataModel": data_model,
        },
    }]


def geomap_messages() -> tuple[list[dict], str, str]:
    # Countries present in the vendored 110m admin-0 atlas (HK/SG/MO are not).
    regions = [
        {"regionCode": "US", "value": 12, "regionName": "United States", "label": "12 (example)"},
        {"regionCode": "FR", "value": 8, "regionName": "France", "label": "8 (example)"},
        {"regionCode": "JP", "value": 15, "regionName": "Japan", "label": "15 (example)"},
        {"regionCode": "BR", "value": 6, "regionName": "Brazil", "label": "6 (example)"},
        {"regionCode": "IN", "value": 11, "regionName": "India", "label": "11 (example)"},
        {"regionCode": "ZA", "value": 4, "regionName": "South Africa", "label": "4 (example)"},
        {"regionCode": "AU", "value": 7, "regionName": "Australia", "label": "7 (example)"},
        {"regionCode": "ZZ", "value": 1, "regionName": "Narnia", "label": "unmapped example"},
    ]
    points = [
        {"lat": 48.86, "lon": 2.35, "label": "Example point: Paris (fictional value 8)", "value": 8},
        {"lat": 35.68, "lon": 139.69, "label": "Example point: Tokyo (fictional value 15)", "value": 15},
    ]
    msgs = _surface("GeoMap", {"regions": regions, "points": points}, {
        "mode": "both",
        "atlas": "countries-iso3166-1",
        "colorScheme": "blues",
        "title": "Illustrative regional example (fictional figures)",
        "caption": "Example data only — not official statistics. Unmapped codes appear in the Unmapped list.",
        "valueLegend": "Example units (fictional)",
        "regions": {"@path": "/regions"},
        "points": {"@path": "/points"},
    })
    return msgs, "GeoMap", "Illustrative choropleth and markers of a fictional regional dataset, not official statistics."


def gantt_messages() -> tuple[list[dict], str, str]:
    tasks = [
        {"id": "brief", "name": "Write brief", "start": "2026-12-01", "end": "2026-12-03", "progress": 100, "dependsOn": [], "owner": "Alex"},
        {"id": "design", "name": "Design review", "start": "2026-12-04", "end": "2026-12-06", "progress": 40, "dependsOn": ["brief"], "owner": "Blair"},
        {"id": "build", "name": "Implement", "start": "2026-12-07", "end": "2026-12-12", "progress": 10, "dependsOn": ["design"], "owner": "Chris"},
        {"id": "test", "name": "Verify", "start": "2026-12-13", "end": "2026-12-15", "progress": 0, "dependsOn": ["build"]},
        {"id": "ship", "name": "Ship", "start": "2026-12-16", "end": "2026-12-16", "milestone": True, "dependsOn": ["test"]},
    ]
    msgs = _surface("GanttChart", {"tasks": tasks}, {
        "title": "Illustrative Meadowlight Notes sprint (fixture plan, not a real project)",
        "tasks": {"@path": "/tasks"},
        "editable": True,
        "allowAddTasks": True,
    })
    return msgs, "GanttChart", "Illustrative project-planning Gantt of a fictional sprint; reviewers may edit and Save."


def mermaid_messages() -> tuple[list[dict], str, str]:
    source = """flowchart TD
  Intake[Ticket intake] --> Triage[Triage]
  Triage --> Worker[Worker implements]
  Worker --> Viz[Publish visualization]
  Viz --> Review[Human review]
  Review --> Done[Done]
"""
    msgs = _surface("MermaidDiagram", {"source": source}, {
        "title": "Illustrative fictional process flow (not a production architecture)",
        "source": {"@path": "/source"},
        "diagramType": "flowchart",
        "editable": True,
    })
    return msgs, "MermaidDiagram", "Illustrative Mermaid flowchart of a fictional process; reviewers may edit the wording and Save."


KINDS = {
    "geomap": geomap_messages,
    "gantt": gantt_messages,
    "mermaid": mermaid_messages,
}


def main() -> int:
    if os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"):
        print(
            "Refusing to run while GITHUB_TOKEN/GH_TOKEN is set, to avoid GitHub sync of example tickets.",
            file=sys.stderr,
        )
        return 2
    os.environ.setdefault("AIBOTS_GITHUB_SYNC", "0")

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kind", required=True, choices=sorted(KINDS))
    p.add_argument("--ticket-id", help="Existing ticket id to publish onto")
    p.add_argument("--create", action="store_true", help="Create a clearly fictional ticket first")
    args = p.parse_args()
    if not args.ticket_id and not args.create:
        p.error("pass --create or --ticket-id")

    messages, component, reason = KINDS[args.kind]()
    st = TicketStore(load_settings())
    if args.create:
        titles = {
            "geomap": "A2UI v2 visualization test: fictional GeoMap of an illustrative regional dataset",
            "gantt": "A2UI v2 visualization test: fictional interactive Gantt of an illustrative software sprint",
            "mermaid": "A2UI v2 visualization test: fictional Mermaid flowchart of an illustrative process",
        }
        created = st.create(
            titles[args.kind],
            "Local board test of the kanban-viz/v2 " + component + " widget. "
            "All figures and names are fictional fixture data, not official statistics and not a real project.",
            labels=["example", "a2ui-v2", "fictional"],
        )
        tid = created["ticket_id"]
        print("created_ticket_id:", tid)
    else:
        tid = args.ticket_id

    result = st.submit_visualization(tid, messages=messages, component=component, reason=reason)
    safe = {k: v for k, v in result.items() if k != "github" or not isinstance(v, dict)}
    print(json.dumps(safe, indent=2, default=str))
    if result.get("github"):
        mode = result["github"].get("mode") if isinstance(result["github"], dict) else result["github"]
        print("github_sync:", mode, file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
