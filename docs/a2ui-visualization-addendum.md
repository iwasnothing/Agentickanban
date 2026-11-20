# Agentic Kanban A2UI Visualization Addendum

**Status:** design, not implemented  
**Date:** 21 November 2026 (Hong Kong time)  
**Protocol:** [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) (current; last updated 8 June 2026)  
**Applies to:** the as-built control plane in this repo (local FastAPI board, Markdown tickets, Superagent, OpenMausBot). This addendum does not replace the system blueprint or the implementation spec.

Superagent requires a final-work visualization as the last worker step. The worker chooses the best catalog component and submits a validated A2UI snapshot. The local board renders it on the ticket. Official acceptance criteria stay unchecked until a human reviews them. A missing or invalid visualization must not, by itself, mark the ticket done.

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
3. After the substantive work, the worker chooses `AgGrid`, `GraphicWalker`, or `GanttChart` (or skips) and calls `ticket_submit_visualization`.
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

Do not start this work from the addendum alone; implement when asked.

1. **Catalog and ticket model** — add `catalogs/kanban-viz/v1/catalog.json`, `Visualization` in `SECTION_ORDER` and `TEMPLATE.md`, parser helpers for the short metadata list.
2. **Submit tool** — `ticket_submit_visualization` with schema validation, redaction, size limits, tests (valid GraphicWalker, unknown component, oversized payload, secret in a cell, skip path, resubmit does not clobber on validation failure).
3. **Board API + render area** — visualization endpoint, drawer pane, A2UI host, one widget first (recommend `GraphicWalker`, which is the strongest fit for recent analysis tickets), then `AgGrid` and `GanttChart`.
4. **Superagent wiring** — triage/review prompts, pending section at intake, one reminder, `missing` status, no official-AC change.
5. **Catalog enrichment** — later components get a new catalog version or additive types in a backward-compatible v1.1 with the same `catalogId` only if existing widgets stay unchanged; otherwise mint `v2/`.

## 11. Open points to settle at implementation time

- Exact official `$ref` names in `common_types.json` for dynamic bindings (the draft catalog uses `DynamicString` / `DynamicValue` and should be aligned to the pinned schema).
- Which A2UI web host package and version to pin (`@a2ui/web_core` or successor).
- Whether `attachment_paths()` should later recurse into subfolders (v1 avoids this by storing `a2ui-v1.json` as a flat file).
