"""Publishing a worker snapshot by file, auto-publish after a turn, and the claim guard.

Regression for AK-12 (2026-11-21): the worker wrote a snapshot only in its own
workspace (it has no ticket tools), Superagent's free model timed out pasting the
43 KB JSON into ticket_submit_visualization, and a review note claimed the chart
was published while the Visualization section still said pending.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from scripts.bots.core import BotManager
from scripts.config import load_settings
from scripts.ticket_sync import visualization as viz
from scripts.ticket_sync.store import TicketStore

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/a2ui/graphicwalker-example.json"
REASON = "Illustrative fixture chart for a store test (not official data)."


def _msgs():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _ticket(st):
    tid = st.create("Viz file ticket", "Illustrative visualization file test")["ticket_id"]
    st.assign(tid, "bot-001")
    return tid


def _ws(control):
    ws = control["workspaces"] / "bot-001"
    (ws / ".ticket").mkdir(parents=True, exist_ok=True)
    return ws


def _status(st, tid):
    return viz.visualization_from_body(st.get(tid)["markdown"]).get("status")


def test_submit_by_file_object(control):
    st = TicketStore(load_settings()); tid = _ticket(st); ws = _ws(control)
    (ws / viz.WORKER_SNAPSHOT_RELPATH).write_text(json.dumps(
        {"ticket_id": tid, "component": "GraphicWalker", "reason": REASON, "messages": _msgs()}))
    r = st.submit_visualization_file(tid)
    assert r["ok"], r
    assert r["status"] == "published" and r["source"] == viz.WORKER_SNAPSHOT_RELPATH
    assert (control["root"] / "attachments" / tid / viz.ARTIFACT_NAME).is_file()
    assert _status(st, tid) == "published"


def test_submit_by_file_array_needs_component(control):
    st = TicketStore(load_settings()); tid = _ticket(st); ws = _ws(control)
    (ws / "viz.json").write_text(json.dumps(_msgs()))
    assert not st.submit_visualization_file(tid, "viz.json")["ok"]
    r = st.submit_visualization_file(tid, "viz.json", component="GraphicWalker", reason=REASON)
    assert r["ok"], r


def test_submit_by_file_rejects_escape_size_type_and_wrong_ticket(control, tmp_path):
    st = TicketStore(load_settings()); tid = _ticket(st); ws = _ws(control)
    outside = tmp_path / "outside.json"; outside.write_text(json.dumps(_msgs()))
    assert "outside" in st.submit_visualization_file(tid, str(outside))["errors"][0]
    assert "outside" in st.submit_visualization_file(tid, "../../outside.json")["errors"][0]
    os.symlink(outside, ws / "link.json")
    assert "outside" in st.submit_visualization_file(tid, "link.json")["errors"][0]
    (ws / "snap.txt").write_text("[]")
    assert ".json" in st.submit_visualization_file(tid, "snap.txt")["errors"][0]
    (ws / "big.json").write_text("[" + " " * (viz.MAX_SUBMIT_FILE_BYTES + 10) + "]")
    assert "limit" in st.submit_visualization_file(tid, "big.json")["errors"][0]
    (ws / "other.json").write_text(json.dumps({"ticket_id": "someone-else", "component": "GraphicWalker",
                                               "reason": REASON, "messages": _msgs()}))
    assert "someone-else" in st.submit_visualization_file(tid, "other.json")["errors"][0]
    assert _status(st, tid) == "pending"


def test_submit_by_file_skip(control):
    st = TicketStore(load_settings()); tid = _ticket(st); ws = _ws(control)
    (ws / viz.WORKER_SNAPSHOT_RELPATH).write_text(json.dumps(
        {"ticket_id": tid, "skipped": True, "skip_reason": "Small refactor with no natural visual."}))
    r = st.submit_visualization_file(tid)
    assert r["ok"] and r["status"] == "skipped"


def test_mcp_tool_accepts_messages_file(control):
    import importlib
    import mcp_servers.ticket_mcp as tm
    importlib.reload(tm)
    st = TicketStore(load_settings()); tid = _ticket(st); ws = _ws(control)
    (ws / viz.WORKER_SNAPSHOT_RELPATH).write_text(json.dumps(
        {"ticket_id": tid, "component": "GraphicWalker", "reason": REASON, "messages": _msgs()}))
    r = tm.ticket_submit_visualization(tid, messages_file=viz.WORKER_SNAPSHOT_RELPATH)
    assert r["ok"] and r["status"] == "published", r


class SnapshotOMB:
    """Fake OpenMausBot whose worker writes the conventional snapshot during the turn."""

    def __init__(self, payload_fn):
        self.payload_fn = payload_fn

    def create_task(self, bot_id, title, cwd):
        self.cwd = Path(cwd)
        return {"threadId": "task-viz", "cwd": cwd}

    def send(self, bot_id, task_id, text, send_id=None):
        payload = self.payload_fn()
        if payload is not None:
            (self.cwd / viz.WORKER_SNAPSHOT_RELPATH).write_text(json.dumps(payload))
        return {"messageId": "m1"}

    def wait(self, bot_id, task_id, timeout_s=600):
        return {"status": "done", "exit_code": 0}

    def last_reply(self, bot_id, task_id):
        return {"reply": "Wrote .ticket/visualization.json"}


def test_auto_publish_after_turn_and_no_republish(control):
    s = load_settings(); st = TicketStore(s); tid = _ticket(st)
    payload = {"ticket_id": tid, "component": "GraphicWalker", "reason": REASON, "messages": _msgs()}
    m = BotManager(s, st, SnapshotOMB(lambda: payload))
    sess = m.start_session("bot-001", tid)
    r = m.send_prompt("bot-001", sess["session_id"], "Build the chart")
    assert r["visualization"]["ok"] and r["visualization"]["component"] == "GraphicWalker"
    assert _status(st, tid) == "published"
    md_text = st.get(tid)["markdown"]
    assert "Visualization auto-publish: published GraphicWalker" in md_text
    r2 = m.send_prompt("bot-001", sess["session_id"], "Anything else?")
    assert "visualization" not in r2  # unchanged file is not re-published


def test_auto_publish_failure_is_logged_not_published(control):
    s = load_settings(); st = TicketStore(s); tid = _ticket(st)
    m = BotManager(s, st, SnapshotOMB(lambda: {"ticket_id": tid, "component": "Nope", "reason": REASON,
                                               "messages": _msgs()}))
    sess = m.start_session("bot-001", tid)
    r = m.send_prompt("bot-001", sess["session_id"], "Build the chart")
    assert r["visualization"]["ok"] is False
    assert _status(st, tid) == "pending"
    assert "Visualization auto-publish FAILED" in st.get(tid)["markdown"]


def test_auto_publish_ignores_file_for_other_ticket(control):
    s = load_settings(); st = TicketStore(s); tid = _ticket(st)
    m = BotManager(s, st, SnapshotOMB(lambda: {"ticket_id": "old-ticket", "component": "GraphicWalker",
                                               "reason": REASON, "messages": _msgs()}))
    sess = m.start_session("bot-001", tid)
    r = m.send_prompt("bot-001", sess["session_id"], "Build the chart")
    assert r["visualization"]["ok"] is False and _status(st, tid) == "pending"


def test_review_note_claim_guard(control):
    st = TicketStore(load_settings()); tid = _ticket(st)
    st.add_review_note(tid, "Turn 3 completed successfully. Worker published A2UI v1.0 GraphicWalker "
                            "visualization (interactive daily charts). All criteria satisfied.")
    text = st.get(tid)["markdown"]
    assert "Guard (control plane)" in text and "`pending`" in text
    # A negated mention does not trigger the guard.
    tid2 = _ticket(st)
    st.add_review_note(tid2, "The visualization was not published yet; reminding the worker.")
    assert "Guard (control plane)" not in st.get(tid2)["markdown"]
    # Once published, a true claim is accepted without a guard.
    ws = _ws(control)
    (ws / viz.WORKER_SNAPSHOT_RELPATH).write_text(json.dumps(
        {"ticket_id": tid2, "component": "GraphicWalker", "reason": REASON, "messages": _msgs()}))
    assert st.submit_visualization_file(tid2)["ok"]
    st.add_review_note(tid2, "GraphicWalker visualization published and checked.")
    assert "Guard (control plane)" not in st.get(tid2)["markdown"]


def test_final_review_claim_guard(control):
    st = TicketStore(load_settings()); tid = _ticket(st)
    st.add_review_note(tid, "Chart published as GraphicWalker.", final=True)
    assert "Guard (control plane)" in st.get(tid)["sections"]["Final Review"]


def test_check_snapshot_cli(control, capsys):
    from scripts.ticket_sync import check_snapshot
    st = TicketStore(load_settings()); tid = _ticket(st); ws = _ws(control)
    f = ws / viz.WORKER_SNAPSHOT_RELPATH
    f.write_text(json.dumps({"ticket_id": tid, "component": "GraphicWalker", "reason": REASON, "messages": _msgs()}))
    assert check_snapshot.main([str(f)]) == 0 and "ok GraphicWalker" in capsys.readouterr().out
    f.write_text(json.dumps({"ticket_id": tid, "component": "Nope", "reason": REASON, "messages": _msgs()}))
    assert check_snapshot.main([str(f)]) == 1
    assert _status(st, tid) == "pending"  # read-only
