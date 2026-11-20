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
