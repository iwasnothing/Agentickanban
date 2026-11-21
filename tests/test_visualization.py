"""Validator and store tests for A2UI v1.0 ticket visualizations.

These tests use only the Markdown ticket store and catalogs. They must not
start Superagent, OpenMausBot, or create a Simular box.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from scripts.config import load_settings
from scripts.ticket_sync import md_utils as md
from scripts.ticket_sync import visualization as viz
from scripts.ticket_sync.store import TicketError, TicketStore

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/a2ui/graphicwalker-example.json"


def _gw_messages():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _store():
    return TicketStore(load_settings())


def _create(st: TicketStore, title: str = "Example viz ticket") -> str:
    return st.create(title, "Illustrative visualization store test")["ticket_id"]


def test_new_ticket_has_pending_visualization(control):
    st = _store()
    tid = _create(st)
    t = st.get(tid)
    assert "Visualization" in t["sections"]
    assert t["visualization"]["status"] == "pending"
    meta = viz.visualization_from_body(md.parse(t["markdown"])[1])
    assert meta["present"] is True
    assert meta["status"] == "pending"


def test_missing_section_on_existing_ticket_parses(control):
    st = _store()
    tid = _create(st)
    path = st.find(tid)
    meta, body = md.parse(path.read_text(encoding="utf-8"))
    secs = md.sections(body)
    del secs["Visualization"]
    path.write_text(md.render(meta, md.build_body(secs)), encoding="utf-8")
    t = st.get(tid)
    assert "Visualization" not in t["sections"]
    assert t["visualization"]["status"] == "missing"
    assert viz.visualization_from_body(md.parse(t["markdown"])[1])["present"] is False


def test_valid_graphicwalker_snapshot(control):
    st = _store()
    tid = _create(st)
    result = st.submit_visualization(
        tid,
        messages=_gw_messages(),
        component="GraphicWalker",
        reason="District change is a small illustrative table best shown as an exploratory chart.",
    )
    assert result["ok"] is True
    assert result["status"] == "published"
    assert result["component"] == "GraphicWalker"
    assert result["artifact"] == f"attachments/{tid}/a2ui-v1.json"
    assert (control["root"] / result["artifact"]).is_file()
    payload = json.loads((control["root"] / result["artifact"]).read_text(encoding="utf-8"))
    assert payload[0]["version"] == "1.0"
    assert payload[0]["createSurface"]["sendDataModel"] is False
    t = st.get(tid)
    assert t["visualization"]["status"] == "published"
    assert t["visualization"]["component"] == "GraphicWalker"
    assert "Visualization published: GraphicWalker" in t["markdown"]
    assert result["artifact"] in t["sections"]["Attachments"]
    api = st.visualization_payload(tid)
    assert api["status"] == "published"
    assert api["messages"][0]["createSurface"]["surfaceId"] == result["surface_id"]
    assert viz.BASIC_CATALOG_ID in api["supportedCatalogIds"]
    assert result.get("github", {}).get("mode") == "dry-run"


def test_unknown_component_rejected(control):
    st = _store()
    tid = _create(st)
    msgs = _gw_messages()
    msgs[0]["createSurface"]["components"][2]["component"] = "MaliciousWidget"
    result = st.submit_visualization(
        tid,
        messages=msgs,
        component="GraphicWalker",
        reason="should be rejected",
    )
    assert result["ok"] is False
    assert any("unknown component" in e.lower() or "MaliciousWidget" in e for e in result["errors"])
    assert st.get(tid)["visualization"]["status"] == "pending"
    assert not (control["root"] / "attachments" / tid / "a2ui-v1.json").exists()


def test_oversized_payload_rejected(control):
    st = _store()
    tid = _create(st)
    msgs = _gw_messages()
    # 10,001 illustrative rows — not official statistics.
    msgs[0]["createSurface"]["dataModel"]["rows"] = [
        {"district": f"Example district {i}", "pct_change": 0.0} for i in range(10_001)
    ]
    result = st.submit_visualization(
        tid,
        messages=msgs,
        component="GraphicWalker",
        reason="too many rows",
    )
    assert result["ok"] is False
    assert any("10000" in e or "rows" in e for e in result["errors"])
    # also byte-size limit
    msgs = _gw_messages()
    msgs[0]["createSurface"]["dataModel"]["rows"] = [
        {"district": "Example", "blob": "x" * 3000} for _ in range(800)
    ]
    result = st.submit_visualization(
        tid,
        messages=msgs,
        component="GraphicWalker",
        reason="too many bytes",
    )
    assert result["ok"] is False
    assert any("bytes" in e or "rows" in e or "columns" in e for e in result["errors"])


def test_secret_in_cell_rejected_or_redacted(control):
    st = _store()
    tid = _create(st)
    msgs = _gw_messages()
    # Fake token pattern only — not a real credential.
    msgs[0]["createSurface"]["dataModel"]["rows"][0]["token"] = "sk-or-v1-abcdefghijklmnopqrstuvwxyz0123456789"
    result = st.submit_visualization(
        tid,
        messages=msgs,
        component="GraphicWalker",
        reason="must not store a secret",
    )
    assert result["ok"] is False
    assert any("secret" in e.lower() for e in result["errors"])
    assert not (control["root"] / "attachments" / tid / "a2ui-v1.json").exists()
    assert "sk-or-v1-" not in st.get(tid)["markdown"]

    # Email is redacted as a fallback (still publishable).
    tid2 = _create(st, "Example viz email")
    msgs = _gw_messages()
    msgs[0]["createSurface"]["dataModel"]["rows"][0]["contact"] = "analyst@example.com"
    result = st.submit_visualization(
        tid2,
        messages=msgs,
        component="GraphicWalker",
        reason="email should be redacted",
    )
    assert result["ok"] is True
    stored = (control["root"] / result["artifact"]).read_text(encoding="utf-8")
    assert "analyst@example.com" not in stored
    assert "***@***" in stored


def test_skip_path(control):
    st = _store()
    tid = _create(st)
    missing = st.submit_visualization(tid, skipped=True)
    assert missing["ok"] is False
    assert any("skip_reason" in e for e in missing["errors"])
    result = st.submit_visualization(
        tid,
        skipped=True,
        skip_reason="The deliverable is a small CLI flag with no tabular or time-series result.",
    )
    assert result["ok"] is True
    assert result["status"] == "skipped"
    t = st.get(tid)
    assert t["visualization"]["status"] == "skipped"
    assert "CLI flag" in t["visualization"]["skip_reason"]
    assert "Visualization skipped:" in t["markdown"]
    api = st.visualization_payload(tid)
    assert api["status"] == "skipped"
    assert "messages" not in api


def test_resubmit_does_not_clobber_on_validation_failure(control):
    st = _store()
    tid = _create(st)
    first = st.submit_visualization(
        tid,
        messages=_gw_messages(),
        component="GraphicWalker",
        reason="First good snapshot (example data only).",
    )
    assert first["ok"] is True
    artifact = control["root"] / first["artifact"]
    original = artifact.read_text(encoding="utf-8")
    original_section = st.get(tid)["sections"]["Visualization"]

    bad = _gw_messages()
    bad[0]["createSurface"]["components"][2]["component"] = "UnknownChart"
    second = st.submit_visualization(
        tid,
        messages=bad,
        component="GraphicWalker",
        reason="this should fail and leave the good snapshot",
    )
    assert second["ok"] is False
    assert artifact.read_text(encoding="utf-8") == original
    t = st.get(tid)
    assert t["visualization"]["status"] == "published"
    assert t["sections"]["Visualization"] == original_section
    assert json.loads(original)[0]["createSurface"]["components"][2]["component"] == "GraphicWalker"


def test_ticket_update_cannot_dump_a2ui_json(control):
    st = _store()
    tid = _create(st)
    with pytest.raises(TicketError, match="ticket_submit_visualization"):
        st.update(tid, {"sections": {"Visualization": json.dumps(_gw_messages())}})
    assert st.get(tid)["visualization"]["status"] == "pending"
    # Short metadata (e.g. Superagent recording missing) is allowed.
    st.update(tid, {"sections": {"Visualization": "- status: missing\n- skip_reason: "}})
    assert st.get(tid)["visualization"]["status"] == "missing"


def test_template_section_order():
    text = (ROOT / "tickets" / "TEMPLATE.md").read_text(encoding="utf-8")
    names = list(md.sections(text))
    assert names.index("Attachments") < names.index("Visualization") < names.index("Execution Log")
    assert md.SECTION_ORDER.index("Attachments") < md.SECTION_ORDER.index("Visualization")


V2 = viz.KANBAN_VIZ_CATALOG_ID_V2
V1 = viz.KANBAN_VIZ_CATALOG_ID_V1


def _surface(component, data_model, widget_props, catalog=V2):
    props = {"id": "chart", "component": component, "@catalogId": catalog, **widget_props}
    return [{
        "version": "1.0",
        "createSurface": {
            "surfaceId": "viz_placeholder_final",
            "catalogId": viz.BASIC_CATALOG_ID,
            "sendDataModel": False,
            "components": [
                {"id": "root", "component": "Column", "children": ["title", "chart"]},
                {"id": "title", "component": "Text", "text": "Illustrative example data only"},
                props,
            ],
            "dataModel": data_model,
        },
    }]


def _gantt_messages(catalog=V2, tasks=None):
    tasks = tasks or [
        {"id": "design", "name": "Design", "start": "2026-12-01", "end": "2026-12-04", "progress": 50, "dependsOn": []},
        {"id": "build", "name": "Build", "start": "2026-12-05", "end": "2026-12-12", "progress": 0, "dependsOn": ["design"]},
        {"id": "ship", "name": "Ship", "start": "2026-12-12", "end": "2026-12-12", "milestone": True, "dependsOn": ["build"]},
    ]
    return _surface("GanttChart", {"tasks": tasks}, {"tasks": {"@path": "/tasks"}, "editable": True}, catalog)


def _mermaid_messages(source=None, catalog=V2):
    src = source or "flowchart TD\n  A[Start] --> B[Finish]\n"
    return _surface("MermaidDiagram", {"source": src}, {"source": {"@path": "/source"}, "editable": True}, catalog)


def _geomap_messages(regions=None, extra_comp=None, points=None, mode="choropleth"):
    regions = regions if regions is not None else [
        {"regionCode": "US", "value": 10, "regionName": "United States"},
        {"regionCode": "FR", "value": 4, "regionName": "France"},
        {"regionCode": "JP", "value": 7},
    ]
    model = {"regions": regions}
    props = {"mode": mode, "atlas": "countries-iso3166-1", "colorScheme": "blues"}
    if mode in {"choropleth", "both"}:
        props["regions"] = {"@path": "/regions"}
    if points is not None:
        model["points"] = points
        props["points"] = {"@path": "/points"}
        props["mode"] = "both" if regions is not None else "markers"
    if extra_comp:
        props.update(extra_comp)
    return _surface("GeoMap", model, props, V2)


def test_drawer_host_action_revision_rules():
    assert viz.drawer_host_action("aaa", "aaa", False) == "keep"
    assert viz.drawer_host_action("aaa", "aaa", True) == "keep"
    assert viz.drawer_host_action("aaa", "bbb", False) == "remount"
    assert viz.drawer_host_action("aaa", "bbb", True) == "conflict"
    assert viz.drawer_host_action(None, "aaa", False) == "remount"


def test_get_visualization_includes_revision_and_both_catalogs(control):
    st = _store()
    tid = _create(st)
    result = st.submit_visualization(
        tid,
        messages=_gw_messages(),
        component="GraphicWalker",
        reason="Example chart of illustrative figures, not official statistics.",
    )
    assert result["ok"] is True
    api = st.visualization_payload(tid)
    assert api["revision"]
    assert len(api["revision"]) == 64
    assert viz.BASIC_CATALOG_ID in api["supportedCatalogIds"]
    assert V1 in api["supportedCatalogIds"]
    assert V2 in api["supportedCatalogIds"]
    path = control["root"] / result["artifact"]
    assert api["revision"] == viz.artifact_revision(path)
    assert api["catalog_id"] == V1


def test_v2_catalog_accepts_geomap_and_rejects_on_v1(control):
    st = _store()
    tid = _create(st)
    good = st.submit_visualization(
        tid,
        messages=_geomap_messages(),
        component="GeoMap",
        reason="Illustrative choropleth of example country figures, not official statistics.",
    )
    assert good["ok"] is True
    assert good["status"] == "published"
    t = st.get(tid)
    assert t["visualization"]["component"] == "GeoMap"
    meta = viz.visualization_from_body(md.parse(t["markdown"])[1])
    assert meta["catalog_id"] == V2

    tid2 = _create(st, "v1 geomap should fail")
    bad = st.submit_visualization(
        tid2,
        messages=_geomap_messages() and _surface(
            "GeoMap",
            {"regions": [{"regionCode": "US", "value": 1}]},
            {"mode": "choropleth", "atlas": "countries-iso3166-1", "regions": {"@path": "/regions"}},
            V1,
        ),
        component="GeoMap",
        reason="should be rejected because GeoMap is not in the v1 catalog",
    )
    assert bad["ok"] is False
    assert any("v2" in e.lower() or "not in catalog" in e.lower() or "GeoMap" in e for e in bad["errors"])


def test_geomap_valid_iso_and_unmatched_region(control):
    assert viz.resolve_region("US", control["root"])["isoA2"] == "US"
    assert viz.resolve_region("USA", control["root"])["isoA2"] == "US"
    assert viz.resolve_region("France", control["root"])["isoA2"] == "FR"
    assert viz.resolve_region("HK", control["root"]) is None  # not in 110m admin-0
    assert viz.resolve_region("Narnia", control["root"]) is None
    st = _store()
    tid = _create(st, "geomap unmatched")
    # Unmatched codes are accepted and later listed as Unmapped; no invented boundaries.
    msgs = _geomap_messages(regions=[
        {"regionCode": "US", "value": 3},
        {"regionCode": "ZZ", "value": 1, "regionName": "Narnia"},
    ])
    result = st.submit_visualization(
        tid,
        messages=msgs,
        component="GeoMap",
        reason="Illustrative map including one unmatched example code.",
    )
    assert result["ok"] is True
    stored = json.loads((control["root"] / result["artifact"]).read_text(encoding="utf-8"))
    rows = stored[0]["createSurface"]["dataModel"]["regions"]
    assert any(r["regionCode"] == "ZZ" for r in rows)
    assert viz.resolve_region("ZZ", control["root"]) is None


def test_geomap_rejects_custom_geojson_and_url(control):
    st = _store()
    tid = _create(st)
    geojson = _geomap_messages(extra_comp={
        "geojson": {"type": "FeatureCollection", "features": []},
    })
    result = st.submit_visualization(
        tid,
        messages=geojson,
        component="GeoMap",
        reason="custom geojson should be rejected",
    )
    assert result["ok"] is False
    assert any("GeoJSON" in e or "geography" in e.lower() for e in result["errors"])

    tid2 = _create(st, "geomap url")
    url_msgs = _geomap_messages(regions=[{"regionCode": "US", "value": 1, "label": "https://example.com/layer.geojson"}])
    result = st.submit_visualization(
        tid2,
        messages=url_msgs,
        component="GeoMap",
        reason="payload URL should be rejected",
    )
    assert result["ok"] is False
    assert any("url" in e.lower() for e in result["errors"])


def test_gantt_save_happy_path_and_409(control):
    st = _store()
    tid = _create(st, "gantt save")
    # Official AC must stay unchecked across Save.
    st.update(tid, {"acceptance_criteria": ["Example criterion remains unchecked"]})
    first = st.submit_visualization(
        tid,
        messages=_gantt_messages(),
        component="GanttChart",
        reason="Illustrative sprint plan (fixture data, not a real project).",
    )
    assert first["ok"] is True
    api = st.visualization_payload(tid)
    rev = api["revision"]
    before_ac = st.get(tid)["acceptance_criteria"]
    assert before_ac and all(not a["done"] for a in before_ac)

    tasks = json.loads((control["root"] / first["artifact"]).read_text())[0]["createSurface"]["dataModel"]["tasks"]
    tasks = copy.deepcopy(tasks)
    tasks[0]["end"] = "2026-12-06"
    tasks[0]["progress"] = 80
    saved = st.update_visualization(tid, revision=rev, component="GanttChart", tasks=tasks)
    assert saved["ok"] is True
    assert saved["revision"] != rev
    assert "Visualization updated by reviewer: GanttChart" in st.get(tid)["markdown"]
    after = json.loads((control["root"] / first["artifact"]).read_text())[0]["createSurface"]["dataModel"]["tasks"]
    assert after[0]["progress"] == 80
    assert after[0]["end"] == "2026-12-06"
    after_ac = st.get(tid)["acceptance_criteria"]
    assert after_ac == before_ac
    assert all(not a["done"] for a in after_ac)
    section = viz.visualization_from_body(md.parse(st.get(tid)["markdown"])[1])
    assert section["status"] == "published"
    assert section.get("updated_at")

    # Stale revision is a conflict; artifact unchanged.
    stale = st.update_visualization(tid, revision=rev, component="GanttChart", tasks=tasks)
    assert stale["ok"] is False
    assert stale.get("conflict") is True
    assert stale["revision"] == saved["revision"]
    after2 = json.loads((control["root"] / first["artifact"]).read_text())[0]["createSurface"]["dataModel"]["tasks"]
    assert after2[0]["progress"] == 80

    # Cycle is rejected and does not clobber.
    cyclic = copy.deepcopy(after2)
    cyclic[0]["dependsOn"] = ["ship"]
    cyclic[2]["dependsOn"] = ["design"]
    bad = st.update_visualization(tid, revision=saved["revision"], component="GanttChart", tasks=cyclic)
    assert bad["ok"] is False
    assert any("cycle" in e.lower() for e in bad["errors"])
    assert json.loads((control["root"] / first["artifact"]).read_text())[0]["createSurface"]["dataModel"]["tasks"][0]["progress"] == 80


def test_v1_gantt_has_no_save(control):
    st = _store()
    tid = _create(st, "v1 gantt read-only")
    first = st.submit_visualization(
        tid,
        messages=_gantt_messages(catalog=V1),
        component="GanttChart",
        reason="v1 fixture plan stays read-only.",
    )
    assert first["ok"] is True
    api = st.visualization_payload(tid)
    assert api["catalog_id"] == V1
    tasks = api["messages"][0]["createSurface"]["dataModel"]["tasks"]
    result = st.update_visualization(tid, revision=api["revision"], component="GanttChart", tasks=tasks)
    assert result["ok"] is False
    assert any("v2" in e.lower() or "read-only" in e.lower() for e in result["errors"])


def test_mermaid_rejects_click_init_html_and_round_trips(control):
    st = _store()
    tid = _create(st, "mermaid reject click")
    click = st.submit_visualization(
        tid,
        messages=_mermaid_messages("flowchart TD\n  A-->B\n  click A \"https://example.com\"\n"),
        component="MermaidDiagram",
        reason="should reject click",
    )
    assert click["ok"] is False
    assert any("click" in e.lower() for e in click["errors"])

    tid_init = _create(st, "mermaid reject init")
    init = st.submit_visualization(
        tid_init,
        messages=_mermaid_messages("%%{init: {'securityLevel': 'loose'}}%%\nflowchart TD\n  A-->B\n"),
        component="MermaidDiagram",
        reason="should reject init",
    )
    assert init["ok"] is False
    assert any("init" in e.lower() or "directive" in e.lower() for e in init["errors"])

    tid_html = _create(st, "mermaid reject html")
    html = st.submit_visualization(
        tid_html,
        messages=_mermaid_messages("flowchart TD\n  A[\"<script>alert(1)</script>\"] --> B\n"),
        component="MermaidDiagram",
        reason="should reject html",
    )
    assert html["ok"] is False
    assert any("html" in e.lower() or "script" in e.lower() or "markup" in e.lower() for e in html["errors"])

    tid_ok = _create(st, "mermaid happy")
    good_src = "flowchart TD\n  Start[Example start] --> End[Example finish]\n"
    published = st.submit_visualization(
        tid_ok,
        messages=_mermaid_messages(good_src),
        component="MermaidDiagram",
        reason="Illustrative flowchart of a fictional process, not a production architecture.",
    )
    assert published["ok"] is True
    api = st.visualization_payload(tid_ok)
    new_src = "flowchart TD\n  Start[Example start] --> Middle[Example step] --> End[Example finish]\n"
    saved = st.update_visualization(tid_ok, revision=api["revision"], component="MermaidDiagram", source=new_src)
    assert saved["ok"] is True
    stored = json.loads((control["root"] / published["artifact"]).read_text(encoding="utf-8"))
    assert stored[0]["createSurface"]["dataModel"]["source"] == new_src
    assert "Visualization updated by reviewer: MermaidDiagram" in st.get(tid_ok)["markdown"]


def test_mermaid_64kib_cap_not_silently_truncated(control):
    st = _store()
    tid = _create(st, "mermaid size")
    # Just over 4,096 characters but under 64 KiB must publish in full (no silent chop).
    mid = "flowchart TD\n  A[Start] --> B[Finish]\n  %% " + ("x" * 5000) + "\n"
    result = st.submit_visualization(
        tid,
        messages=_mermaid_messages(mid),
        component="MermaidDiagram",
        reason="Long illustrative source must not be truncated at the 4096 cell cap.",
    )
    assert result["ok"] is True
    stored = json.loads((control["root"] / result["artifact"]).read_text(encoding="utf-8"))
    source = stored[0]["createSurface"]["dataModel"]["source"]
    assert len(source) > 4096
    assert source == mid

    tid2 = _create(st, "mermaid over cap")
    huge = "flowchart TD\n  A-->B\n  %% " + ("y" * (64 * 1024)) + "\n"
    over = st.submit_visualization(
        tid2,
        messages=_mermaid_messages(huge),
        component="MermaidDiagram",
        reason="over the 64 KiB cap",
    )
    assert over["ok"] is False
    assert any("64" in e or "characters" in e.lower() or "KiB" in e or "65536" in e for e in over["errors"])


def test_redaction_applied_on_save(control):
    st = _store()
    tid = _create(st, "gantt redact on save")
    first = st.submit_visualization(
        tid,
        messages=_gantt_messages(),
        component="GanttChart",
        reason="Illustrative plan used to test email redaction on Save.",
    )
    assert first["ok"] is True
    rev = st.visualization_payload(tid)["revision"]
    tasks = copy.deepcopy(
        json.loads((control["root"] / first["artifact"]).read_text())[0]["createSurface"]["dataModel"]["tasks"]
    )
    tasks[0]["notes"] = "Contact analyst@example.com for the fictional schedule."
    saved = st.update_visualization(tid, revision=rev, component="GanttChart", tasks=tasks)
    assert saved["ok"] is True
    stored = (control["root"] / first["artifact"]).read_text(encoding="utf-8")
    assert "analyst@example.com" not in stored
    assert "***@***" in stored
    assert saved.get("redacted") is True

    tid2 = _create(st, "mermaid redact on save")
    pub = st.submit_visualization(
        tid2,
        messages=_mermaid_messages("flowchart TD\n  A[Start] --> B[Finish]\n"),
        component="MermaidDiagram",
        reason="Illustrative flowchart used to test email redaction on Save.",
    )
    assert pub["ok"] is True
    rev2 = st.visualization_payload(tid2)["revision"]
    # A secret-like token is still rejected (not stored).
    secret = st.update_visualization(
        tid2,
        revision=rev2,
        component="MermaidDiagram",
        source="flowchart TD\n  A[sk-or-v1-abcdefghijklmnopqrstuvwxyz0123456789] --> B[Finish]\n",
    )
    assert secret["ok"] is False
    assert any("secret" in e.lower() for e in secret["errors"])
    original = (control["root"] / pub["artifact"]).read_text(encoding="utf-8")
    assert "sk-or-v1-" not in original



def test_graphic_walker_host_applies_catalog_chart_via_normalize():
    """Regression: a catalog `chart` must be passed as GraphicWalker `chart[]`,
    not as a Vega-Lite object on the deprecated `spec` prop (that opens blank).
    """
    src = (ROOT / "webui/static/viz/kanban-viz-host.js").read_text(encoding="utf-8")
    css = (ROOT / "webui/static/viz/kanban-viz-host.css").read_text(encoding="utf-8")
    board = (ROOT / "webui/static/index.html").read_text(encoding="utf-8")
    assert "function startingTerseSpec" in src
    assert "normalize(terse, mapped)" in src
    assert "defaultUIConfig" in src
    assert "autoViz" in src
    assert "expanded: false" in src
    assert "spec: startingSpec" not in src
    assert "min-height:640px" in css.replace(" ", "")
    assert "wide-walker" in board
    assert "1280px" in board
