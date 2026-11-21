import os

from scripts.config import load_settings
from scripts.ticket_sync.github_sync import GitHubSync
from scripts.ticket_sync.store import TicketStore


def test_dry_run_logs(control):
    os.environ["AIBOTS_GITHUB_SYNC"] = "0"
    st = TicketStore(load_settings())
    tid = st.create("Sync me", "obj", labels=["x"])["ticket_id"]
    r = GitHubSync(st).sync(tid)
    assert r["mode"] == "dry-run" and "create issue" in r["actions"][0]
    assert "[dry-run]" in (control["state"] / "github-sync.log").read_text()
    del os.environ["AIBOTS_GITHUB_SYNC"]


def test_live_with_fake_transport(control, monkeypatch):
    monkeypatch.setenv("AIBOTS_GITHUB_SYNC", "0")
    st = TicketStore(load_settings())
    tid = st.create("Sync me", "obj", priority="high")["ticket_id"]
    st.assign(tid, "bot-001")
    calls = []
    fields = [{"id": "F1", "name": "Status", "options": [{"id": "o-todo", "name": "To-Do"}, {"id": "o-done", "name": "Done"},
                                                           {"id": "o-back", "name": "Backlog"}]},
              {"id": "F2", "name": "Bot", "options": [{"id": "o-b1", "name": "bot-001"}]},
              {"id": "F3", "name": "Priority", "options": [{"id": "o-h", "name": "High"}]}]

    def http(method, url, body):
        calls.append((method, url, body))
        if url.endswith("/issues") and method == "POST":
            return 201, {"number": 7, "node_id": "I_7"}
        if url == "/graphql":
            q = body["query"]
            if "organization(login" in q:
                return 200, {"data": {"organization": {"projectV2": {"id": "P1", "fields": {"nodes": fields}}}}}
            if "addProjectV2ItemById" in q:
                return 200, {"data": {"addProjectV2ItemById": {"item": {"id": "PVTI_1"}}}}
            return 200, {"data": {"updateProjectV2ItemFieldValue": {"projectV2Item": {"id": "PVTI_1"}}}}
        if method == "PATCH":
            return 200, {"number": 7, "node_id": "I_7"}
        if method == "GET" and url.endswith("/issues/7"):
            return 200, {"number": 7, "node_id": "I_7", "state": "open"}
        return 404, {"message": "unexpected"}

    g = GitHubSync(st, token="t", repo="me/repo", project="me/3", transport=http)
    g.verify_delay = 0
    g._project_status = lambda item_id: "Backlog"
    r = g.sync(tid)
    assert r["mode"] == "live" and r["issue"] == 7 and r["project_item"] == "PVTI_1"
    meta = st.get(tid)["metadata"]
    assert meta["github_issue"] == 7 and meta["github_project_item_id"] == "PVTI_1"
    post = calls[0]
    assert post[0] == "POST" and "bot/bot-001" in post[2]["labels"] and "status/backlog" in post[2]["labels"]
    opts = [c[2]["variables"].get("o") for c in calls if c[1] == "/graphql" and "updateProjectV2ItemFieldValue" in c[2]["query"]]
    assert opts == ["o-back", "o-b1", "o-h"]
    # move to done -> issue closed, status Done
    st.move(tid, "done")
    calls.clear()
    g2 = GitHubSync(st, token="t", repo="me/repo", project="me/3", transport=http)
    g2.verify_delay = 0
    g2._issue_state = lambda n: "closed"
    g2._project_status = lambda item_id: "Done"
    g2.sync(tid)
    patch = [c for c in calls if c[0] == "PATCH"][0]
    assert patch[2]["state"] == "closed"
    assert "o-done" in [c[2]["variables"].get("o") for c in calls if c[1] == "/graphql"]


# ---------- regression: move out of Done re-close loop (AK-12, 2026-11-21) ----------

class FakeGitHub:
    """Stateful fake of the REST + GraphQL calls GitHubSync makes.

    Simulates the two Projects v2 built-in workflows that bit AK-12:
      * "Auto-close issue": an issue reopened while its item Status is Done is closed again.
      * "Item closed": closing an issue sets the item Status to Done.
    ``flaky_reclose`` additionally re-closes the issue once after the first reopen,
    regardless of Status, to exercise the read-back repair loop.
    """

    OPTIONS = {"o-todo": "To-Do", "o-prog": "In-Progress", "o-rev": "In-Review", "o-done": "Done",
               "o-back": "Backlog", "o-b1": "bot-001", "o-h": "High", "o-m": "Medium"}

    def __init__(self, state="closed", status="Done", flaky_reclose=False):
        self.state, self.status = state, status
        self.flaky_reclose = flaky_reclose
        self.log = []  # ordered ("status", name) / ("state", open|closed) writes we made

    def fields(self):
        return [{"id": "F1", "name": "Status", "options": [{"id": k, "name": self.OPTIONS[k]}
                                                          for k in ("o-todo", "o-prog", "o-rev", "o-done", "o-back")]},
                {"id": "F2", "name": "Bot", "options": [{"id": "o-b1", "name": "bot-001"}]},
                {"id": "F3", "name": "Priority", "options": [{"id": "o-h", "name": "High"}, {"id": "o-m", "name": "Medium"}]}]

    def __call__(self, method, url, body):
        if url == "/graphql":
            q, v = body["query"], body.get("variables") or {}
            if "organization(login" in q:
                return 200, {"data": {"organization": {"projectV2": {"id": "P1", "fields": {"nodes": self.fields()}}}}}
            if "fieldValueByName" in q:
                return 200, {"data": {"node": {"fieldValueByName": {"name": self.status}}}}
            if "updateProjectV2ItemFieldValue" in q:
                if v.get("f") == "F1":
                    self.status = self.OPTIONS[v["o"]]
                    self.log.append(("status", self.status))
                return 200, {"data": {"updateProjectV2ItemFieldValue": {"projectV2Item": {"id": "PVTI_9"}}}}
            return 200, {"data": {}}
        if method == "GET" and url.endswith("/issues/9"):
            return 200, {"number": 9, "node_id": "I_9", "state": self.state}
        if method == "PATCH" and url.endswith("/issues/9"):
            new = (body or {}).get("state", self.state)
            if new != self.state:
                self.log.append(("state", new))
            self.state = new
            if new == "open" and self.status == "Done":
                self.state = "closed"            # auto-close workflow
            elif new == "open" and self.flaky_reclose:
                self.flaky_reclose = False
                self.state = "closed"            # one-off async flip
            if self.state == "closed" and new == "closed":
                self.status = "Done"             # item-closed workflow
            return 200, {"number": 9, "node_id": "I_9", "state": self.state}
        return 404, {"message": f"unexpected {method} {url}"}


def _ticket_at(st, column):
    tid = st.create("Regression", "obj", priority="medium")["ticket_id"]
    st.assign(tid, "bot-001")
    st.set_meta_quiet(tid, github_issue=9, github_project_item_id="PVTI_9")
    st.move(tid, column)
    return tid


def _sync(st, tid, fake):
    g = GitHubSync(st, token="t", repo="me/repo", project="me/3", transport=fake)
    g.verify_delay = 0
    return g.sync(tid)


def test_done_to_in_review_reopens_and_stays_open(control, monkeypatch):
    monkeypatch.setenv("AIBOTS_GITHUB_SYNC", "0")
    st = TicketStore(load_settings())
    tid = _ticket_at(st, "in-review")
    fake = FakeGitHub(state="closed", status="Done")
    r = _sync(st, tid, fake)
    assert fake.state == "open" and fake.status == "In-Review"
    # Status moved off Done before the reopen.
    assert fake.log.index(("status", "In-Review")) < fake.log.index(("state", "open"))
    assert r["warnings"] == []


def test_in_review_to_done_closes_with_done_status(control, monkeypatch):
    monkeypatch.setenv("AIBOTS_GITHUB_SYNC", "0")
    st = TicketStore(load_settings())
    tid = _ticket_at(st, "done")
    fake = FakeGitHub(state="open", status="In-Review")
    r = _sync(st, tid, fake)
    assert fake.state == "closed" and fake.status == "Done"
    assert fake.log.index(("status", "Done")) < fake.log.index(("state", "closed"))
    assert r["warnings"] == []


def test_read_back_repairs_async_reclose(control, monkeypatch):
    monkeypatch.setenv("AIBOTS_GITHUB_SYNC", "0")
    st = TicketStore(load_settings())
    tid = _ticket_at(st, "in-review")
    fake = FakeGitHub(state="closed", status="Done", flaky_reclose=True)
    r = _sync(st, tid, fake)
    assert fake.state == "open" and fake.status == "In-Review"
    assert any("repairing" in a for a in r["actions"])
    assert r["warnings"] == []


def test_old_order_would_have_reclosed(control):
    """Documents the bug: reopening while Status is still Done gets auto-closed."""
    fake = FakeGitHub(state="closed", status="Done")
    fake("PATCH", "/repos/me/repo/issues/9", {"state": "open"})
    assert fake.state == "closed"


def test_no_readback_when_state_unchanged(control, monkeypatch):
    monkeypatch.setenv("AIBOTS_GITHUB_SYNC", "0")
    st = TicketStore(load_settings())
    tid = _ticket_at(st, "in-review")
    fake = FakeGitHub(state="open", status="In-Review")
    calls = []
    def spy(method, url, body):
        calls.append((method, url, (body or {}).get("query", "")))
        return fake(method, url, body)
    _sync(st, tid, spy)
    assert not any("fieldValueByName" in c[2] for c in calls)
