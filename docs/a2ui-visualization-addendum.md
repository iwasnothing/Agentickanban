# Agentic Kanban A2UI Visualization Addendum

**Status:** v1 and kanban-viz/v2 implemented on the local board (not pushed to the public repo)  
**Date:** 21 November 2026 (Hong Kong time)  
**Protocol:** [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) (current; last updated 8 June 2026)  
**Applies to:** the as-built control plane in this repo (local FastAPI board, Markdown tickets, Superagent, OpenMausBot). This addendum does not replace the system blueprint or the implementation spec.

Superagent requires a final-work visualization as the last worker step. The worker chooses the best catalog component and submits a validated A2UI snapshot. The local board renders it on the ticket. Official acceptance criteria stay unchecked until a human reviews them. A missing or invalid visualization must not, by itself, mark the ticket done.

**v1 (shipped locally).** The catalog at `catalogs/kanban-viz/v1/catalog.json`, the `ticket_submit_visualization` MCP tool, Superagent triage/review wiring, and the board Result visualization pane are implemented on the local FastAPI board. The host is the first-party `webui/static/viz/kanban-viz-host.js` (not `@a2ui/web_core`). Widgets are AgGrid (Community), GraphicWalker, and a first-party GanttChart. v1 snapshots are frozen; `sendDataModel` is false; there is no write-back API for v1 snapshots. Interactive exploration stays on an in-memory copy and does not write back. Official acceptance criteria stay unchecked pending human review. A later local host fix registers AG Grid Community modules so column filters render (commit `c7cf909`, not pushed). The 10-second board poll no longer remounts `#viz-root` when the open ticket’s visualization `revision` is unchanged; that remount fix shipped with v2 (see §12.4, commit `40a9b6c`).

**v2 (shipped locally).** The catalog at `catalogs/kanban-viz/v2/catalog.json` (`catalogId` `https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v2/catalog.json`), a first-class `GeoMap`, an interactive `GanttChart` with an explicit Save path, an editable `MermaidDiagram`, a `PUT` visualization Save API, and the drawer remount / conflict behavior in §12.4 are implemented on the local FastAPI board. AgGrid and GraphicWalker keep their v1 contracts (in-memory only, no Save). The artifact path stays `attachments/<ticket-id>/a2ui-v1.json`. A2UI protocol remains 1.0. `sendDataModel` is false. Implementation commit `40a9b6c` (local only, not pushed). Tests: 95 passed (`pytest -q`). Example fictional tickets for GeoMap, interactive Gantt, and Mermaid exist on the local board (GitHub sync disabled); their figures are illustrative only, not official statistics. Sections 1–11 remain the v1 contract for v1 snapshots. Details are in §12.

## 1. Goals and non-goals

**Goals**

- Let a reviewer see the worker’s final result as a table, chart, or timeline instead of only markdown, CSVs, or static PNGs.
- Constrain the worker to a trusted component catalog (no raw HTML, CSS, or scripts).
- Keep Markdown tickets as the source of truth, with the A2UI payload stored as a committed attachment.
- Leave the catalog easy to extend later under a versioned `catalogId`.

**Non-goals (v1)**

- Rendering A2UI on GitHub Issues or Projects (the local board is the primary UI).
- Writing interactive edits back into the ticket, acceptance criteria, or data files.
- Live / streaming UI during the worker turn (the ticket stores a frozen snapshot).
- Forcing a chart or grid when the work has no natural visual (skip is allowed).
- Changing watchdog risk policy, official AC rules, or the simplified `+` intake.

## 2. End-to-end flow

1. During triage, Superagent adds a `# Visualization` section (status `pending`) and a requirement to publish or skip a visualization. It does **not** pick the component, and it does **not** add this as an official acceptance-criteria checkbox.
2. The worker brief includes the catalog id, the catalog `instructions`, and the `ticket_submit_visualization` tool contract.
3. After the substantive work, the worker chooses a component (or skips) and writes `.ticket/visualization.json` (`{ticket_id, component, reason, messages}` or `{ticket_id, skipped, skip_reason}`). Workers have no ticket tools.
   After every turn, `BotManager` validates and publishes that file through `TicketStore.submit_visualization_file`. The file must be inside the assignee workspace, `.json`, at most 1 MiB, and its `ticket_id` must match. The file is de-duplicated by sha256 per session, and the result is logged in the Execution Log.
   Superagent may call `ticket_submit_visualization(messages_file=...)` instead of pasting large JSON. A review note or Final Review that claims a chart is published while the status is not `published` gets a control-plane guard line. (Added 2026-11-21 after AK-12.)
4. The tool validates the message list against A2UI v1.0 plus this catalog, redacts secrets, writes `attachments/<ticket-id>/a2ui-v1.json`, and updates the `# Visualization` section.
5. The local board loads that snapshot into a render area in the ticket drawer. GitHub syncs only the short markdown section and the attachment file, not a live renderer.
6. If the worker finishes without a submit, Superagent reminds once. If it is still missing, the ticket can move to In Review with status `missing`. Official AC stay unchecked.

```text
Superagent (triage)          Worker bot                   Ticket store              Local board
  add Visualization     -->  choose component
  pending + requirement      ticket_submit_visualization --> validate, redact
                                                         --> a2ui-v1.json
                                                         --> update section     --> GET /api/tickets/{id}/visualization
                                                                                --> A2UI renderer in drawer
```

## 3. Catalog

### 3.1 Identity

| Field | Value |
| --- | --- |
| File | `catalogs/kanban-viz/v1/catalog.json` |
| `catalogId` | `https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json` |
| `protocolVersion` | `1.0` |
| Also supported | A2UI basic catalog `https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json` (`Column`, `Row`, `Text`, `Button`) |

The board renderer advertises both ids in `supportedCatalogIds`. A surface should set `createSurface.catalogId` to the **basic** catalog and set `@catalogId` on `AgGrid`, `GraphicWalker`, and `GanttChart` to the kanban-viz catalog. Breaking catalog changes get a new path (`v2/`) and a new `catalogId`; v1 renderers reject unknown types.

The `catalogId` is a stable identifier. The file in this repo is authoritative; the URI does not have to be separately hosted for v1.

### 3.2 Component choice

| Component | Use when the final work is… | Do not use when… |
| --- | --- | --- |
| `AgGrid` | Structured rows: statuses, schedules, file or test lists, tabular results | The point of the work is a chart, map, or timeline |
| `GraphicWalker` | Exploratory analysis: aggregations, charts, and maps (the case that today leaves static PNGs) | There is no dataset, or a simple table is enough |
| `GanttChart` | Timelines, start/end bars, milestones, and dependencies | The work is not a schedule or sequenced plan |
| Basic `Text` (skip or summary) | A small code change or investigation with no natural visual | A dataset or timeline *is* the deliverable |

The worker chooses. Superagent may later criticize a clearly wrong choice in Final Review; it must not override the choice in the submit tool.

v2 adds `GeoMap` and `MermaidDiagram`, and turns `GanttChart` into an editable planning tool, under a new catalog id. The table above remains the contract for existing v1 snapshots. See §12.

### 3.3 Draft `catalog.json`

Custom widgets only. Layout and copy stay in the basic catalog. Property values that point at data use A2UI `DynamicString` / bindings (`{"@path": "/rows"}` in v1.0). Component ids must follow A2UI Catalog Entity Naming Rules (UAX #31): `root` and `chartView` are valid; `user-card` is not.

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json",
  "catalogId": "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json",
  "protocolVersion": "1.0",
  "title": "Agentic Kanban final-work visualization catalog",
  "instructions": "Use this catalog only for the ticket's final-work snapshot. Pick exactly one primary widget: AgGrid for structured tables and statuses, GraphicWalker for exploratory charts/aggregations/maps, GanttChart for timelines and dependencies. Bind data with @path into the surface data model; do not embed raw HTML, CSS, or scripts. If the work has no natural visual, skip the visualization and give a reason instead of forcing a chart. Interactive exploration is allowed on a copy of the snapshot; it must not change the ticket.",
  "components": {
    "AgGrid": {
      "type": "object",
      "description": "Structured task tables, schedules, statuses, and row-oriented results.",
      "properties": {
        "component": { "const": "AgGrid" },
        "columnDefs": {
          "description": "Column definitions, or a binding to /columnDefs.",
          "oneOf": [
            { "$ref": "common_types.json#/$defs/DynamicValue" },
            {
              "type": "array",
              "items": {
                "type": "object",
                "properties": {
                  "field": { "type": "string" },
                  "headerName": { "type": "string" },
                  "type": { "type": "string", "enum": ["text", "number", "date", "boolean"] }
                },
                "required": ["field"]
              }
            }
          ]
        },
        "rowData": {
          "description": "Binding to an array of row objects, typically {\"@path\": \"/rows\"}.",
          "$ref": "common_types.json#/$defs/DynamicValue"
        },
        "editable": {
          "type": "boolean",
          "description": "If true, the reviewer may edit a local copy only. Edits never write back to the ticket or files. Default false."
        },
        "pageSize": { "type": "integer", "minimum": 5, "maximum": 100 }
      },
      "required": ["component", "rowData"]
    },
    "GraphicWalker": {
      "type": "object",
      "description": "Exploratory data analysis, aggregations, charts, and maps.",
      "properties": {
        "component": { "const": "GraphicWalker" },
        "data": {
          "description": "Binding to an array of row objects, typically {\"@path\": \"/rows\"}.",
          "$ref": "common_types.json#/$defs/DynamicValue"
        },
        "fields": {
          "description": "Optional field metadata, or a binding to /fields.",
          "oneOf": [
            { "$ref": "common_types.json#/$defs/DynamicValue" },
            {
              "type": "array",
              "items": {
                "type": "object",
                "properties": {
                  "name": { "type": "string" },
                  "type": { "type": "string", "enum": ["nominal", "ordinal", "quantitative", "temporal"] }
                },
                "required": ["name", "type"]
              }
            }
          ]
        },
        "chart": {
          "description": "Optional starting view so the reviewer does not land on a blank explorer.",
          "type": "object",
          "properties": {
            "mark": { "type": "string", "enum": ["bar", "line", "area", "point", "arc", "rect", "map"] },
            "x": { "type": "string" },
            "y": { "type": "string" },
            "color": { "type": "string" },
            "size": { "type": "string" },
            "aggregation": { "type": "string", "enum": ["sum", "mean", "median", "count", "min", "max", "none"] }
          }
        }
      },
      "required": ["component", "data"]
    },
    "GanttChart": {
      "type": "object",
      "description": "Timelines, start/end bars, milestones, and dependencies.",
      "properties": {
        "component": { "const": "GanttChart" },
        "title": { "$ref": "common_types.json#/$defs/DynamicString" },
        "tasks": {
          "description": "Binding to /tasks. Each task: id, name, start, end (ISO-8601 dates), optional milestone (boolean), dependsOn (array of ids), progress (0-100).",
          "$ref": "common_types.json#/$defs/DynamicValue"
        }
      },
      "required": ["component", "tasks"]
    }
  },
  "$defs": {
    "anyComponent": {
      "oneOf": [
        { "$ref": "#/components/AgGrid" },
        { "$ref": "#/components/GraphicWalker" },
        { "$ref": "#/components/GanttChart" }
      ],
      "discriminator": { "propertyName": "component" }
    },
    "anyFunction": { "not": {} }
  }
}
```

Implementation should copy this file into `catalogs/kanban-viz/v1/catalog.json` and, where `DynamicValue` is not a published A2UI alias, replace it with the official v1.0 binding union from `common_types.json`. Validate against the official [v1.0 catalog definition](https://a2ui.org/specification/v1.0/schemas/) at implementation time. v1 defines **no custom renderer functions** (`anyFunction` is empty). `sendDataModel` must be false.

Use OSS/community builds only (AG Grid Community, GraphicWalker). Confirm licenses when adding the client widgets. Do not take a dependency on AG Grid Enterprise.

## 4. Ticket section and storage

### 4.1 `# Visualization`

Add `Visualization` to `SECTION_ORDER` in `scripts/ticket_sync/md_utils.py` and to `tickets/TEMPLATE.md`, after `Attachments` and before `Execution Log`:

`Objective`, `Requirements`, `Context`, `Acceptance Criteria`, `Attachments`, **`Visualization`**, `Execution Log`, `Final Review`.

Template placeholder:

```markdown
# Visualization
- status: pending
- (worker publishes a catalog snapshot, or skips with a reason)
```

Published example (short metadata only — never the full JSON message list):

```markdown
# Visualization
- status: published
- component: GraphicWalker
- reason: District PSF change is a time-series dataset, best shown as an exploratory chart with a starting bar view.
- catalog_id: https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json
- protocol_version: 1.0
- surface_id: viz_ak_11_final
- artifact: attachments/2026-11-19_hk-residential-price-per-sqft-change-by-district/a2ui-v1.json
- published_at: 2026-11-21
```

Skipped example:

```markdown
# Visualization
- status: skipped
- skip_reason: The deliverable is a small CLI flag with no tabular or time-series result.
- published_at: 2026-11-21
```

Allowed `status` values: `pending`, `published`, `skipped`, `invalid`, `missing`.

Only `ticket_submit_visualization` may write this section and the artifact. Do not use `ticket_update` to dump raw A2UI JSON into the ticket body.

### 4.2 Artifact

Path: `attachments/<ticket-id>/a2ui-v1.json` (a file directly under the ticket attachment folder, so the existing `attachment_paths()` file listing still sees it).

The file is a JSON **array** of A2UI v1.0 `agent_to_renderer` messages that can recreate the surface from a cold start. Preferred form is a single `createSurface` with inline `components` and `dataModel` (supported in v1.0). A list of `createSurface` + `updateComponents` + `updateDataModel` is also accepted.

Resubmit overwrites `a2ui-v1.json` and updates the section; the Execution Log records the turn. There is one current visualization per ticket in v1.

`surfaceId` must be unique for the lifetime of the board renderer. Use `viz_ak_<issue>_final` when a GitHub issue number exists, otherwise `viz_<sanitized_ticket_id>_final` (non-identifier characters replaced with `_`).

Also append the artifact path to the `# Attachments` list.

### 4.3 Preferred snapshot example

```json
[
  {
    "version": "1.0",
    "createSurface": {
      "surfaceId": "viz_ak_11_final",
      "catalogId": "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json",
      "sendDataModel": false,
      "components": [
        {
          "id": "root",
          "component": "Column",
          "children": ["title", "chart"]
        },
        {
          "id": "title",
          "component": "Text",
          "text": "HK residential PSF change by district"
        },
        {
          "id": "chart",
          "component": "GraphicWalker",
          "@catalogId": "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json",
          "data": { "@path": "/rows" },
          "fields": { "@path": "/fields" },
          "chart": { "mark": "bar", "x": "district", "y": "pct_change", "aggregation": "none" }
        }
      ],
      "dataModel": {
        "fields": [
          { "name": "district", "type": "nominal" },
          { "name": "pct_change", "type": "quantitative" }
        ],
        "rows": [
          { "district": "Central and Western", "pct_change": 1.2 }
        ]
      }
    }
  }
]
```

The numbers above are illustrative, not live results. Payload data must come from the worker’s own artifacts for that ticket.

## 5. Submit tool

New MCP tool on the ticket server, underscore name in the same style as the existing tools.

### `ticket_submit_visualization`

| Argument | Type | Required | Meaning |
| --- | --- | --- | --- |
| `ticket_id` | string | yes | Existing ticket id |
| `skipped` | boolean | no, default false | Worker claims no natural visual |
| `skip_reason` | string | if skipped | Why visualization was skipped |
| `messages` | array of objects, or a JSON string of that array | if not skipped | A2UI v1.0 `agent_to_renderer` messages |
| `component` | string | if not skipped | Primary widget: `AgGrid`, `GraphicWalker`, or `GanttChart` |
| `reason` | string | if not skipped | Why that widget fits the final work |

Returns: `{ticket_id, status, component?, artifact?, surface_id?, errors?}` and then runs the usual GitHub sync (dry-run if no token).

**Validation (reject the call, leave previous published snapshot in place, set status `invalid` only when Superagent explicitly records a failed attempt — prefer returning errors without clobbering a good earlier snapshot):**

1. Ticket must exist.
2. If `skipped`: `skip_reason` required, no `messages` required, write the section, return `status: skipped`.
3. `messages` must be a non-empty array. Every element must validate against official `agent_to_renderer.json` with `version` `"1.0"`.
4. The list must create exactly one surface (one `createSurface`, no `deleteSurface` in the stored snapshot). Inline `components` / `dataModel` or follow-up `updateComponents` / `updateDataModel` for that `surfaceId` are fine. Other v1.0 message types (`callRendererFunction`, `agentFunctionResponse`) are rejected in v1 snapshots.
5. Every component `component` type must be in the basic catalog or this kanban-viz catalog. Unknown types are rejected. Custom widgets must carry `@catalogId` for kanban-viz when the surface default is the basic catalog.
6. `component` argument must match the primary custom widget actually present (or `Text` is not accepted as a published primary — use `skipped` instead).
7. Bindings must resolve inside the submitted data model (`@path` targets exist).
8. Size limits: artifact ≤ 2 MiB after UTF-8 encoding; ≤ 10,000 rows; ≤ 50 columns; individual string cells truncated at 4,096 characters.
9. Data must be self-contained. No fetching remote URLs, attaching `javascript:` links, or embedding HTML/script in cell text.
10. Run the existing ticket redaction on all text and data-model values (keys, tokens, invite/session values, emails, live tunnel URLs). Rejection is better than storing a secret; redaction is the fallback when a value looks like a secret but the call can still proceed.
11. `sendDataModel` must be absent or false.

On success: write `a2ui-v1.json`, update `# Visualization`, append the path under `# Attachments`, append an Execution Log line (`Visualization published: GraphicWalker` or `Visualization skipped: …`), auto-commit tickets/attachments when that control-repo setting is enabled, sync GitHub.

OpenMausBot does not need an A2UI agent SDK in v1. It builds the JSON and the MCP tool compiles/validates it.

## 6. Superagent and worker contract

At intake/triage, Superagent:

- Adds the `# Visualization` section with `status: pending`.
- Adds a **requirement** (not an official AC item): “As the last step, call `ticket_submit_visualization` with a valid A2UI v1.0 snapshot of the final work, choosing AgGrid, GraphicWalker, or GanttChart, or skip with a reason if there is no natural visual.”
- Puts the catalog `instructions` and `catalogId` in the worker brief (or an MCP prompt such as `visualization_prompt`).

During review:

- If no submit occurred, remind the worker once, then continue. Record `status: missing` if it is still absent. Move to In Review / Done as today; official AC remain unchecked.
- Do not treat a published visualization as acceptance of the official criteria.
- A failed visualization must not fail the ticket by itself.

Watchdog / permission-gate policy is unchanged.

## 7. Board render area

The local invite-gated FastAPI board at `127.0.0.1:8787` is the only renderer in v1.

### 7.1 API

`GET /api/tickets/{ticket_id}/visualization`

Returns JSON:

```json
{
  "ticket_id": "…",
  "status": "published",
  "component": "GraphicWalker",
  "reason": "…",
  "catalog_id": "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json",
  "protocol_version": "1.0",
  "surface_id": "viz_ak_11_final",
  "supportedCatalogIds": [
    "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json",
    "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json"
  ],
  "messages": [ ]
}
```

For `skipped` / `pending` / `missing` / `invalid`, omit `messages` and include `skip_reason` or `error` as appropriate. Extend `GET /api/tickets/{ticket_id}` with a short `visualization` summary (`status`, `component`, `reason`) so the drawer knows whether to show the pane without a second guess, but load the message list from the visualization endpoint.

Do not expose a write-back endpoint in v1. Drawer interactions stay local to the browser.

### 7.2 Drawer UX

In `webui/static/index.html`, add a **Result visualization** region at the top of the drawer body (`#db`), above Objective:

- `published`: mount the A2UI web renderer (`@a2ui/web_core` or the equivalent web host) into `#viz-root`, replay the snapshot messages, and register native widgets for `AgGrid`, `GraphicWalker`, and `GanttChart` under the kanban-viz `catalogId`.
- `skipped`: show the skip reason in place of the renderer.
- `pending` / `missing`: show a short “No visualization yet” line; do not leave a blank hole.
- `invalid`: show that the snapshot failed validation; keep any previous good snapshot if one still exists on disk.

When a published surface is present, widen the drawer from 620px to about 880px so Grid / GraphicWalker / Gantt are usable. Give `#viz-root` a minimum height of about 360px and full drawer width.

When the drawer closes or another ticket opens, send `deleteSurface` for the previous `surfaceId` (or tear down the host) so ids stay unique for the renderer’s lifetime.

GitHub remains a synced view: the issue body gets the short `# Visualization` markdown and the JSON file is in the repo tree. The issue page itself does not render A2UI. A later optional thumbnail PNG is out of scope for v1.

### 7.3 Interaction rules

GraphicWalker exploration and optional `AgGrid` `editable: true` run on an in-memory **copy** of the data model. Reloading the ticket restores the committed snapshot. There is no API to save edits into the ticket, attachments, or worktree.

## 8. Security and limits

- The worker never ships HTML/CSS/JS. The board maps catalog types to first-party widgets.
- Validate before write and before render. Unknown components, catalogs, or message types are rejected.
- Secrets stay out of git: reuse ticket redaction; extend it to the data model.
- Snapshot data is self-contained; the renderer must not follow arbitrary URLs from the payload.
- Size limits in §5 apply. Health checks and this feature must not create a Simular box.
- Invite-gated board access is unchanged.

## 9. GitHub sync and versioning

Markdown remains authoritative. Sync maps the new section like the other body sections. The attachment is committed with tickets/attachments when control-repo auto-commit is enabled. Per-turn commits and no force-push stay as they are. Revert is an ordinary git revert of the ticket + `a2ui-v1.json` change.

## 10. Implementation plan

v1 steps 1–4 are implemented on the local board (catalog, submit tool, board renderer, Superagent wiring). Official acceptance criteria remain for a human to check. Step 5 is superseded by the v2 enhancement in §12, which is implemented on the local board (not pushed).

The original v1 plan, preserved for history.

1. **Catalog and ticket model** — add `catalogs/kanban-viz/v1/catalog.json`, `Visualization` in `SECTION_ORDER` and `TEMPLATE.md`, parser helpers for the short metadata list.
2. **Submit tool** — `ticket_submit_visualization` with schema validation, redaction, size limits, tests (valid GraphicWalker, unknown component, oversized payload, secret in a cell, skip path, resubmit does not clobber on validation failure).
3. **Board API + render area** — visualization endpoint, drawer pane, A2UI host, one widget first (recommend `GraphicWalker`, which is the strongest fit for recent analysis tickets), then `AgGrid` and `GanttChart`.
4. **Superagent wiring** — triage/review prompts, pending section at intake, one reminder, `missing` status, no official-AC change.
5. **Catalog enrichment** — later components get a new catalog version or additive types in a backward-compatible v1.1 with the same `catalogId` only if existing widgets stay unchanged; otherwise mint `v2/`.

## 11. Open points to settle at implementation time

- Exact official `$ref` names in `common_types.json` for dynamic bindings (the draft catalog uses `DynamicString` / `DynamicValue` and should be aligned to the pinned schema).
- Which A2UI web host package and version to pin (`@a2ui/web_core` or successor).
- Whether `attachment_paths()` should later recurse into subfolders (v1 avoids this by storing `a2ui-v1.json` as a flat file).

## 12. Catalog enhancement (kanban-viz/v2)

**Status:** implemented on the local board (not pushed to the public repo). Implementation commit `40a9b6c`. Tests: 95 passed (`pytest -q`).  
**Date:** 21 November 2026 (Hong Kong time)

This section extends, and does not replace, the v1 contract in §1–11. Existing v1 snapshots remain valid and must keep rendering. Official acceptance criteria still stay unchecked until a human reviews them. GitHub Issues still do not render these widgets; the local board remains the renderer. Skip remains allowed when the work has no natural visual. Example or fixture figures must not be presented as official statistics.

The enhancement adds three capabilities:

1. **`GeoMap`** — a first-class geographical map when the final work is data across regions or point locations.
2. **Interactive `GanttChart`** — the reviewer can modify a project plan (dates, progress, dependencies, add/rename/delete tasks) and re-display the chart. An explicit Save commits the plan.
3. **`MermaidDiagram`** — process-flow and architecture diagrams from Mermaid source text. The reviewer can edit the wording and re-display the diagram. The same Save model as the Gantt applies.

### 12.1 Catalog versioning

**Decision: minted `kanban-viz/v2` with a new `catalogId`.** The existing v1 catalog was not enriched in place.

| Field | Value |
| --- | --- |
| File | `catalogs/kanban-viz/v2/catalog.json` |
| `catalogId` | `https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v2/catalog.json` |
| `protocolVersion` | `1.0` (A2UI protocol stays at v1.0) |
| Artifact filename | still `attachments/<ticket-id>/a2ui-v1.json` (the `v1` refers to the A2UI protocol, not the catalog) |

Reasons:

- The v1 addendum already says breaking catalog changes get a new path (`v2/`) and a new `catalogId`, and that additive types may keep the same id **only if existing widgets stay unchanged**. Interactive Gantt plus an explicit write-back API is a deliberate change from v1’s frozen snapshot and “no write-back” non-goal.
- New component types (`GeoMap`, `MermaidDiagram`) would be rejected by a v1-only host. A new id lets the board advertise both catalogs in `supportedCatalogIds`: v1 snapshots keep their original contract; v2 snapshots require the updated host.
- Protocol, ticket section, and artifact path stay stable, so existing published tickets (including the local AgGrid, GraphicWalker, and Gantt fixtures) do not need to be rewritten.

The v2 catalog includes `AgGrid` and `GraphicWalker` with the same v1 property contracts (exploration remains in-memory only; no Save for those widgets). It includes an enhanced `GanttChart` (see §12.6) plus new `GeoMap` and `MermaidDiagram` types. Workers on a v2-capable board set `@catalogId` (and the `# Visualization` `catalog_id`) to the v2 URI. v1 snapshots continue to point at the v1 URI and stay read-only, including Gantt.

### 12.2 Component choice

The worker still chooses. Superagent still does not pick the component at triage and must not override the choice in the submit tool. It may later criticize a clearly wrong choice in Final Review. The user may name a preferred type in the ticket to steer the worker.

| Component | Use when the final work is… | Do not use when… |
| --- | --- | --- |
| `AgGrid` | Structured rows: statuses, schedules, file or test lists, tabular results | The point of the work is a chart, map, timeline, or diagram |
| `GraphicWalker` | Exploratory analysis: aggregations and charts, including a map as one of several possible views the reviewer may pivot among | The primary deliverable is a regional or location map (use `GeoMap`), a project plan (use `GanttChart`), or a process/architecture diagram (use `MermaidDiagram`); or a simple table is enough |
| `GeoMap` | Data whose meaning is geographic distribution: choropleth by region, or markers at coordinates | The dataset has no region codes or coordinates; the reviewer needs to explore non-geographic encodings (use `GraphicWalker`); or no supported atlas covers the regions (use `AgGrid` or `GraphicWalker`, or skip) |
| `GanttChart` | A project plan or schedule the reviewer may adjust: start/end bars, milestones, dependencies, progress | The work is not a schedule or sequenced plan |
| `MermaidDiagram` | A process flow, sequence, state machine, ER model, or architecture/class diagram expressed as diagram source | The work is a data table, statistical chart, map, or project timeline (use the widgets above); or there is no natural diagram (skip) |
| Basic `Text` (skip or summary) | A small code change or investigation with no natural visual | A dataset, plan, map, or diagram *is* the deliverable |

**`GeoMap` vs `GraphicWalker`.** GraphicWalker’s explorer can include a map mark, and that remains valid for exploratory analysis. `GeoMap` is the first-class choice when the *primary* result is “this value by region” or “these points on a map.” Do not publish both as the primary widget; pick one. Do not treat GraphicWalker’s map mark as a substitute for `GeoMap` in the worker brief now that v2 is enabled.

### 12.3 Persistence model for interactive widgets

`GeoMap` is view-only except for pan, zoom, hover, and legend toggles (in-memory, discarded on reload). `AgGrid` and `GraphicWalker` stay as in v1: exploration or optional grid edits are in-memory only and have no Save.

`GanttChart` (v2 snapshots) and `MermaidDiagram` share **one** persistence model:

- All reviewer edits run on an in-memory **copy** of the bound data (`/tasks` or `/source`). The chart or diagram re-renders from that copy immediately (or on a short debounce for Mermaid).
- Closing the drawer, discarding, or reloading the committed snapshot restores the last saved artifact. Unsaved work is not written to disk, git, or GitHub.
- An explicit **Save** in the Result visualization pane is the only reviewer path that commits edits. A **Discard** reloads the committed snapshot.
- Save does **not** auto-tick official acceptance criteria, does not change ticket status, and does not count as Superagent Final Review.
- Validation and redaction are the same as `ticket_submit_visualization` (plus the widget-specific rules in §12.6–12.7). A failed Save leaves the previous artifact in place (no clobber).
- `sendDataModel` remains absent or false. Save is a first-party board HTTP API, not an A2UI agent data-model stream.

**Save API (board, invite-gated session only):**

`PUT /api/tickets/{ticket_id}/visualization`

```json
{
  "revision": "<sha256 of the current a2ui-v1.json bytes>",
  "component": "GanttChart",
  "tasks": [ ]
}
```

or `{ "revision", "component": "MermaidDiagram", "source": "..." }`.

The server loads the published snapshot, confirms `component` matches the published primary widget, substitutes only the editable bound data, re-validates the full message list against A2UI v1.0 plus the snapshot’s `catalogId`, redacts, and overwrites `a2ui-v1.json`. It must **not** accept a new surface, a different widget type, arbitrary extra messages, HTML/CSS/JS, or remote URLs. Workers continue to publish or replace a whole snapshot only through `ticket_submit_visualization`.

**Concurrency.** The client sends the SHA-256 `revision` it loaded (also acceptable as an `If-Match` hash). If the artifact on disk has a different hash — worker resubmit or another Save — the server returns `409` with the current revision and does not write. The drawer shows that a newer snapshot exists and asks the reviewer to discard local edits and reload, or to copy their changes elsewhere. No silent merge and no silent clobber.

**Audit.** On success, append an Execution Log line such as `Visualization updated by reviewer: GanttChart` (or `MermaidDiagram`) with a timestamp. The invite-gated board session has no display name, so the log uses a generic “reviewer”. Update `# Visualization` with `updated_at` (status stays `published`; official acceptance criteria are not ticked), auto-commit tickets/attachments when that control-repo setting is enabled, and sync the short markdown plus artifact to GitHub as today. Revert remains an ordinary git revert of the ticket + `a2ui-v1.json` change.

**Who can save.** Any authenticated invite-gated board session, the same audience that can already open the ticket. There is no anonymous write. The worker MCP tool is not this endpoint.

### 12.4 Board auto-refresh (implemented)

The board poll (`tick()` every 10 seconds in `webui/static/index.html`) previously called `openTicket(OPEN_ID, true)`, which tore down the visualization host and rewrote the drawer DOM. That cleared in-memory AgGrid sort/filter and GraphicWalker exploration, and would have made Gantt or Mermaid editing unusable.

As-built host behavior:

1. The 10-second poll refreshes the board cards and, if needed, non-visualization drawer fields. It does **not** remount `#viz-root` when the open ticket’s visualization `revision` is unchanged.
2. A dirty flag is kept while the in-memory copy differs from the committed snapshot. Dirty in-memory state is kept; the poll does not tear down the host.
3. If the committed revision changes while the drawer is dirty, a conflict banner is shown: a newer published snapshot is available; Save is rejected with `409` until the reviewer discards and reloads, or otherwise deals with the conflict. The host is not silently remounted.
4. If the revision changed and the drawer is clean, the host remounts from the new snapshot.
5. Closing the drawer or opening another ticket still tears down the previous `surfaceId` as in v1.

This fix applies to v1 widgets as well (AgGrid / GraphicWalker), not only v2.

### 12.5 `GeoMap`

**Purpose.** Display a regional or location-valued result on a map: a choropleth of values by region, and/or markers at WGS84 coordinates.

**When the worker should choose it.** See §12.2. Prefer ISO region codes over free-text names. If the work uses an unsupported atlas (for example a city-district layer that v2 does not vendor), do not invent boundaries; use `AgGrid` or `GraphicWalker`, or skip with that reason.

**Properties (draft contract).**

| Property | Type | Required | Meaning |
| --- | --- | --- | --- |
| `component` | const `GeoMap` | yes | Widget type |
| `title` | `DynamicString` | no | Chart title. Must not present illustrative or fixture data as official statistics. |
| `caption` | `DynamicString` | no | Source or caveat line (unit, date range, “illustrative example data”). |
| `mode` | `"choropleth"` \| `"markers"` \| `"both"` | yes | How to draw the bound data. |
| `atlas` | string enum | if choropleth or `both` | Region boundary set. v2 increment-1 supports only `countries-iso3166-1`. |
| `regions` | `DynamicValue` binding, typically `{"@path":"/regions"}` | if choropleth or `both` | Tabular region rows. |
| `points` | `DynamicValue` binding, typically `{"@path":"/points"}` | if markers or `both` | Tabular point rows. |
| `valueLegend` | `DynamicString` | no | Short unit label for the color scale or marker size. |
| `colorScheme` | enum `blues` \| `oranges` \| `purples` \| `greens` \| `reds` \| `viridis` | no | Named first-party scale only; no CSS or color arrays from the payload. |

**Data shape.**

Choropleth row: `{ "regionCode": "HK", "value": 12.3, "regionName"?: "Hong Kong", "label"?: "…" }`.  
Marker row: `{ "lat": 22.3, "lon": 114.2, "label"?: "…", "value"?: 12.3, "regionCode"?: "HK" }`.

Region identity, in order: ISO 3166-1 alpha-2 (`HK`); ISO 3166-1 alpha-3 (`HKG`), mapped through a first-party table; then a case-insensitive English name match against the vendored atlas. Unmatched or ambiguous rows appear in an **Unmapped** list beside the map. The host must not invent polygons or guess official statistics. Values come only from the worker’s ticket artifacts.

**Renderer.** First-party wrapper around **Leaflet 1.9.4** loaded from a pinned jsDelivr CDN only when this widget is in the snapshot, consistent with today’s no-build static FastAPI board. Leaflet is BSD-2-Clause (OSI-permissive; no paid or Enterprise build). Country polygons are a **vendored** Natural Earth 110m admin-0 dataset (public domain / CC0) at `webui/static/viz/atlas/countries-iso3166-1.geojson`, keyed for `countries-iso3166-1`. The renderer must not fetch GeoJSON, tile URLs, or other resources named in the snapshot. Optional raster basemap tiles use a **host-pinned** Carto Positron tile endpoint with required attribution; if tiles fail, the choropleth still draws on the vendored land polygons. Popups and labels are plain text (escaped), never HTML. Attribution is shown.

**Atlas caveat.** Natural Earth 110m admin-0 has no polygons for Hong Kong, Macao, or Singapore. Those ISO codes appear in the Unmapped list; no boundaries were invented. ISO 3166-2 and Hong Kong district atlases were left out of this increment.

**Limits and security.**

- Agents still must not emit raw HTML, CSS, or JS. No custom GeoJSON, TopoJSON, KML, or shapefiles from the worker.
- No payload URLs, `javascript:` links, or iframe embeds. Unknown `atlas` or `colorScheme` values are rejected.
- ≤ 2,000 region rows and ≤ 2,000 markers, still inside the 2 MiB artifact and 10,000-row caps. Latitude ∈ [-90, 90], longitude ∈ [-180, 180].
- Redaction and cell-length rules in §5 apply to names, labels, and captions.
- Pan/zoom/hover stay in-memory. There is no Save for `GeoMap` in this increment.

**Follow-on (out of this increment).** Subnational atlases (ISO 3166-2, or a curated Hong Kong district layer) would be new `atlas` enum values in a later catalog revision, still vendored first-party, never fetched from the payload.

### 12.6 Interactive `GanttChart` (project planning)

**Purpose.** A project-planning tool: the published plan is shown as a Gantt, the reviewer can change it, the chart re-displays, and an explicit Save commits the plan into the ticket artifact.

**When the worker should choose it.** Unchanged in spirit from v1: timelines, start/end bars, milestones, and dependencies. In v2 this is also the right choice when the ticket *is* a plan the reviewer may adjust.

**Properties.** Keep the v1 shape and add optional flags (v2 catalog only):

| Property | Type | Required | Meaning |
| --- | --- | --- | --- |
| `component` | const `GanttChart` | yes | Widget type |
| `title` | `DynamicString` | no | Plan title. Must not present fixture data as a real project. |
| `tasks` | `DynamicValue`, typically `{"@path":"/tasks"}` | yes | Task array (see below). |
| `editable` | boolean | no | Reviewer may edit the in-memory plan. Default **true** in v2. v1 snapshots have no this flag and stay read-only. |
| `allowAddTasks` | boolean | no | Allow add/delete. Default true when `editable` is true. |

Each task: `id` (stable string, UAX #31-safe or a slug), `name`, `start`, `end` (ISO-8601 dates), optional `milestone` (boolean), `dependsOn` (array of ids), `progress` (0–100), optional `owner`, `notes`. Milestones use `start` (and `end` equal to `start` if present).

**Editor behavior (when `editable` is true).**

- Drag a bar to move it (preserve duration); drag either edge to change start or end; snap to whole days unless a time component is present.
- Edit name, dates, progress, milestone flag, owner, notes, and dependencies in an inspector or a side table. The Gantt re-renders from the in-memory task list after each valid change.
- Add a task (new unique `id` minted by the host), rename, or delete (confirm first; refuse delete while other tasks still depend on it, until those dependencies are cleared).
- Client-side validation before re-display and again on Save: `end` ≥ `start`, unique ids, non-empty names, progress in 0–100, `dependsOn` ids exist, no dependency cycles, ISO-8601 dates, size limits. Invalid edits are rejected with a visible error and do not update the copy.

**Renderer.** Keep the first-party SVG/HTML Gantt in `kanban-viz-host.js` (MIT, this repo). No new paid library. Extend it with pointer handlers and the inspector; do not replace it with Mermaid `gantt` (use this widget for plans). Persistence follows §12.3. Task count in this increment ≤ 500.

### 12.7 `MermaidDiagram`

**Purpose.** Render a process flow or architecture diagram from **Mermaid source text**, then let the reviewer edit that text and re-display the diagram.

**When the worker should choose it.** The deliverable is a flowchart, sequence, state, class, ER, or architecture diagram. The worker emits source text, not an image, not HTML.

**Properties (draft contract).**

| Property | Type | Required | Meaning |
| --- | --- | --- | --- |
| `component` | const `MermaidDiagram` | yes | Widget type |
| `title` | `DynamicString` | no | Diagram title. |
| `source` | `DynamicString` or binding `{"@path":"/source"}` | yes | Mermaid source text only. |
| `diagramType` | enum, optional hint | no | One of the allowlisted types below. The host still parses the source; a mismatch is a warning, not a bypass of the allowlist. |
| `editable` | boolean | no | Show the source editor. Default **true**. |

**Allowlisted leading keywords:** `flowchart`, `graph`, `sequenceDiagram`, `classDiagram`, `stateDiagram`, `stateDiagram-v2`, `erDiagram`, `architecture-beta`. Reject Mermaid `gantt` (use `GanttChart`), `pie`, `xychart-beta`, `gitGraph`, `mindmap`, `quadrantChart`, `sankey`, `packet`, `radar`, and any other type not on the allowlist. Unknown or disallowed types fail validation and Save, and the host shows an error instead of rendering.

**Renderer and safe Mermaid render.** First-party wrapper around **mermaid.js 11.17.2** (MIT; 11.x as specified, not 12.x) from a pinned CDN, loaded only when this widget is in the snapshot. No frontend build. Initialize with `securityLevel: "strict"`, `htmlLabels: false`, and `startOnLoad: false`. Do not enable click callbacks, `loose` security, or runtime `mermaid.initialize` values taken from the payload. `architecture-beta` is on the allowlist for this pinned version.

Mermaid source is **text**, not a script-injection path. Before parse (submit, Save, and re-display):

- Reject `%%{init}` / `%%{` directives, YAML frontmatter, `click` statements, HTML, and URLs (including remote includes, `@import`, and any URL the renderer would fetch).
- Also reject `javascript:`, `data:text/html`, and `vbscript:`.
- Maximum `source` length: **64 KiB** and 400 lines. This field must be exempt from the v1 4,096-character cell truncation so diagrams are not silently chopped; other strings still use the 4,096 cap.
- A parse or render failure shows the error next to the editor and keeps the last good on-screen diagram when one exists. Do not execute recovered source that failed the checks above.

The drawer shows a split editor + diagram when `editable` is true. Re-display on an explicit Apply or a 400ms debounce after the source passes the checks. Persistence follows §12.3 (in-memory until Save).

### 12.8 Superagent, ticket, and board wiring

- **Triage** is unchanged in shape: Superagent adds `# Visualization` with `status: pending` and a requirement to publish or skip. It does not pick the component and does not add an official AC checkbox.
- **Worker brief.** Now that the v2 host is enabled, Superagent and worker briefs use the v2 `catalogId`, the updated `instructions` (the §12.2 choice table, including `GeoMap` vs `GraphicWalker`), and the submit-tool contract. Existing v1 snapshots stay on the v1 catalog id. Skip remains allowed.
- **`ticket_submit_visualization`:** the allowed `component` values include `GeoMap` and `MermaidDiagram`. `GanttChart` remains valid. Validation is against the catalog id actually declared in the snapshot (`kanban-viz/v1` or `v2`). §12.5–12.7 rules apply for the new types. Skip with a reason remains allowed. Resubmit still overwrites the artifact only after validation succeeds. Workers still publish a whole snapshot only through this tool, not through the Save API.
- **GET `/api/tickets/{id}/visualization`:** advertises the basic catalog plus the v1 and v2 kanban-viz catalog ids in `supportedCatalogIds`, and a SHA-256 `revision` of the artifact so the drawer can implement §12.4 and §12.3. Widen the drawer as today; Mermaid’s editor and GeoMap use the same ~880px drawer and a minimum height of about 360px (taller is fine for the editor split view).
- **PUT Save** as in §12.3. v1’s “do not expose a write-back endpoint” remains true for v1 snapshots and for `AgGrid` / `GraphicWalker` / `GeoMap`.
- **GitHub** still syncs only the short markdown section and the artifact file. The issue page does not render maps, Gantt editors, or Mermaid.

### 12.9 Security and limits (additions to §8)

All of §8 still applies: no raw HTML/CSS/JS from agents, validate before write and before render, redaction on the data model, self-contained snapshots, no arbitrary URL following, 2 MiB artifact cap, invite-gated board, no Simular box from this feature. Additions:

- Catalogs remain the contract. New types are accepted only when the snapshot’s `catalogId` is the v2 catalog and the host lists that id.
- `GeoMap` never accepts worker-supplied geography files or tile/resource URLs.
- Mermaid is parsed as text under `securityLevel: "strict"` with the rejections in §12.7. It is not a path to `eval`, inline HTML, or network fetches.
- Save and submit share validation and redaction. Failed writes do not clobber a good artifact.
- Health checks and this enhancement must not introduce a paid dependency. Allowed libraries are OSS / Community builds: Leaflet (BSD-2-Clause), mermaid.js (MIT), existing AG Grid Community (MIT), GraphicWalker (Apache-2.0), first-party Gantt and map wrapper (MIT, this repo), vendored Natural Earth (public domain).

### 12.10 Implementation sequence (completed on the local board)

The sequence below was implemented on the local FastAPI board in commit `40a9b6c` (local only, not pushed). Tests: 95 passed (`pytest -q`). It has not been pushed to the public repo.

1. **Drawer refresh fix (§12.4)** — stop remounting an unchanged or dirty visualization host. This also repairs in-memory AgGrid / GraphicWalker state.
2. **v2 catalog and validation** — add `catalogs/kanban-viz/v2/catalog.json`, extend submit-tool allowed types and Mermaid/`GeoMap` limits (including the 64 KiB `source` cap), advertise the basic catalog plus the v1 and v2 kanban-viz catalog ids.
3. **`GeoMap` host** — Leaflet 1.9.4, vendored ISO country atlas, choropleth and markers, unmapped list, attribution, tests (valid ISO codes, unmatched region, rejected custom GeoJSON / payload URL).
4. **Shared Save path + dirty/conflict UX** — `PUT` with revision (also `If-Match`), Execution Log, no official-AC change, 409 on mismatch, tests for clobber and redaction.
5. **`MermaidDiagram` host** — mermaid.js 11.17.2, safe mermaid render, allowlist, editor, re-display, Save; tests for rejected `click` / `init` / HTML and for a valid flowchart round-trip.
6. **Interactive `GanttChart`** — drag/resize, inspector, add/rename/delete, dependency and cycle checks, re-display, same Save path; tests for cycle rejection and conflict. v1 Gantt snapshots stay read-only.
7. **Superagent / worker briefs** — new tickets use the v2 catalog instructions now that the host is in place. Existing v1 snapshots stay on v1.

### 12.11 Open points

**Resolved at implementation.**

- Pinned library versions: Leaflet 1.9.4 (jsDelivr) and mermaid.js 11.17.2 (11.x as specified, not 12.x).
- `architecture-beta` is included on the allowlist for mermaid.js 11.17.2.
- Reviewer identity on the invite-gated board is not rich enough for a display name; the Execution Log records a generic “reviewer” plus a timestamp.

**Remaining follow-on.**

- Whether a later v2.1 atlas for ISO 3166-2 or Hong Kong districts is justified by real tickets. Subnational atlases were left out of this increment. Natural Earth 110m admin-0 has no polygons for Hong Kong, Macao, or Singapore; those codes are Unmapped, and no boundaries were invented.
