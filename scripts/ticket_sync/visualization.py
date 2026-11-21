"""A2UI v1.0 final-work visualization: catalog, section metadata, validation, storage."""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "1.0"
BASIC_CATALOG_ID = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
KANBAN_VIZ_CATALOG_ID_V1 = "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json"
KANBAN_VIZ_CATALOG_ID_V2 = "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v2/catalog.json"
# Backward-compatible alias: historical name refers to the v1 catalog URI.
KANBAN_VIZ_CATALOG_ID = KANBAN_VIZ_CATALOG_ID_V1
KANBAN_VIZ_CATALOG_IDS = (KANBAN_VIZ_CATALOG_ID_V1, KANBAN_VIZ_CATALOG_ID_V2)
SUPPORTED_CATALOG_IDS = (BASIC_CATALOG_ID, KANBAN_VIZ_CATALOG_ID_V1, KANBAN_VIZ_CATALOG_ID_V2)
ARTIFACT_NAME = "a2ui-v1.json"
MAX_ARTIFACT_BYTES = 2 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 50
MAX_CELL_CHARS = 4_096
MERMAID_MAX_SOURCE_CHARS = 64 * 1024
MERMAID_MAX_LINES = 400
MAX_GEO_REGIONS = 2_000
MAX_GEO_POINTS = 2_000
MAX_GANTT_TASKS = 500
PRIMARY_WIDGETS_V1 = ("AgGrid", "GraphicWalker", "GanttChart")
PRIMARY_WIDGETS_V2 = ("AgGrid", "GraphicWalker", "GanttChart", "GeoMap", "MermaidDiagram")
PRIMARY_WIDGETS = PRIMARY_WIDGETS_V2
SAVEABLE_WIDGETS = frozenset({"GanttChart", "MermaidDiagram"})
GEOMAP_MODES = ("choropleth", "markers", "both")
GEOMAP_ATLASES = ("countries-iso3166-1",)
GEOMAP_COLOR_SCHEMES = ("blues", "oranges", "purples", "greens", "reds", "viridis")
MERMAID_ALLOWED_TYPES = (
    "flowchart", "graph", "sequenceDiagram", "classDiagram",
    "stateDiagram", "stateDiagram-v2", "erDiagram", "architecture-beta",
)
MERMAID_REJECTED_TYPES = (
    "gantt", "pie", "xychart-beta", "gitGraph", "mindmap",
    "quadrantChart", "sankey", "packet", "radar",
)
ALLOWED_MESSAGE_TYPES = frozenset({"createSurface", "updateComponents", "updateDataModel"})
REJECTED_MESSAGE_TYPES = frozenset({"deleteSurface", "callRendererFunction", "agentFunctionResponse"})
VIZ_STATUSES = ("pending", "published", "skipped", "invalid", "missing")
PENDING_SECTION = (
    "- status: pending\n"
    "- (worker publishes a catalog snapshot, or skips with a reason)"
)
# Conventional path (relative to the bot workspace) where a worker writes its snapshot.
# Workers do not have ticket tools; BotManager auto-publishes this file after each turn
# (and Superagent can publish it with ticket_submit_visualization(messages_file=...)).
WORKER_SNAPSHOT_RELPATH = ".ticket/visualization.json"
MAX_SUBMIT_FILE_BYTES = 1024 * 1024  # snapshot files read from a workspace (keep them small)
VISUALIZATION_REQUIREMENT = (
    "As the last step, publish a valid A2UI v1.0 snapshot of the final work "
    "(AgGrid, GraphicWalker, GeoMap, GanttChart, or MermaidDiagram), or skip with a "
    "reason if there is no natural visual. Workers write it to "
    f"`{WORKER_SNAPSHOT_RELPATH}` as {{\"ticket_id\", \"component\", \"reason\", \"messages\"}} "
    "(or {\"ticket_id\", \"skipped\": true, \"skip_reason\"}); the control plane validates and "
    "publishes it after the turn. Writing any other file is not publishing."
)
_CLAIM_RE = re.compile(r"(visuali[sz]ation|chart|snapshot|graphicwalker|aggrid|geomap|ganttchart|mermaiddiagram)"
                       r"(?:[^.\n]|\.(?=\d)){0,80}\bpublished\b|\bpublished\b(?:[^.\n]|\.(?=\d)){0,80}"
                       r"(visuali[sz]ation|chart|snapshot|graphicwalker|aggrid|geomap|ganttchart|mermaiddiagram)", re.I)
_NEGATION_RE = re.compile(r"\b(not|never|no|missing|unpublished|failed|without|wrongly|isn't|wasn't|did not|"
                          r"didn't|instead of|until|unless|guard)\b", re.I)


def claims_published(text: str) -> bool:
    """True if some sentence of ``text`` asserts a visualization was published (no negation)."""
    for sentence in re.split(r"(?<=[!?])\s+|(?<=\.)\s+(?=[A-Z0-9*_(`-])|\n+", text or ""):
        if _CLAIM_RE.search(sentence) and not _NEGATION_RE.search(sentence):
            return True
    return False
TASK_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_\-]*$")
ISO_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)
MERMAID_INIT_RE = re.compile(r"%%\s*\{\s*init\b", re.I)
MERMAID_DIRECTIVE_RE = re.compile(r"%%\s*\{", re.I)
MERMAID_CLICK_RE = re.compile(r"(?im)^\s*click\b")
MERMAID_IMPORT_RE = re.compile(r"(?i)@import\b|!include\b")
MERMAID_FRONTMATTER_RE = re.compile(r"^\s*---\s*\n", re.M)
GEOJSON_HINT_KEYS = frozenset({
    "geometry", "geometries", "features", "coordinates", "crs", "geojson", "topojson",
    "kml", "shapefile", "tileUrl", "tileURL", "tiles", "atlasUrl", "styleUrl",
})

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


def kanban_catalog_path(root: Path, version: str = "v1") -> Path:
    return catalogs_dir(root) / "kanban-viz" / version / "catalog.json"


def country_atlas_index_path(root: Path) -> Path:
    return catalogs_dir(root) / "kanban-viz" / "v2" / "atlas" / "countries-iso3166-1.index.json"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_kanban_catalog(root: Path, version: str = "v1") -> dict:
    path = kanban_catalog_path(root, version)
    key = str(path.resolve())
    if key not in _catalog_cache:
        _catalog_cache[key] = load_json(path)
    return _catalog_cache[key]


def load_basic_catalog(root: Path) -> dict:
    path = official_schema_dir(root) / "basic_catalog.json"
    key = str(path.resolve())
    if key not in _catalog_cache:
        _catalog_cache[key] = load_json(path)
    return _catalog_cache[key]


def catalog_instructions(root: Path, version: str = "v2") -> str:
    """Worker-brief instructions. Defaults to v2 once the host can render v2."""
    try:
        return str(load_kanban_catalog(root, version).get("instructions") or "")
    except FileNotFoundError:
        return str(load_kanban_catalog(root, "v1").get("instructions") or "")


def catalog_types(root: Path) -> dict[str, set[str]]:
    basic = set((load_basic_catalog(root).get("components") or {}).keys())
    v1 = set((load_kanban_catalog(root, "v1").get("components") or {}).keys())
    types = {BASIC_CATALOG_ID: basic, KANBAN_VIZ_CATALOG_ID_V1: v1}
    v2_path = kanban_catalog_path(root, "v2")
    if v2_path.is_file():
        types[KANBAN_VIZ_CATALOG_ID_V2] = set((load_kanban_catalog(root, "v2").get("components") or {}).keys())
    return types


def all_kanban_types(types: dict[str, set[str]]) -> set[str]:
    out: set[str] = set()
    for cid in KANBAN_VIZ_CATALOG_IDS:
        out |= types.get(cid, set())
    return out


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
        "protocol_version", "surface_id", "artifact", "published_at", "updated_at", "error",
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


def _scan_text(
    s: str,
    *,
    location: str,
    errors: list[str],
    max_chars: int = MAX_CELL_CHARS,
    truncate: bool = True,
) -> tuple[str, bool]:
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
    if len(s) > max_chars:
        if not truncate:
            errors.append(f"{location} exceeds {max_chars} characters")
            return s, redacted
        s = s[:max_chars]
        redacted = True
    return s, redacted


def _sanitize_tree(
    obj: Any,
    *,
    location: str,
    errors: list[str],
    mermaid_locations: set[str] | None = None,
) -> tuple[Any, bool]:
    mermaid_locations = mermaid_locations or set()
    redacted = False
    if isinstance(obj, str):
        if location in mermaid_locations:
            return _scan_text(
                obj,
                location=location,
                errors=errors,
                max_chars=MERMAID_MAX_SOURCE_CHARS,
                truncate=False,
            )
        return _scan_text(obj, location=location, errors=errors)
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if isinstance(k, str):
                _, _ = _scan_text(k, location=f"{location} key", errors=errors)
            nv, r = _sanitize_tree(
                v,
                location=f"{location}.{k}",
                errors=errors,
                mermaid_locations=mermaid_locations,
            )
            out[k] = nv
            redacted = redacted or r
        return out, redacted
    if isinstance(obj, list):
        out = []
        for i, v in enumerate(obj):
            nv, r = _sanitize_tree(
                v,
                location=f"{location}[{i}]",
                errors=errors,
                mermaid_locations=mermaid_locations,
            )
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



def artifact_revision(data: bytes | str | Path) -> str:
    """SHA-256 hex digest of the artifact bytes (as stored on disk when given a Path)."""
    if isinstance(data, Path):
        payload = data.read_bytes()
    elif isinstance(data, str):
        payload = data.encode("utf-8")
    else:
        payload = data
    return hashlib.sha256(payload).hexdigest()


def drawer_host_action(
    current_revision: str | None,
    incoming_revision: str | None,
    dirty: bool,
) -> str:
    """How the open visualization host should react to a poll.

    Returns ``keep``, ``remount``, or ``conflict`` (§12.4).
    """
    if not incoming_revision:
        return "keep" if current_revision else "remount"
    if current_revision == incoming_revision:
        return "keep"
    if dirty:
        return "conflict"
    return "remount"


def declared_kanban_catalog_id(components: list[dict], default_catalog: str | None) -> str | None:
    """Return the kanban-viz catalog id actually used by a primary widget in the snapshot."""
    for comp in components:
        if not isinstance(comp, dict):
            continue
        typ = comp.get("component")
        if typ in PRIMARY_WIDGETS:
            cid = comp.get("@catalogId") or default_catalog
            if cid in KANBAN_VIZ_CATALOG_IDS:
                return cid
    if default_catalog in KANBAN_VIZ_CATALOG_IDS:
        return default_catalog
    return None


def _surface_default_catalog(messages: list[dict]) -> str:
    for msg in messages:
        if "createSurface" in msg and isinstance(msg["createSurface"], dict):
            return msg["createSurface"].get("catalogId") or BASIC_CATALOG_ID
    return BASIC_CATALOG_ID


_atlas_cache: dict[str, dict] = {}


def load_country_atlas_index(root: Path) -> dict:
    path = country_atlas_index_path(root)
    key = str(path.resolve())
    if key not in _atlas_cache:
        _atlas_cache[key] = load_json(path)
    return _atlas_cache[key]


def _atlas_lookups(root: Path) -> tuple[dict[str, dict], dict[str, dict], dict[str, list[dict]]]:
    data = load_country_atlas_index(root)
    by_a2: dict[str, dict] = {}
    by_a3: dict[str, dict] = {}
    by_name: dict[str, list[dict]] = {}
    for row in data.get("regions") or []:
        if not isinstance(row, dict):
            continue
        a2 = (row.get("isoA2") or "").upper()
        a3 = (row.get("isoA3") or "").upper()
        if len(a2) == 2 and a2.isalpha():
            by_a2[a2] = row
        if len(a3) == 3 and a3.isalpha():
            by_a3[a3] = row
        names = [row.get("name"), *(row.get("names") or [])]
        for n in names:
            if not isinstance(n, str) or not n.strip():
                continue
            key = n.strip().casefold()
            by_name.setdefault(key, [])
            if row not in by_name[key]:
                by_name[key].append(row)
    return by_a2, by_a3, by_name


def resolve_region(code_or_name: str, root: Path) -> dict | None:
    """Map a region code or English name to a vendored atlas row, or None if unmapped.

    Order: ISO 3166-1 alpha-2, alpha-3, then a unique case-insensitive English name match.
    Ambiguous or unknown values return None. Does not invent boundaries.
    """
    token = (code_or_name or "").strip()
    if not token:
        return None
    by_a2, by_a3, by_name = _atlas_lookups(root)
    upper = token.upper()
    if len(upper) == 2 and upper.isalpha() and upper in by_a2:
        return by_a2[upper]
    if len(upper) == 3 and upper.isalpha() and upper in by_a3:
        return by_a3[upper]
    matches = by_name.get(token.casefold()) or []
    if len(matches) == 1:
        return matches[0]
    return None


def parse_iso_datetime(value: str) -> tuple[bool, float | None]:
    s = (value or "").strip()
    if not ISO_DATETIME_RE.fullmatch(s):
        return False, None
    from datetime import datetime
    raw = s
    if len(s) == 10:
        raw = s + "T00:00:00"
    raw = raw.replace("Z", "+00:00").replace(" ", "T")
    # allow +HHMM
    if len(raw) >= 5 and (raw[-5] in "+-") and raw[-3] != ":":
        raw = raw[:-2] + ":" + raw[-2:]
    try:
        return True, datetime.fromisoformat(raw).timestamp()
    except ValueError:
        return False, None


def gantt_dependency_cycle(tasks: list[dict]) -> list[str]:
    """Return task ids that participate in a dependsOn cycle."""
    graph: dict[str, list[str]] = {}
    for t in tasks:
        tid = str(t.get("id") or "")
        deps = t.get("dependsOn") or []
        if not isinstance(deps, list):
            deps = []
        graph[tid] = [str(d) for d in deps]
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {k: WHITE for k in graph}
    cyclic: list[str] = []

    def dfs(node: str) -> bool:
        color[node] = GRAY
        for nxt in graph.get(node, []):
            if nxt not in color:
                continue
            if color[nxt] == GRAY:
                return True
            if color[nxt] == WHITE and dfs(nxt):
                return True
        color[node] = BLACK
        return False

    for node in graph:
        if color[node] == WHITE and dfs(node):
            cyclic.append(node)
    return cyclic


def validate_gantt_tasks(tasks: Any, *, location: str = "tasks") -> list[str]:
    errors: list[str] = []
    if not isinstance(tasks, list):
        return [f"{location} must be an array of task objects"]
    if len(tasks) > MAX_GANTT_TASKS:
        errors.append(f"{location} has {len(tasks)} tasks; limit is {MAX_GANTT_TASKS}")
    ids: list[str] = []
    seen: set[str] = set()
    for i, task in enumerate(tasks):
        loc = f"{location}[{i}]"
        if not isinstance(task, dict):
            errors.append(f"{loc} must be an object")
            continue
        tid = task.get("id")
        if not isinstance(tid, str) or not TASK_ID_RE.fullmatch(tid):
            errors.append(f"{loc}.id must be a UAX #31 identifier or slug")
        else:
            if tid in seen:
                errors.append(f"{loc}.id {tid!r} is duplicated")
            seen.add(tid)
            ids.append(tid)
        name = task.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{loc}.name is required")
        start = task.get("start")
        ok_s, ts_s = parse_iso_datetime(str(start)) if start is not None else (False, None)
        if not ok_s:
            errors.append(f"{loc}.start must be an ISO-8601 date")
        end = task.get("end")
        milestone = bool(task.get("milestone"))
        if milestone:
            if end is None or end == start:
                ts_e = ts_s
                ok_e = ok_s
            else:
                ok_e, ts_e = parse_iso_datetime(str(end))
                if not ok_e:
                    errors.append(f"{loc}.end must be an ISO-8601 date")
                elif ts_s is not None and ts_e is not None and ts_e != ts_s:
                    errors.append(f"{loc}: milestone end must equal start")
        else:
            if end is None:
                errors.append(f"{loc}.end is required")
                ok_e, ts_e = False, None
            else:
                ok_e, ts_e = parse_iso_datetime(str(end))
                if not ok_e:
                    errors.append(f"{loc}.end must be an ISO-8601 date")
                elif ts_s is not None and ts_e is not None and ts_e < ts_s:
                    errors.append(f"{loc}: end must be on or after start")
        if "progress" in task and task["progress"] is not None:
            prog = task["progress"]
            if not isinstance(prog, (int, float)) or isinstance(prog, bool) or prog < 0 or prog > 100:
                errors.append(f"{loc}.progress must be a number between 0 and 100")
        deps = task.get("dependsOn")
        if deps is not None:
            if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
                errors.append(f"{loc}.dependsOn must be an array of task ids")
    # existence of deps (after collecting ids from well-formed rows)
    all_ids = {str(t.get("id")) for t in tasks if isinstance(t, dict) and t.get("id")}
    for i, task in enumerate(tasks):
        if not isinstance(task, dict):
            continue
        for dep in task.get("dependsOn") or []:
            if isinstance(dep, str) and dep not in all_ids:
                errors.append(f"{location}[{i}].dependsOn id {dep!r} does not exist")
    if not errors:
        cyclic = gantt_dependency_cycle([t for t in tasks if isinstance(t, dict)])
        if cyclic:
            errors.append(f"{location} has a dependency cycle involving: {', '.join(cyclic)}")
    return errors


def mermaid_leading_type(source: str) -> str | None:
    text = source or ""
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("%%"):
            continue
        if s.startswith("---"):
            return "---"
        for kw in sorted(MERMAID_ALLOWED_TYPES, key=len, reverse=True):
            if s == kw or s.startswith(kw + " ") or s.startswith(kw + "\t"):
                return kw
        return s.split()[0] if s.split() else None
    return None


def validate_mermaid_source(source: Any, *, location: str = "source") -> list[str]:
    errors: list[str] = []
    if not isinstance(source, str) or not source.strip():
        return [f"{location} must be non-empty Mermaid source text"]
    if len(source) > MERMAID_MAX_SOURCE_CHARS:
        errors.append(f"{location} exceeds {MERMAID_MAX_SOURCE_CHARS} characters (64 KiB cap)")
    if source.count("\n") + 1 > MERMAID_MAX_LINES:
        errors.append(f"{location} has more than {MERMAID_MAX_LINES} lines")
    if MERMAID_FRONTMATTER_RE.search(source) or source.lstrip().startswith("---"):
        errors.append(f"{location} must not include YAML frontmatter configuration")
    if MERMAID_INIT_RE.search(source) or MERMAID_DIRECTIVE_RE.search(source):
        errors.append(f"{location} must not include %%{{init}} or other mermaid directives")
    if MERMAID_CLICK_RE.search(source):
        errors.append(f"{location} must not include click statements")
    if MERMAID_IMPORT_RE.search(source):
        errors.append(f"{location} must not include remote imports")
    leading = mermaid_leading_type(source)
    if leading is None:
        errors.append(f"{location} does not start with an allowlisted diagram type")
    elif leading not in MERMAID_ALLOWED_TYPES:
        kind = "rejected" if leading in MERMAID_REJECTED_TYPES or leading == "gantt" else "unknown"
        errors.append(f"{location} diagram type {leading!r} is {kind}; allowed: {', '.join(MERMAID_ALLOWED_TYPES)}")
    return errors


def _looks_like_geojson(obj: Any) -> bool:
    if not isinstance(obj, dict):
        return False
    typ = obj.get("type")
    if typ in {"Feature", "FeatureCollection", "GeometryCollection", "Point", "MultiPoint",
               "LineString", "MultiLineString", "Polygon", "MultiPolygon"}:
        return True
    keys = set(obj.keys())
    if keys & GEOJSON_HINT_KEYS and typ:
        return True
    if "features" in obj or "geometry" in obj or "geometries" in obj:
        return True
    return False


def validate_geomap(
    comp: dict,
    model: dict,
    *,
    root: Path,
    location: str,
) -> list[str]:
    errors: list[str] = []
    mode = comp.get("mode")
    if mode not in GEOMAP_MODES:
        errors.append(f"{location}.mode must be one of {GEOMAP_MODES}")
        return errors
    atlas = comp.get("atlas")
    if mode in {"choropleth", "both"}:
        if atlas not in GEOMAP_ATLASES:
            errors.append(
                f"{location}.atlas must be one of {GEOMAP_ATLASES} when mode is {mode}"
            )
        if "regions" not in comp:
            errors.append(f"{location}.regions is required when mode is {mode}")
    elif atlas is not None and atlas not in GEOMAP_ATLASES:
        errors.append(f"{location}.atlas must be one of {GEOMAP_ATLASES}")
    scheme = comp.get("colorScheme")
    if scheme is not None and scheme not in GEOMAP_COLOR_SCHEMES:
        errors.append(f"{location}.colorScheme must be one of {GEOMAP_COLOR_SCHEMES}")
    # reject payload URLs / custom geography on the component itself
    for key, val in comp.items():
        if key in GEOJSON_HINT_KEYS or key.lower().endswith("url") or key.lower() in {"geojson", "topojson", "kml"}:
            errors.append(f"{location} must not include worker-supplied geography or resource URL ({key})")
        if _looks_like_geojson(val):
            errors.append(f"{location}.{key} looks like custom GeoJSON, which is not allowed")

    def bound(name: str) -> Any:
        raw = comp.get(name)
        if raw is None:
            return None
        from_model = False
        if isinstance(raw, dict) and "@path" in raw:
            ok, val = resolve_pointer(model, raw["@path"])
            return val if ok else None
        return raw

    regions = bound("regions") if mode in {"choropleth", "both"} else None
    points = bound("points") if mode in {"markers", "both"} else None
    if mode in {"markers", "both"} and "points" not in comp:
        errors.append(f"{location}.points is required when mode is {mode}")

    if regions is not None:
        if not isinstance(regions, list):
            errors.append(f"{location} regions must be an array")
        else:
            if len(regions) > MAX_GEO_REGIONS:
                errors.append(f"{location} has {len(regions)} region rows; limit is {MAX_GEO_REGIONS}")
            for i, row in enumerate(regions):
                rloc = f"{location}.regions[{i}]"
                if not isinstance(row, dict):
                    errors.append(f"{rloc} must be an object")
                    continue
                if _looks_like_geojson(row) or (set(row.keys()) & GEOJSON_HINT_KEYS):
                    errors.append(f"{rloc} must not include custom GeoJSON or geography files")
                    continue
                code = row.get("regionCode")
                if not isinstance(code, str) or not code.strip():
                    errors.append(f"{rloc}.regionCode is required")
                if "value" not in row or not isinstance(row.get("value"), (int, float)) or isinstance(row.get("value"), bool):
                    errors.append(f"{rloc}.value must be a number")
    if points is not None:
        if not isinstance(points, list):
            errors.append(f"{location} points must be an array")
        else:
            if len(points) > MAX_GEO_POINTS:
                errors.append(f"{location} has {len(points)} markers; limit is {MAX_GEO_POINTS}")
            for i, row in enumerate(points):
                rloc = f"{location}.points[{i}]"
                if not isinstance(row, dict):
                    errors.append(f"{rloc} must be an object")
                    continue
                if _looks_like_geojson(row) or (set(row.keys()) & GEOJSON_HINT_KEYS):
                    errors.append(f"{rloc} must not include custom GeoJSON or geography files")
                    continue
                lat, lon = row.get("lat"), row.get("lon")
                if not isinstance(lat, (int, float)) or isinstance(lat, bool) or not (-90 <= float(lat) <= 90):
                    errors.append(f"{rloc}.lat must be a number in [-90, 90]")
                if not isinstance(lon, (int, float)) or isinstance(lon, bool) or not (-180 <= float(lon) <= 180):
                    errors.append(f"{rloc}.lon must be a number in [-180, 180]")
    return errors


def mermaid_locations_for(components: list[dict], model: dict) -> set[str]:
    """Locations in the sanitize-tree path syntax that hold Mermaid source."""
    locs: set[str] = set()
    for comp in components:
        if not isinstance(comp, dict) or comp.get("component") != "MermaidDiagram":
            continue
        cid = comp.get("id") or "diagram"
        raw = comp.get("source")
        if isinstance(raw, dict) and isinstance(raw.get("@path"), str):
            path = raw["@path"]
            if path.startswith("/"):
                locs.add("dataModel" + path.replace("/", "."))
                # also dotted form already
            else:
                locs.add(f"dataModel.{path}")
        else:
            locs.add(f"component.{cid}.source")
    return locs


def binding_path(value: Any) -> str | None:
    if isinstance(value, dict) and isinstance(value.get("@path"), str):
        return value["@path"]
    return None


def substitute_bound_data(
    messages: list[dict],
    *,
    component: str,
    tasks: list | None = None,
    source: str | None = None,
) -> tuple[list[dict] | None, str | None]:
    """Copy a snapshot and replace only the editable bound data for Save."""
    stored = deepcopy(messages)
    surface_id, components, model, errors = _collect_components_and_model(stored)
    if errors:
        return None, "; ".join(errors)
    primary = next((c for c in components if isinstance(c, dict) and c.get("component") == component), None)
    if primary is None:
        return None, f"snapshot does not contain a {component} widget"
    if component == "GanttChart":
        if tasks is None:
            return None, "tasks is required"
        path = binding_path(primary.get("tasks")) or "/tasks"
        _apply_data_patch(model, path, tasks)
    elif component == "MermaidDiagram":
        if source is None:
            return None, "source is required"
        path = binding_path(primary.get("source"))
        if path:
            _apply_data_patch(model, path, source)
        else:
            # Inline DynamicString on the component: update every message copy of it.
            for comp in components:
                if isinstance(comp, dict) and comp.get("component") == "MermaidDiagram" and comp.get("id") == primary.get("id"):
                    comp["source"] = source
            for msg in stored:
                typ = _message_type(msg)
                if typ in {"createSurface", "updateComponents"} and isinstance(msg.get(typ), dict):
                    for comp in msg[typ].get("components") or []:
                        if isinstance(comp, dict) and comp.get("component") == "MermaidDiagram" and comp.get("id") == primary.get("id"):
                            comp["source"] = source
    else:
        return None, f"{component} does not support Save"
    for msg in stored:
        if "createSurface" in msg and isinstance(msg["createSurface"], dict) and "dataModel" in msg["createSurface"]:
            msg["createSurface"]["dataModel"] = deepcopy(model)
        if "updateDataModel" in msg and isinstance(msg["updateDataModel"], dict):
            # Preferred form is a single createSurface; drop stale patches so the
            # substituted model in createSurface is the source of truth.
            pass
    # If the snapshot used follow-up updateDataModel messages, collapse them by
    # keeping the updated createSurface dataModel and removing updateDataModel
    # so validation sees a consistent final model.
    if any("updateDataModel" in m for m in stored):
        stored = [m for m in stored if "updateDataModel" not in m]
        for msg in stored:
            if "createSurface" in msg and isinstance(msg["createSurface"], dict):
                msg["createSurface"]["dataModel"] = deepcopy(model)
    return stored, None


def validate_snapshot(
    messages: list[dict],
    *,
    component: str | None,
    reason: str | None,
    root: Path,
    ticket_id: str,
    github_issue: Any = None,
    canonical_surface: bool = True,
    require_reason: bool = True,
) -> ValidationResult:
    errors: list[str] = []
    if not component or component not in PRIMARY_WIDGETS:
        errors.append(f"component must be one of {PRIMARY_WIDGETS}")
    if require_reason and not (reason or "").strip():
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
    kanban = all_kanban_types(types)
    known = basic_types | kanban
    default_catalog = _surface_default_catalog(stored)
    if default_catalog and default_catalog not in SUPPORTED_CATALOG_IDS:
        errors.append(f"unsupported catalogId {default_catalog!r}")
        default_catalog = BASIC_CATALOG_ID
    default_catalog = default_catalog or BASIC_CATALOG_ID

    ids = []
    primary_found: list[str] = []
    mermaid_locs: set[str] = mermaid_locations_for(components, model)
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
        if typ in kanban:
            allowed_here = types.get(catalog_id, set())
            if typ not in allowed_here:
                errors.append(
                    f"custom widget {typ!r} is not in catalog {catalog_id}; "
                    f"use a kanban-viz catalog that includes it"
                )
            if catalog_id not in KANBAN_VIZ_CATALOG_IDS:
                errors.append(f"custom widget {typ!r} must set @catalogId to a kanban-viz catalog")
            primary_found.append(typ)
        for path in _iter_bindings(comp):
            if path == "__function_call__":
                errors.append(f"component {cid!r} uses a function call; v1 snapshots do not allow catalog functions")
                continue
            ok, _ = resolve_pointer(model, path)
            if not ok:
                errors.append(f"binding @path {path!r} on {cid!r} does not resolve in the data model")

        if typ == "GanttChart":
            tasks = comp.get("tasks")
            if isinstance(tasks, dict) and "@path" in tasks:
                ok, val = resolve_pointer(model, tasks["@path"])
                tasks_val = val if ok else None
            else:
                tasks_val = tasks
            errors.extend(validate_gantt_tasks(tasks_val, location=f"component.{cid}.tasks"))
        elif typ == "GeoMap":
            errors.extend(validate_geomap(comp, model, root=root, location=f"component.{cid}"))
        elif typ == "MermaidDiagram":
            src_raw = comp.get("source")
            if isinstance(src_raw, dict) and "@path" in src_raw:
                ok, val = resolve_pointer(model, src_raw["@path"])
                source_val = val if ok else None
            else:
                source_val = src_raw
            errors.extend(validate_mermaid_source(source_val, location=f"component.{cid}.source"))
            hint = comp.get("diagramType")
            if hint is not None and hint not in MERMAID_ALLOWED_TYPES:
                errors.append(f"component.{cid}.diagramType {hint!r} is not allowlisted")

    if "root" not in ids:
        errors.append("the component list must include id 'root'")
    if component in PRIMARY_WIDGETS and component not in primary_found:
        errors.append(f"component argument {component!r} does not match a primary widget in the snapshot")
    if len(set(primary_found)) > 1:
        errors.append(f"snapshot has multiple primary widgets: {primary_found}")

    # v2-only types must not be published against the v1 catalog.
    used_catalog = declared_kanban_catalog_id(components, default_catalog)
    if component in {"GeoMap", "MermaidDiagram"} and used_catalog != KANBAN_VIZ_CATALOG_ID_V2:
        errors.append(f"{component} requires the kanban-viz v2 catalog")

    rows, cols = _table_shapes(model)
    if rows > MAX_ROWS:
        errors.append(f"data model has {rows} rows; limit is {MAX_ROWS}")
    if cols > MAX_COLUMNS:
        errors.append(f"data model has {cols} columns; limit is {MAX_COLUMNS}")

    model, red_model = _sanitize_tree(
        model, location="dataModel", errors=errors, mermaid_locations=mermaid_locs,
    )
    red_msg = False
    for comp in components:
        if not isinstance(comp, dict):
            continue
        cid = comp.get("id")
        for key, val in list(comp.items()):
            if key in {"id", "component", "@catalogId", "@accessibility", "@metadata", "children", "child"}:
                continue
            if isinstance(val, dict) and "@path" in val:
                continue
            loc = f"component.{cid}.{key}"
            nv, r = _sanitize_tree(
                val,
                location=loc,
                errors=errors,
                mermaid_locations=mermaid_locs,
            )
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
    revision: str | None = None,
) -> dict[str, Any]:
    status = meta.get("status") or "missing"
    out: dict[str, Any] = {
        "ticket_id": ticket_id,
        "status": status,
        "supportedCatalogIds": list(SUPPORTED_CATALOG_IDS),
    }
    for key in ("component", "reason", "skip_reason", "catalog_id", "protocol_version", "surface_id", "artifact", "updated_at"):
        if meta.get(key):
            out[key] = meta[key]
    if error:
        out["error"] = error
    elif meta.get("error"):
        out["error"] = meta["error"]
    if revision:
        out["revision"] = revision
    if status == "published" or (status == "invalid" and messages):
        out["messages"] = messages or []
        out.setdefault("protocol_version", PROTOCOL_VERSION)
        if "catalog_id" not in out:
            # Prefer the catalog actually declared on the primary widget.
            default_catalog = _surface_default_catalog(messages or [])
            comps: list[dict] = []
            for msg in messages or []:
                typ = _message_type(msg) if isinstance(msg, dict) else None
                if typ in {"createSurface", "updateComponents"} and isinstance(msg.get(typ), dict):
                    comps.extend(c for c in (msg[typ].get("components") or []) if isinstance(c, dict))
            declared = declared_kanban_catalog_id(comps, default_catalog)
            out["catalog_id"] = declared or KANBAN_VIZ_CATALOG_ID_V1
    return out


def visualization_summary(meta: dict[str, Any]) -> dict[str, Any]:
    out = {"status": meta.get("status") or "missing"}
    for key in ("component", "reason", "skip_reason"):
        if meta.get(key):
            out[key] = meta[key]
    return out
