"""Markdown ticket store. Folder location is canonical; front-matter `status` mirrors it."""
from __future__ import annotations

import fcntl
import json
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable

from scripts.config import Settings, load_settings
from scripts.ticket_sync import md_utils as md
from scripts.ticket_sync import visualization as viz

EDITABLE_META = {"title", "priority", "labels", "assignee_bot", "github_issue", "github_project_item_id"}
SECTION_FIELDS = {
    "objective": "Objective",
    "requirements": "Requirements",
    "context": "Context",
    "acceptance_criteria": "Acceptance Criteria",
    "attachments": "Attachments",
    "final_review": "Final Review",
}


class TicketError(ValueError):
    pass


class TicketStore:
    def __init__(self, settings: Settings | None = None, syncer: Callable[[str, str], Any] | None = None):
        self.s = settings or load_settings()
        self.syncer = syncer  # callable(ticket_id, event) -> result; default uses github_sync
        for col in self.s.columns:
            (self.s.tickets_dir / col).mkdir(parents=True, exist_ok=True)
        self.s.attachments_dir.mkdir(parents=True, exist_ok=True)

    # ---------- locking / paths ----------
    @contextmanager
    def _lock(self):
        lock_path = self.s.state_dir / "tickets.lock"
        with open(lock_path, "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def _validate_column(self, col: str) -> str:
        col = (col or "").strip().lower().replace("_", "-").replace(" ", "-")
        aliases = {"todo": "to-do", "inprogress": "in-progress", "inreview": "in-review", "review": "in-review"}
        col = aliases.get(col, col)
        if col not in self.s.columns:
            raise TicketError(f"unknown column {col!r}; expected one of {self.s.columns}")
        return col

    @staticmethod
    def _validate_id(ticket_id: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}", ticket_id or ""):
            raise TicketError(f"invalid ticket id {ticket_id!r}")
        return ticket_id

    def find(self, ticket_id: str) -> Path:
        self._validate_id(ticket_id)
        hits = [p for col in self.s.columns for p in [(self.s.tickets_dir / col / f"{ticket_id}.md")] if p.exists()]
        if not hits:
            raise TicketError(f"no such ticket: {ticket_id}")
        if len(hits) > 1:
            raise TicketError(f"ticket {ticket_id} exists in several columns: {[str(h) for h in hits]}")
        return hits[0]

    def _read(self, path: Path) -> tuple[dict, str]:
        meta, body = md.parse(path.read_text(encoding="utf-8"))
        meta["status"] = path.parent.name  # folder is canonical
        return meta, body

    def _write(self, path: Path, meta: dict, body: str) -> None:
        meta["status"] = path.parent.name
        tmp = path.with_suffix(".md.tmp")
        tmp.write_text(md.render(meta, body), encoding="utf-8")
        tmp.replace(path)

    # ---------- post-mutation hooks ----------
    def _after(self, ticket_id: str, event: str, message: str) -> dict:
        result: dict = {}
        if self.s.sync_after_mutation:
            try:
                if self.syncer is not None:
                    result["github"] = self.syncer(ticket_id, event)
                else:
                    from scripts.ticket_sync.github_sync import sync_ticket
                    result["github"] = sync_ticket(ticket_id, event=event, store=self)
            except Exception as e:  # sync failures never lose the local change
                result["github"] = {"ok": False, "error": str(e)}
        if self.s.auto_commit:
            result["commit"] = self._git_commit(message)
        return result

    def _git_commit(self, message: str) -> str:
        root = self.s.root
        if not (root / ".git").exists():
            return "skipped (control repo is not a git repo)"
        try:
            subprocess.run(["git", "-C", str(root), "add", "-A", "tickets", "attachments"], check=True, capture_output=True)
            r = subprocess.run(["git", "-C", str(root), "diff", "--cached", "--quiet", "--", "tickets", "attachments"])
            if r.returncode == 0:
                return "nothing to commit"
            subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", message, "--", "tickets", "attachments"],
                           check=True, capture_output=True)
            return subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
        except subprocess.CalledProcessError as e:
            return f"commit failed: {(e.stderr or b'').decode(errors='replace')[:200]}"

    # ---------- API ----------
    def create(self, title: str, objective: str, context: list[str] | str | None = None,
               requirements: list[str] | str | None = None,
               acceptance_criteria: list[str] | None = None, attachments: list[str] | None = None,
               priority: str = "medium", labels: list[str] | None = None, status: str = "backlog",
               ticket_id: str | None = None) -> dict:
        if not title or not title.strip():
            raise TicketError("title is required")
        if priority not in md.PRIORITIES:
            raise TicketError(f"priority must be one of {md.PRIORITIES}")
        status = self._validate_column(status)
        with self._lock():
            base = ticket_id or f"{md.today()}_{md.slugify(title)}"
            self._validate_id(base)
            tid, n = base, 2
            while any((self.s.tickets_dir / c / f"{tid}.md").exists() for c in self.s.columns):
                tid = f"{base}-{n}"
                n += 1
            stored = self._store_attachments(tid, attachments or [])
            ctx = context if isinstance(context, str) else md.bullet_list(context, empty="- (none)")
            reqs = requirements if isinstance(requirements, str) else md.bullet_list(requirements, empty="- (none)")
            body = md.build_body({
                "Objective": objective.strip(),
                "Requirements": reqs,
                "Context": ctx,
                "Acceptance Criteria": md.bullet_list(acceptance_criteria, checkbox=True, empty="- [ ] (to be defined)"),
                "Attachments": md.bullet_list(stored),
                "Visualization": viz.pending_visualization_section(),
                "Execution Log": "",
                "Final Review": "- (filled when done)",
            })
            meta = {
                "id": tid, "title": title.strip(), "status": status, "assignee_bot": None,
                "github_issue": None, "github_project_item_id": None, "priority": priority,
                "labels": list(labels or []), "created_at": md.today(), "updated_at": md.today(),
            }
            path = self.s.tickets_dir / status / f"{tid}.md"
            self._write(path, meta, body)
        extra = self._after(tid, "create", f"tickets: create {tid}")
        return {"ticket_id": tid, "path": str(path.relative_to(self.s.root)), **extra}

    def find_by_github_issue(self, github_issue: int) -> dict | None:
        """Return a short listing dict for the ticket bound to a GitHub issue number, if any."""
        try:
            number = int(github_issue)
        except (TypeError, ValueError):
            return None
        for row in self.list():
            if row.get("github_issue") == number:
                return row
        return None

    def import_github_issue(
        self,
        github_issue: int,
        title: str,
        objective: str,
        context: list[str] | str | None = None,
        acceptance_criteria: list[str] | None = None,
        priority: str = "medium",
        labels: list[str] | None = None,
        status: str = "backlog",
        github_project_item_id: str | None = None,
        ticket_id: str | None = None,
    ) -> dict:
        """Create (or reuse) a local Markdown ticket bound to an existing GitHub issue.

        Sets github_issue (and optional project item id) before the post-create sync so
        github_sync updates that issue instead of opening a duplicate. Idempotent.
        """
        if not title or not title.strip():
            raise TicketError("title is required")
        if priority not in md.PRIORITIES:
            raise TicketError(f"priority must be one of {md.PRIORITIES}")
        try:
            number = int(github_issue)
        except (TypeError, ValueError) as e:
            raise TicketError("github_issue must be a positive integer") from e
        if number <= 0:
            raise TicketError("github_issue must be a positive integer")
        status = self._validate_column(status)
        # Keep from-ui so later ticket_sync_github updates do not drop provenance.
        # Do not persist awaiting-triage — the poller removes that pickup label.
        drop = {"awaiting-triage"}
        clean_labels = []
        for lab in labels or []:
            lab = str(lab).strip()
            if not lab or lab in drop or lab.startswith(("status/", "bot/", "priority/")):
                continue
            if lab not in clean_labels:
                clean_labels.append(lab)
        if "from-ui" not in clean_labels:
            clean_labels.append("from-ui")

        with self._lock():
            existing = None
            for col in self.s.columns:
                for pth in (self.s.tickets_dir / col).glob("*.md"):
                    try:
                        meta, _ = self._read(pth)
                    except Exception:
                        continue
                    if meta.get("github_issue") == number:
                        existing = {"ticket_id": meta.get("id") or pth.stem,
                                    "path": str(pth.relative_to(self.s.root)),
                                    "status": col}
                        break
                if existing:
                    break
            if existing:
                if github_project_item_id:
                    epath = self.find(existing["ticket_id"])
                    emeta, ebody = self._read(epath)
                    if not emeta.get("github_project_item_id"):
                        emeta["github_project_item_id"] = github_project_item_id
                        self._write(epath, emeta, ebody)
                return {**existing, "imported": False, "existing": True}

            base = ticket_id or f"{md.today()}_{md.slugify(title)}"
            self._validate_id(base)
            tid, n = base, 2
            while any((self.s.tickets_dir / c / f"{tid}.md").exists() for c in self.s.columns):
                tid = f"{base}-{n}"
                n += 1
            ctx = context if isinstance(context, str) else md.bullet_list(context, empty="- (none)")
            body = md.build_body({
                "Objective": (objective or "").strip() or title.strip(),
                "Context": ctx,
                "Acceptance Criteria": md.bullet_list(acceptance_criteria, checkbox=True, empty="- [ ] (to be defined)"),
                "Attachments": md.bullet_list([]),
                "Visualization": viz.pending_visualization_section(),
                "Execution Log": "",
                "Final Review": "- (filled when done)",
            })
            meta = {
                "id": tid, "title": title.strip(), "status": status, "assignee_bot": None,
                "github_issue": number, "github_project_item_id": github_project_item_id,
                "priority": priority, "labels": clean_labels,
                "created_at": md.today(), "updated_at": md.today(),
            }
            path = self.s.tickets_dir / status / f"{tid}.md"
            self._write(path, meta, body)
        extra = self._after(tid, "import", f"tickets: import github #{number} as {tid}")
        return {"ticket_id": tid, "path": str(path.relative_to(self.s.root)),
                "imported": True, "existing": False, **extra}

    def _store_attachments(self, tid: str, attachments: list[str]) -> list[str]:
        out = []
        for a in attachments:
            src = Path(a).expanduser()
            if not src.is_absolute():
                src = (self.s.root / a)
            if src.is_file():
                dest_dir = self.s.attachments_dir / tid
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / src.name
                if src.resolve() != dest.resolve():
                    shutil.copy2(src, dest)
                out.append(str(dest.relative_to(self.s.root)))
            else:
                out.append(str(a))  # a URL or a reference; kept as-is
        return out

    def attachment_paths(self, ticket_id: str) -> list[Path]:
        d = self.s.attachments_dir / ticket_id
        return sorted(p for p in d.iterdir() if p.is_file()) if d.exists() else []

    def get(self, ticket_id: str) -> dict:
        path = self.find(ticket_id)
        meta, body = self._read(path)
        vmeta = viz.visualization_from_body(body)
        return {
            "ticket_id": ticket_id, "path": str(path.relative_to(self.s.root)), "metadata": meta,
            "sections": md.sections(body), "acceptance_criteria": md.acceptance_criteria(body),
            "visualization": viz.visualization_summary(vmeta),
            "markdown": path.read_text(encoding="utf-8"),
        }

    def update(self, ticket_id: str, patch: dict) -> dict:
        if not isinstance(patch, dict) or not patch:
            raise TicketError("patch must be a non-empty object")
        with self._lock():
            path = self.find(ticket_id)
            meta, body = self._read(path)
            changed = []
            for k, v in patch.items():
                if k in ("status", "id", "created_at"):
                    raise TicketError(f"{k} cannot be patched (use ticket_move for status)")
                if k in EDITABLE_META:
                    if k == "priority" and v not in md.PRIORITIES:
                        raise TicketError(f"priority must be one of {md.PRIORITIES}")
                    if k == "labels" and not isinstance(v, list):
                        raise TicketError("labels must be a list")
                    meta[k] = v
                elif k in SECTION_FIELDS:
                    if isinstance(v, list):
                        v = md.bullet_list(v, checkbox=(k == "acceptance_criteria"))
                    body = md.set_section(body, SECTION_FIELDS[k], str(v))
                elif k == "sections" and isinstance(v, dict):
                    for name, content in v.items():
                        if str(name) == "Visualization" and viz.looks_like_a2ui_dump(str(content)):
                            raise TicketError(
                                "do not dump A2UI JSON into the ticket body; "
                                "use ticket_submit_visualization"
                            )
                        body = md.set_section(body, str(name), str(content))
                else:
                    raise TicketError(f"unknown patch field {k!r}")
                changed.append(k)
            meta["updated_at"] = md.today()
            self._write(path, meta, body)
        extra = self._after(ticket_id, "update", f"tickets: update {ticket_id} ({', '.join(changed)})")
        return {"ticket_id": ticket_id, "changed": changed, **extra}

    def move(self, ticket_id: str, to_column: str) -> dict:
        to_column = self._validate_column(to_column)
        with self._lock():
            path = self.find(ticket_id)
            frm = path.parent.name
            meta, body = self._read(path)
            dest = self.s.tickets_dir / to_column / path.name
            if frm != to_column:
                path.replace(dest)
            meta["updated_at"] = md.today()
            self._write(dest, meta, body)
        extra = self._after(ticket_id, "move", f"tickets: move {ticket_id} {frm} -> {to_column}")
        return {"ticket_id": ticket_id, "from": frm, "to": to_column, **extra}

    def assign(self, ticket_id: str, bot_id: str | None) -> dict:
        if bot_id:
            reg = self.s.registry()
            if reg and bot_id not in reg:
                raise TicketError(f"unknown bot {bot_id!r}; registered: {sorted(reg)}")
        with self._lock():
            path = self.find(ticket_id)
            meta, body = self._read(path)
            meta["assignee_bot"] = bot_id or None
            meta["updated_at"] = md.today()
            self._write(path, meta, body)
        extra = self._after(ticket_id, "assign", f"tickets: assign {ticket_id} -> {bot_id}")
        return {"ticket_id": ticket_id, "assignee_bot": bot_id, **extra}

    def add_log(self, ticket_id: str, heading: str, lines: list[str], section: str = "Execution Log",
                sync: bool = True) -> dict:
        with self._lock():
            path = self.find(ticket_id)
            meta, body = self._read(path)
            entry = f"## {heading}\n" + "\n".join(f"- {l}" if not l.startswith("- ") else l for l in lines if l)
            body = md.append_section(body, section, entry)
            meta["updated_at"] = md.today()
            self._write(path, meta, body)
        extra = self._after(ticket_id, "update", f"tickets: log {ticket_id}: {heading}") if sync else {}
        return {"ticket_id": ticket_id, "heading": heading, **extra}

    def add_review_note(self, ticket_id: str, note: str, turn: int | None = None, final: bool = False) -> dict:
        if not note or not note.strip():
            raise TicketError("note is required")
        path = self.find(ticket_id)
        _, body = self._read(path)
        if final:
            with self._lock():
                meta, body = self._read(path)
                text = note.strip()
                guard = self._visualization_claim_guard(body, note)
                if guard:
                    text += "\n- " + guard
                body = md.set_section(body, "Final Review", text)
                meta["updated_at"] = md.today()
                self._write(path, meta, body)
            extra = self._after(ticket_id, "update", f"tickets: final review {ticket_id}")
            return {"ticket_id": ticket_id, "final": True, **extra}
        turn = turn or max(md.count_turns(body), 1)
        lines = [l.rstrip() for l in note.strip().splitlines() if l.strip()]
        lines.insert(0, f"Reviewed at {md.now_stamp()}")
        guard = self._visualization_claim_guard(body, note)
        if guard:
            lines.append(guard)
        return self.add_log(ticket_id, f"Turn {turn} Review (superagent)", lines)

    @staticmethod
    def _visualization_claim_guard(body: str, note: str) -> str | None:
        """A review note may only say a visualization is published if the section says so."""
        if not viz.claims_published(note):
            return None
        status = viz.visualization_from_body(body).get("status")
        if status == "published":
            return None
        return (f"Guard (control plane): this note says a visualization was published, but the ticket's "
                f"Visualization status is `{status}`. Nothing is published until ticket_submit_visualization "
                f"succeeds; treat the claim above as unconfirmed.")

    def list(self, status: str | None = None, assignee_bot: str | None = None) -> list[dict]:
        cols = [self._validate_column(status)] if status else self.s.columns
        out = []
        for col in cols:
            for p in sorted((self.s.tickets_dir / col).glob("*.md")):
                try:
                    meta, _ = self._read(p)
                except Exception as e:  # keep listing even if one file is broken
                    out.append({"ticket_id": p.stem, "status": col, "error": str(e)})
                    continue
                if assignee_bot and meta.get("assignee_bot") != assignee_bot:
                    continue
                out.append({k: meta.get(k) for k in ("id", "title", "status", "assignee_bot", "priority",
                                                       "labels", "github_issue", "updated_at")})
        return out

    def set_meta_quiet(self, ticket_id: str, **fields) -> None:
        """Write sync results (github ids) back without triggering another sync."""
        with self._lock():
            path = self.find(ticket_id)
            meta, body = self._read(path)
            meta.update(fields)
            self._write(path, meta, body)

    def _append_attachment_line(self, body: str, relpath: str) -> str:
        secs = md.sections(body)
        existing = secs.get("Attachments", "")
        lines = [ln.rstrip() for ln in existing.splitlines()]
        already = any(relpath in ln for ln in lines)
        if already:
            return body
        cleaned = [ln for ln in lines if ln.strip() and ln.strip() not in ("- (none)", "(none)")]
        cleaned.append(f"- {relpath}")
        return md.set_section(body, "Attachments", "\n".join(cleaned) if cleaned else md.bullet_list([]))

    def load_visualization_messages(self, ticket_id: str) -> list | None:
        path = self.s.attachments_dir / ticket_id / viz.ARTIFACT_NAME
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, list) else None

    def visualization_artifact_path(self, ticket_id: str) -> "Path":
        return self.s.attachments_dir / ticket_id / viz.ARTIFACT_NAME

    def visualization_revision(self, ticket_id: str) -> str | None:
        path = self.visualization_artifact_path(ticket_id)
        if not path.is_file():
            return None
        try:
            return viz.artifact_revision(path)
        except OSError:
            return None

    def visualization_payload(self, ticket_id: str) -> dict:
        t = self.get(ticket_id)
        meta = viz.visualization_from_body(md.parse(t["markdown"])[1])
        messages = self.load_visualization_messages(ticket_id)
        error = None
        if meta.get("status") == "published" and messages is None:
            error = "published visualization artifact is missing or unreadable"
            if meta.get("status") == "published":
                meta = {**meta, "status": meta.get("status"), "error": error}
        elif meta.get("status") == "invalid" and messages:
            error = meta.get("error") or "snapshot failed validation"
        revision = self.visualization_revision(ticket_id) if messages is not None else None
        return viz.visualization_api_payload(ticket_id, meta, messages, error=error, revision=revision)

    def submit_visualization(
        self,
        ticket_id: str,
        *,
        skipped: bool = False,
        skip_reason: str | None = None,
        messages=None,
        component: str | None = None,
        reason: str | None = None,
    ) -> dict:
        """Publish or skip the ticket's A2UI v1.0 final-work snapshot.

        On validation failure the previous published artifact and section are
        left untouched and errors are returned (the ticket is not marked invalid).
        """
        self.find(ticket_id)  # must exist
        from datetime import date
        today = date.today().isoformat()

        if skipped:
            if not (skip_reason or "").strip():
                return {"ok": False, "ticket_id": ticket_id, "errors": ["skip_reason is required when skipped is true"]}
            reason_text = skip_reason.strip()
            errs = []
            scanned, redacted = viz._scan_text(reason_text, location="skip_reason", errors=errs)
            if errs:
                return {"ok": False, "ticket_id": ticket_id, "errors": errs}
            with self._lock():
                path = self.find(ticket_id)
                meta, body = self._read(path)
                body = md.set_section(body, "Visualization", viz.format_visualization_section({
                    "status": "skipped",
                    "skip_reason": scanned,
                    "published_at": today,
                }))
                entry = f"## Visualization\n- Visualization skipped: {scanned}"
                body = md.append_section(body, "Execution Log", entry)
                meta["updated_at"] = md.today()
                self._write(path, meta, body)
            extra = self._after(ticket_id, "update", f"tickets: visualization skipped {ticket_id}")
            return {"ok": True, "ticket_id": ticket_id, "status": "skipped", "skip_reason": scanned,
                    "redacted": redacted, **extra}

        parsed, err = viz.parse_messages(messages)
        if err:
            return {"ok": False, "ticket_id": ticket_id, "errors": [err]}
        path = self.find(ticket_id)
        tmeta, _ = self._read(path)
        result = viz.validate_snapshot(
            parsed,
            component=component,
            reason=reason,
            root=self.s.root,
            ticket_id=ticket_id,
            github_issue=tmeta.get("github_issue"),
        )
        if not result.ok:
            return {"ok": False, "ticket_id": ticket_id, "errors": result.errors}

        reason_text = (reason or "").strip()
        errs = []
        scanned_reason, r1 = viz._scan_text(reason_text, location="reason", errors=errs)
        if errs:
            return {"ok": False, "ticket_id": ticket_id, "errors": errs}

        rel = viz.artifact_relpath(ticket_id)
        payload = json.dumps(result.messages, ensure_ascii=False, indent=2) + "\n"
        encoded = payload.encode("utf-8")
        if len(encoded) > viz.MAX_ARTIFACT_BYTES:
            return {"ok": False, "ticket_id": ticket_id, "errors": [f"artifact exceeds {viz.MAX_ARTIFACT_BYTES} bytes"]}

        surface_catalog = viz._surface_default_catalog(result.messages or [])
        comps = []
        for msg in result.messages or []:
            typ = viz._message_type(msg) if isinstance(msg, dict) else None
            if typ in {"createSurface", "updateComponents"} and isinstance(msg.get(typ), dict):
                comps.extend(c for c in (msg[typ].get("components") or []) if isinstance(c, dict))
        catalog_id = viz.declared_kanban_catalog_id(comps, surface_catalog) or viz.KANBAN_VIZ_CATALOG_ID_V1

        with self._lock():
            path = self.find(ticket_id)
            meta, body = self._read(path)
            dest_dir = self.s.attachments_dir / ticket_id
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / viz.ARTIFACT_NAME
            tmp = dest.with_suffix(".json.tmp")
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(dest)
            body = md.set_section(body, "Visualization", viz.format_visualization_section({
                "status": "published",
                "component": result.component,
                "reason": scanned_reason,
                "catalog_id": catalog_id,
                "protocol_version": viz.PROTOCOL_VERSION,
                "surface_id": result.surface_id,
                "artifact": rel,
                "published_at": today,
            }))
            body = self._append_attachment_line(body, rel)
            entry = f"## Visualization\n- Visualization published: {result.component}"
            body = md.append_section(body, "Execution Log", entry)
            meta["updated_at"] = md.today()
            self._write(path, meta, body)
        extra = self._after(ticket_id, "update", f"tickets: visualization published {ticket_id}")
        return {
            "ok": True, "ticket_id": ticket_id, "status": "published",
            "component": result.component, "artifact": rel,
            "surface_id": result.surface_id, "redacted": result.redacted or r1,
            **extra,
        }

    def bot_workspace(self, bot_id: str) -> Path:
        reg = self.s.registry() or {}
        info = reg.get(bot_id) or {}
        if reg and bot_id not in reg:
            raise TicketError(f"unknown bot {bot_id!r}")
        return Path(info.get("workspace") or (self.s.workspaces_root / bot_id))

    def submit_visualization_file(
        self,
        ticket_id: str,
        path: str | None = None,
        *,
        component: str | None = None,
        reason: str | None = None,
        bot_id: str | None = None,
        require_ticket_match: bool = False,
    ) -> dict:
        """Publish (or skip) a visualization from a snapshot file in the assigned bot's workspace.

        ``path`` is relative to the bot workspace (default ``.ticket/visualization.json``) or an
        absolute path inside it. The resolved file must stay inside that workspace, be a regular
        ``.json`` file, and be at most ``MAX_SUBMIT_FILE_BYTES``. The file holds either a JSON array
        of A2UI messages (then ``component``/``reason`` are required) or an object
        ``{ticket_id?, component, reason, messages}`` / ``{ticket_id?, skipped: true, skip_reason}``.
        Validation, redaction, artifact writing and sync are the same as submit_visualization.
        """
        tmeta = self.get(ticket_id)["metadata"]
        bot_id = bot_id or tmeta.get("assignee_bot")
        if not bot_id:
            return {"ok": False, "ticket_id": ticket_id, "errors": ["ticket has no assignee_bot; cannot resolve a workspace"]}
        try:
            ws = self.bot_workspace(bot_id).resolve()
        except TicketError as e:
            return {"ok": False, "ticket_id": ticket_id, "errors": [str(e)]}
        rel = path or viz.WORKER_SNAPSHOT_RELPATH
        cand = Path(rel)
        full = (cand if cand.is_absolute() else ws / cand).resolve()
        if full != ws and ws not in full.parents:
            return {"ok": False, "ticket_id": ticket_id, "errors": [f"path is outside the {bot_id} workspace"]}
        if full.suffix.lower() != ".json":
            return {"ok": False, "ticket_id": ticket_id, "errors": ["snapshot file must be a .json file"]}
        if not full.is_file():
            return {"ok": False, "ticket_id": ticket_id, "errors": [f"no snapshot file at {full.relative_to(ws)}"]}
        size = full.stat().st_size
        if size > viz.MAX_SUBMIT_FILE_BYTES:
            return {"ok": False, "ticket_id": ticket_id, "errors": [
                f"snapshot file is {size} bytes; limit is {viz.MAX_SUBMIT_FILE_BYTES} (aggregate or sample the data)"]}
        try:
            data = json.loads(full.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            return {"ok": False, "ticket_id": ticket_id, "errors": [f"snapshot file is not valid JSON: {e}"]}
        src = str(full.relative_to(ws))
        if isinstance(data, dict):
            fid = data.get("ticket_id")
            if fid and fid != ticket_id:
                return {"ok": False, "ticket_id": ticket_id, "errors": [f"snapshot file is for ticket {fid!r}"]}
            if require_ticket_match and not fid:
                return {"ok": False, "ticket_id": ticket_id, "errors": ["snapshot file has no ticket_id"]}
            if data.get("skipped"):
                res = self.submit_visualization(ticket_id, skipped=True, skip_reason=data.get("skip_reason"))
                return {**res, "source": src}
            messages = data.get("messages")
            component = component or data.get("component")
            reason = reason or data.get("reason")
        elif isinstance(data, list):
            if require_ticket_match:
                return {"ok": False, "ticket_id": ticket_id, "errors": ["snapshot file has no ticket_id"]}
            messages = data
        else:
            return {"ok": False, "ticket_id": ticket_id, "errors": ["snapshot file must be a JSON array or object"]}
        res = self.submit_visualization(ticket_id, messages=messages, component=component, reason=reason)
        return {**res, "source": src}

    def update_visualization(
        self,
        ticket_id: str,
        *,
        revision: str | None,
        component: str | None,
        tasks=None,
        source: str | None = None,
    ) -> dict:
        """Reviewer Save: replace only the bound Gantt tasks or Mermaid source.

        v1 snapshots and AgGrid / GraphicWalker / GeoMap are rejected. A
        revision mismatch returns conflict=True without writing. Official
        acceptance criteria are not changed.
        """
        self.find(ticket_id)
        t = self.get(ticket_id)
        meta = viz.visualization_from_body(md.parse(t["markdown"])[1])
        if meta.get("status") != "published":
            return {"ok": False, "ticket_id": ticket_id, "errors": ["visualization is not published"]}
        published_component = meta.get("component")
        if component != published_component:
            return {"ok": False, "ticket_id": ticket_id, "errors": [
                f"component {component!r} does not match the published widget {published_component!r}"
            ]}
        if component not in viz.SAVEABLE_WIDGETS:
            return {"ok": False, "ticket_id": ticket_id, "errors": [
                f"{component} does not support Save (in-memory only)"
            ]}
        catalog_id = meta.get("catalog_id") or ""
        if catalog_id != viz.KANBAN_VIZ_CATALOG_ID_V2:
            return {"ok": False, "ticket_id": ticket_id, "errors": [
                "Save is only allowed for kanban-viz v2 snapshots; v1 snapshots stay read-only"
            ]}

        current_rev = self.visualization_revision(ticket_id)
        expected = (revision or "").strip().strip('"')
        if not expected:
            return {"ok": False, "ticket_id": ticket_id, "errors": ["revision is required"]}
        if current_rev is None:
            return {"ok": False, "ticket_id": ticket_id, "errors": ["published visualization artifact is missing or unreadable"]}
        if expected != current_rev:
            return {
                "ok": False,
                "conflict": True,
                "ticket_id": ticket_id,
                "revision": current_rev,
                "errors": ["revision does not match the current artifact"],
            }

        messages = self.load_visualization_messages(ticket_id)
        if messages is None:
            return {"ok": False, "ticket_id": ticket_id, "errors": ["published visualization artifact is missing or unreadable"]}

        patched, err = viz.substitute_bound_data(
            messages, component=component, tasks=tasks, source=source,
        )
        if err or patched is None:
            return {"ok": False, "ticket_id": ticket_id, "errors": [err or "could not apply edits"]}

        path = self.find(ticket_id)
        tmeta, _ = self._read(path)
        result = viz.validate_snapshot(
            patched,
            component=component,
            reason=meta.get("reason") or "Reviewer update",
            root=self.s.root,
            ticket_id=ticket_id,
            github_issue=tmeta.get("github_issue"),
            require_reason=False,
        )
        if not result.ok:
            return {"ok": False, "ticket_id": ticket_id, "errors": result.errors}

        rel = viz.artifact_relpath(ticket_id)
        payload = json.dumps(result.messages, ensure_ascii=False, indent=2) + "\n"
        encoded = payload.encode("utf-8")
        if len(encoded) > viz.MAX_ARTIFACT_BYTES:
            return {"ok": False, "ticket_id": ticket_id, "errors": [f"artifact exceeds {viz.MAX_ARTIFACT_BYTES} bytes"]}

        from datetime import date, datetime
        today = date.today().isoformat()
        updated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

        # Re-check revision under the lock so a racing Save cannot clobber.
        with self._lock():
            latest = self.visualization_revision(ticket_id)
            if latest != expected:
                return {
                    "ok": False,
                    "conflict": True,
                    "ticket_id": ticket_id,
                    "revision": latest,
                    "errors": ["revision does not match the current artifact"],
                }
            path = self.find(ticket_id)
            tmeta, body = self._read(path)
            # Confirm official AC are left untouched by operating only on
            # Visualization, Attachments (already listed), and Execution Log.
            dest_dir = self.s.attachments_dir / ticket_id
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / viz.ARTIFACT_NAME
            tmp = dest.with_suffix(".json.tmp")
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(dest)
            section = {
                "status": "published",
                "component": result.component,
                "reason": meta.get("reason") or "",
                "catalog_id": catalog_id,
                "protocol_version": viz.PROTOCOL_VERSION,
                "surface_id": result.surface_id,
                "artifact": rel,
            }
            if meta.get("published_at"):
                section["published_at"] = meta["published_at"]
            section["updated_at"] = updated_at
            body = md.set_section(body, "Visualization", viz.format_visualization_section(section))
            entry = f"## Visualization\n- Visualization updated by reviewer: {result.component}"
            body = md.append_section(body, "Execution Log", entry)
            tmeta["updated_at"] = md.today()
            self._write(path, tmeta, body)

        new_rev = viz.artifact_revision(self.visualization_artifact_path(ticket_id))
        extra = self._after(ticket_id, "update", f"tickets: visualization updated {ticket_id}")
        return {
            "ok": True,
            "ticket_id": ticket_id,
            "status": "published",
            "component": result.component,
            "artifact": rel,
            "surface_id": result.surface_id,
            "revision": new_rev,
            "redacted": result.redacted,
            **extra,
        }

