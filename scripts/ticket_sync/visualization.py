"""A2UI v1.0 final-work visualization: catalog, section metadata, validation, storage."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "1.0"
BASIC_CATALOG_ID = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
KANBAN_VIZ_CATALOG_ID = "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json"
SUPPORTED_CATALOG_IDS = (BASIC_CATALOG_ID, KANBAN_VIZ_CATALOG_ID)
ARTIFACT_NAME = "a2ui-v1.json"
MAX_ARTIFACT_BYTES = 2 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 50
MAX_CELL_CHARS = 4_096
PRIMARY_WIDGETS = ("AgGrid", "GraphicWalker", "GanttChart")
ALLOWED_MESSAGE_TYPES = frozenset({"createSurface", "updateComponents", "updateDataModel"})
REJECTED_MESSAGE_TYPES = frozenset({"deleteSurface", "callRendererFunction", "agentFunctionResponse"})
VIZ_STATUSES = ("pending", "published", "skipped", "invalid", "missing")
PENDING_SECTION = (
    "- status: pending\n"
    "- (worker publishes a catalog snapshot, or skips with a reason)"
)
VISUALIZATION_REQUIREMENT = (
    "As the last step, call ticket_submit_visualization with a valid A2UI v1.0 "
    "snapshot of the final work, choosing AgGrid, GraphicWalker, or GanttChart, "
    "or skip with a reason if there is no natural visual."
)

# High-confidence secrets: reject the submit rather than store them.
SECRET_RE = re.compile(
    r"(?i)(?:github_pat_|ghp_|gho_|ghu_|ghs_|ghr_|sk-or-v1-|sk-or-|sk-[A-Za-z0-9]{16,}|Bearer\s+)[A-Za-z0-9._\-]+"
    r"|(?:GITHUB_TOKEN|SIMULAR_BOX_TOKEN|OPENROUTER[A-Z0-9_]*|BOX_TOKEN|KANBAN_INVITE_CODE|AUTHORIZATION)\s*[:=]\s*\S+"
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
REMOTE_URL_RE = re.compile(r"(?i)\b(?:https?://|ftp://|javascript:|data:)", re.I)
HTML_RE = re.compile(r"(?i)<\s*(script|iframe|object|embed|link|style|img|svg|form|html|body)\b|</\s*script|on[a-z]+\s*=\s*['\"]|javascript:")
TUNNEL_HOST_RE = re.compile(
    r"(?i)\b(?:[\w.-]+\.trycloudflare\.com|[\w.-]+\.ngrok(?:-free)?\.(?:app|io|dev)|[\w.-]+\.loca\.lt|"
    r"[\w.-]+\.localtunnel\.me|[\w.-]+\.cloudflared\.com)\b"
)
COMPONENT_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
META_LINE_RE = re.compile(r"^\s*-\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*?)\s*$")

_catalog_cache: dict[str, dict] = {}


def catalogs_dir(root: Path) -> Path:
    return Path(root) / "catalogs"


def official_schema_dir(root: Path) -> Path:
    return catalogs_dir(root) / "a2ui" / "v1.0"


def kanban_catalog_path(root: Path) -> Path:
    return catalogs_dir(root) / "kanban-viz" / "v1" / "catalog.json"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_kanban_catalog(root: Path) -> dict:
    key = str(kanban_catalog_path(root).resolve())
    if key not in _catalog_cache:
        _catalog_cache[key] = load_json(kanban_catalog_path(root))
    return _catalog_cache[key]


def load_basic_catalog(root: Path) -> dict:
    path = official_schema_dir(root) / "basic_catalog.json"
    key = str(path.resolve())
    if key not in _catalog_cache:
        _catalog_cache[key] = load_json(path)
    return _catalog_cache[key]


def catalog_instructions(root: Path) -> str:
    return str(load_kanban_catalog(root).get("instructions") or "")


def catalog_types(root: Path) -> dict[str, set[str]]:
    basic = set((load_basic_catalog(root).get("components") or {}).keys())
    kanban = set((load_kanban_catalog(root).get("components") or {}).keys())
    return {BASIC_CATALOG_ID: basic, KANBAN_VIZ_CATALOG_ID: kanban}


def pending_visualization_section() -> str:
    return PENDING_SECTION


def parse_visualization_section(text: str | None, *, present: bool | None = None) -> dict[str, Any]:
    """Parse the short `# Visualization` metadata list.

    A missing section is treated as status ``missing``.
    """
    raw = (text or "").strip()
    if present is False or (present is None and not raw):
        return {"status": "missing", "present": False}
    meta: dict[str, Any] = {"present": True, "status": "pending"}
    for line in raw.splitlines():
        m = META_LINE_RE.match(line)
        if not m:
            continue
        meta[m.group(1).lower()] = m.group(2).strip()
    status = str(meta.get("status") or "pending").lower()
    if status not in VIZ_STATUSES:
        status = "invalid"
    meta["status"] = status
    return meta


def visualization_from_body(body: str) -> dict[str, Any]:
    from scripts.ticket_sync import md_utils as md
    secs = md.sections(body)
    if "Visualization" not in secs:
        return parse_visualization_section("", present=False)
    return parse_visualization_section(secs.get("Visualization") or "", present=True)


def format_visualization_section(meta: dict[str, Any]) -> str:
    status = meta.get("status") or "pending"
    order = [
        "status", "component", "reason", "skip_reason", "catalog_id",
        "protocol_version", "surface_id", "artifact", "published_at", "error",
    ]
    lines = []
    seen = set()
    for key in order:
        if key in meta and meta[key] not in (None, ""):
            lines.append(f"- {key}: {meta[key]}")
            seen.add(key)
    for key, val in meta.items():
        if key in seen or key in {"present"} or val in (None, ""):
            continue
        if key == "status":
            continue
        lines.append(f"- {key}: {val}")
    if not lines:
        lines.append(f"- status: {status}")
    return "\n".join(lines)


def looks_like_a2ui_dump(content: str) -> bool:
    """True when a ticket_update is trying to dump A2UI JSON into the section."""
    s = (content or "").strip()
    if not s:
        return False
    if s.startswith("```"):
        body = s.strip("`")
        if "createSurface" in body or "updateComponents" in body or "updateDataModel" in body:
            return True
    if s.startswith("[") or s.startswith("{"):
        try:
            data = json.loads(s)
        except json.JSONDecodeError:
            return "createSurface" in s or "updateComponents" in s
        if isinstance(data, list) and data and isinstance(data[0], dict):
            keys = set(data[0])
            if keys & (ALLOWED_MESSAGE_TYPES | REJECTED_MESSAGE_TYPES | {"version"}):
                return True
        if isinstance(data, dict) and (set(data) & (ALLOWED_MESSAGE_TYPES | REJECTED_MESSAGE_TYPES)):
            return True
    return False


def surface_id_for(ticket_id: str, github_issue: Any = None) -> str:
    if github_issue not in (None, "", 0, "null"):
        try:
            return f"viz_ak_{int(github_issue)}_final"
        except (TypeError, ValueError):
            pass
    sanitized = re.sub(r"[^A-Za-z0-9_]", "_", ticket_id)
    sanitized = re.sub(r"_+", "_", sanitized).strip("_") or "ticket"
    return f"viz_{sanitized}_final"


def artifact_relpath(ticket_id: str) -> str:
    return f"attachments/{ticket_id}/{ARTIFACT_NAME}"


def parse_messages(messages: Any) -> tuple[list[dict] | None, str | None]:
    if messages is None:
        return None, "messages is required unless skipped is true"
    if isinstance(messages, str):
        try:
            messages = json.loads(messages)
        except json.JSONDecodeError as e:
            return None, f"messages is not valid JSON: {e}"
    if not isinstance(messages, list) or not messages:
        return None, "messages must be a non-empty array"
    if not all(isinstance(m, dict) for m in messages):
        return None, "every messages element must be an object"
    return messages, None


def _pointer_parts(path: str) -> list[str] | None:
    if path is None or path == "":
        return []
    if not path.startswith("/"):
        return None
    parts = []
    for raw in path[1:].split("/"):
        parts.append(raw.replace("~1", "/").replace("~0", "~"))
    return parts


def resolve_pointer(model: Any, path: str) -> tuple[bool, Any]:
    parts = _pointer_parts(path)
    if parts is None:
        return False, None
    cur = model
    for part in parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False, None
    return True, cur


def _apply_data_patch(model: dict, path: str, value: Any) -> None:
    parts = _pointer_parts(path or "/")
    if parts is None or not parts:
        if isinstance(value, dict):
            model.clear()
            model.update(value)
        return
    cur: Any = model
    for part in parts[:-1]:
        nxt = part
        if isinstance(cur, dict):
            if nxt not in cur or not isinstance(cur[nxt], (dict, list)):
                cur[nxt] = {}
            cur = cur[nxt]
        else:
            return
    last = parts[-1]
    if isinstance(cur, dict):
        if value is None:
            cur.pop(last, None)
        else:
            cur[last] = value


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    messages: list[dict] | None = None
    component: str | None = None
    surface_id: str | None = None
    data_model: dict | None = None
    redacted: bool = False


def _message_type(msg: dict) -> str | None:
    found = [k for k in list(ALLOWED_MESSAGE_TYPES) + list(REJECTED_MESSAGE_TYPES) if k in msg]
    return found[0] if len(found) == 1 else None


def _collect_components_and_model(messages: list[dict]) -> tuple[str | None, list[dict], dict, list[str]]:
    errors: list[str] = []
    surface_id = None
    components: list[dict] = []
    model: dict = {}
    created = 0
    for i, msg in enumerate(messages):
        typ = _message_type(msg)
        if typ is None:
            errors.append(f"messages[{i}] must contain exactly one of {sorted(ALLOWED_MESSAGE_TYPES)}")
            continue
        payload = msg[typ]
        if typ == "createSurface":
            created += 1
            if not isinstance(payload, dict):
                errors.append(f"messages[{i}].createSurface must be an object")
                continue
            surface_id = payload.get("surfaceId") or surface_id
            if payload.get("sendDataModel") not in (None, False):
                errors.append("sendDataModel must be absent or false")
            if isinstance(payload.get("components"), list):
                components.extend(payload["components"])
            if isinstance(payload.get("dataModel"), dict):
                model = deepcopy(payload["dataModel"])
        elif typ == "updateComponents":
            if not isinstance(payload, dict) or not isinstance(payload.get("components"), list):
                errors.append(f"messages[{i}].updateComponents.components must be an array")
                continue
            sid = payload.get("surfaceId")
            if surface_id and sid and sid != surface_id:
                errors.append(f"messages[{i}] surfaceId {sid!r} does not match {surface_id!r}")
            components.extend(payload["components"])
        elif typ == "updateDataModel":
            if not isinstance(payload, dict) or "value" not in payload:
                errors.append(f"messages[{i}].updateDataModel.value is required")
                continue
            sid = payload.get("surfaceId")
            if surface_id and sid and sid != surface_id:
                errors.append(f"messages[{i}] surfaceId {sid!r} does not match {surface_id!r}")
            _apply_data_patch(model, payload.get("path") or "/", payload.get("value"))
    if created != 1:
        errors.append("the snapshot must contain exactly one createSurface message")
    if not surface_id:
        errors.append("createSurface.surfaceId is required")
    return surface_id, components, model, errors


def _iter_bindings(obj: Any):
    if isinstance(obj, dict):
        if set(obj.keys()) == {"@path"} and isinstance(obj.get("@path"), str):
            yield obj["@path"]
            return
        if "@call" in obj:
            yield from (f for f in ["__function_call__"])
            return
        for v in obj.values():
            yield from _iter_bindings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_bindings(v)


def _table_shapes(model: dict) -> tuple[int, int]:
    """Return (max_rows, max_columns) for array-of-object tables in the data model."""
    max_rows = 0
    max_cols = 0

    def walk(v: Any) -> None:
        nonlocal max_rows, max_cols
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            max_rows = max(max_rows, len(v))
            keys: set[str] = set()
            for row in v:
                keys.update(str(k) for k in row.keys())
            max_cols = max(max_cols, len(keys))
        if isinstance(v, dict):
            for child in v.values():
                walk(child)
        elif isinstance(v, list):
            for child in v:
                if not (isinstance(v, list) and v and all(isinstance(x, dict) for x in v)):
                    walk(child)

    walk(model)
    return max_rows, max_cols


def _scan_text(s: str, *, location: str, errors: list[str]) -> tuple[str, bool]:
    redacted = False
    if SECRET_RE.search(s):
        errors.append(f"secret-like value in {location} (rejected)")
        return s, False
    if REMOTE_URL_RE.search(s) or TUNNEL_HOST_RE.search(s):
        errors.append(f"remote or tunnel URL in {location} is not allowed")
        return s, False
    if HTML_RE.search(s):
        errors.append(f"HTML/script markup in {location} is not allowed")
        return s, False
    if EMAIL_RE.search(s):
        s = EMAIL_RE.sub("***@***", s)
        redacted = True
    if len(s) > MAX_CELL_CHARS:
        s = s[:MAX_CELL_CHARS]
        redacted = True
    return s, redacted


def _sanitize_tree(obj: Any, *, location: str, errors: list[str]) -> tuple[Any, bool]:
    redacted = False
    if isinstance(obj, str):
        return _scan_text(obj, location=location, errors=errors)
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if isinstance(k, str):
                _, _ = _scan_text(k, location=f"{location} key", errors=errors)
            nv, r = _sanitize_tree(v, location=f"{location}.{k}", errors=errors)
            out[k] = nv
            redacted = redacted or r
        return out, redacted
    if isinstance(obj, list):
        out = []
        for i, v in enumerate(obj):
            nv, r = _sanitize_tree(v, location=f"{location}[{i}]", errors=errors)
            out.append(nv)
            redacted = redacted or r
        return out, redacted
    return obj, False


def _rewrite_surface_id(messages: list[dict], surface_id: str) -> list[dict]:
    out = deepcopy(messages)
    for msg in out:
        typ = _message_type(msg)
        if typ and isinstance(msg.get(typ), dict):
            msg[typ]["surfaceId"] = surface_id
    return out


def validate_snapshot(
    messages: list[dict],
    *,
    component: str | None,
    reason: str | None,
    root: Path,
    ticket_id: str,
    github_issue: Any = None,
    canonical_surface: bool = True,
) -> ValidationResult:
    errors: list[str] = []
    if not component or component not in PRIMARY_WIDGETS:
        errors.append(f"component must be one of {PRIMARY_WIDGETS}")
    if not (reason or "").strip():
        errors.append("reason is required when publishing a visualization")

    raw = json.dumps(messages, ensure_ascii=False).encode("utf-8")
    if len(raw) > MAX_ARTIFACT_BYTES:
        return ValidationResult(ok=False, errors=[f"artifact exceeds {MAX_ARTIFACT_BYTES} bytes"])

    stored = deepcopy(messages)
    for i, msg in enumerate(stored):
        if msg.get("version") != PROTOCOL_VERSION:
            errors.append(f"messages[{i}].version must be \"{PROTOCOL_VERSION}\"")
        typ = _message_type(msg)
        rejected = [k for k in REJECTED_MESSAGE_TYPES if k in msg]
        if rejected:
            errors.append(f"messages[{i}] type {rejected[0]} is not allowed in a stored v1 snapshot")
        if typ is None and not rejected:
            errors.append(f"messages[{i}] is not a supported A2UI v1.0 agent_to_renderer message")

    surface_id, components, model, struct_errs = _collect_components_and_model(stored)
    errors.extend(struct_errs)

    types = catalog_types(root)
    basic_types = types[BASIC_CATALOG_ID]
    kanban_types = types[KANBAN_VIZ_CATALOG_ID]
    known = basic_types | kanban_types
    default_catalog = None
    for msg in stored:
        if "createSurface" in msg and isinstance(msg["createSurface"], dict):
            default_catalog = msg["createSurface"].get("catalogId") or BASIC_CATALOG_ID
    if default_catalog and default_catalog not in SUPPORTED_CATALOG_IDS:
        errors.append(f"unsupported catalogId {default_catalog!r}")
        default_catalog = BASIC_CATALOG_ID
    default_catalog = default_catalog or BASIC_CATALOG_ID

    ids = []
    primary_found: list[str] = []
    for i, comp in enumerate(components):
        if not isinstance(comp, dict):
            errors.append(f"components[{i}] must be an object")
            continue
        cid = comp.get("id")
        if not isinstance(cid, str) or not COMPONENT_ID_RE.fullmatch(cid):
            errors.append(f"components[{i}].id must be a UAX #31 identifier (e.g. root, chartView)")
        else:
            ids.append(cid)
        typ = comp.get("component")
        if typ not in known:
            errors.append(f"unknown component type {typ!r}")
            continue
        catalog_id = comp.get("@catalogId") or default_catalog
        if catalog_id not in SUPPORTED_CATALOG_IDS:
            errors.append(f"component {cid!r} has unsupported @catalogId {catalog_id!r}")
            continue
        if typ in kanban_types and typ not in types.get(catalog_id, set()):
            errors.append(f"custom widget {typ!r} must use @catalogId {KANBAN_VIZ_CATALOG_ID}")
        if typ in kanban_types and default_catalog != KANBAN_VIZ_CATALOG_ID and comp.get("@catalogId") != KANBAN_VIZ_CATALOG_ID:
            errors.append(f"custom widget {typ!r} must set @catalogId to the kanban-viz catalog")
        if typ in kanban_types:
            primary_found.append(typ)
        for path in _iter_bindings(comp):
            if path == "__function_call__":
                errors.append(f"component {cid!r} uses a function call; v1 snapshots do not allow catalog functions")
                continue
            ok, _ = resolve_pointer(model, path)
            if not ok:
                errors.append(f"binding @path {path!r} on {cid!r} does not resolve in the data model")

    if "root" not in ids:
        errors.append("the component list must include id 'root'")
    if component in PRIMARY_WIDGETS and component not in primary_found:
        errors.append(f"component argument {component!r} does not match a primary widget in the snapshot")
    if len(set(primary_found)) > 1:
        errors.append(f"snapshot has multiple primary widgets: {primary_found}")

    rows, cols = _table_shapes(model)
    if rows > MAX_ROWS:
        errors.append(f"data model has {rows} rows; limit is {MAX_ROWS}")
    if cols > MAX_COLUMNS:
        errors.append(f"data model has {cols} columns; limit is {MAX_COLUMNS}")

    model, red_model = _sanitize_tree(model, location="dataModel", errors=errors)
    red_msg = False
    for comp in components:
        if not isinstance(comp, dict):
            continue
        for key, val in list(comp.items()):
            if key in {"id", "component", "@catalogId", "@accessibility", "@metadata", "children", "child"}:
                continue
            if isinstance(val, dict) and "@path" in val:
                continue
            nv, r = _sanitize_tree(val, location=f"component.{comp.get('id')}.{key}", errors=errors)
            comp[key] = nv
            red_msg = red_msg or r
    for msg in stored:
        if "createSurface" in msg and isinstance(msg["createSurface"], dict) and "dataModel" in msg["createSurface"]:
            msg["createSurface"]["dataModel"] = deepcopy(model)

    if canonical_surface and ticket_id:
        wanted = surface_id_for(ticket_id, github_issue)
        if surface_id != wanted:
            stored = _rewrite_surface_id(stored, wanted)
            surface_id = wanted

    for msg in stored:
        msg["version"] = PROTOCOL_VERSION
        if "createSurface" in msg and isinstance(msg["createSurface"], dict):
            if msg["createSurface"].get("sendDataModel"):
                msg["createSurface"]["sendDataModel"] = False
            msg["createSurface"].setdefault("catalogId", BASIC_CATALOG_ID)

    ok = not errors
    return ValidationResult(
        ok=ok,
        errors=errors,
        messages=stored if ok else None,
        component=component if ok else None,
        surface_id=surface_id if ok else None,
        data_model=model if ok else None,
        redacted=red_model or red_msg,
    )


def visualization_api_payload(
    ticket_id: str,
    meta: dict[str, Any],
    messages: list[dict] | None = None,
    *,
    error: str | None = None,
) -> dict[str, Any]:
    status = meta.get("status") or "missing"
    out: dict[str, Any] = {
        "ticket_id": ticket_id,
        "status": status,
        "supportedCatalogIds": list(SUPPORTED_CATALOG_IDS),
    }
    for key in ("component", "reason", "skip_reason", "catalog_id", "protocol_version", "surface_id", "artifact"):
        if meta.get(key):
            out[key] = meta[key]
    if error:
        out["error"] = error
    elif meta.get("error"):
        out["error"] = meta["error"]
    if status == "published" or (status == "invalid" and messages):
        out["messages"] = messages or []
        out.setdefault("protocol_version", PROTOCOL_VERSION)
        out.setdefault("catalog_id", KANBAN_VIZ_CATALOG_ID)
    return out


def visualization_summary(meta: dict[str, Any]) -> dict[str, Any]:
    out = {"status": meta.get("status") or "missing"}
    for key in ("component", "reason", "skip_reason"):
        if meta.get(key):
            out[key] = meta[key]
    return out
