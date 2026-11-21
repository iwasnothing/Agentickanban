# Kanban A2UI visualization host (v1 + v2)

The local board uses a **thin custom A2UI v1.0 host** (`kanban-viz-host.js`), not `@a2ui/web_core`.

The official web core is a protocol engine meant to sit under a Lit/React/Angular renderer. This board is a single static FastAPI page, the snapshot is frozen (no live stream, `sendDataModel` is false, no catalog functions), and the interesting widgets are custom (`AgGrid`, `GraphicWalker`, `GanttChart`). A custom host that consumes the same v1.0 message list and natively renders `Column` / `Row` / `Text` / `Button` plus those three widgets is the maintainable fit.

## Widgets and licenses

| Widget | Build | License |
| --- | --- | --- |
| AG Grid Community 36.3.0 | OSS / Community only (not Enterprise) | MIT |
| GraphicWalker 0.6.0 (`@kanaries/graphic-walker`) | OSS | Apache-2.0 |
| GanttChart | First-party SVG/HTML in this host | MIT (this repo) |
| Official A2UI v1.0 schemas vendored under `catalogs/a2ui/v1.0/` | [a2ui-project/a2ui](https://github.com/a2ui-project/a2ui) | Apache-2.0 |

## CDN pins

The host JS and CSS in this folder are committed and served from `/static/viz/` (auth-gated). AG Grid Community and GraphicWalker are loaded from pinned CDNs **only when that widget is in the snapshot**:

- `https://cdn.jsdelivr.net/npm/ag-grid-community@36.3.0/+esm` plus its official CSS
- `https://esm.sh/@kanaries/graphic-walker@0.6.0?deps=react@19.2.0,react-dom@19.2.0` plus `style.css` from jsdelivr

After importing AG Grid Community, the host registers `AllCommunityModule` once with `ModuleRegistry.registerModules` before `createGrid`. That is required for the 33+/36 ESM build; without it, header filter menus do not appear. Catalog column `type` values (`text`, `number`, `date`) are mapped to the matching community text, number, or date filter.

A published GraphicWalker `chart` (`mark`, `x`, `y`, `color`, `size`, `aggregation`) is converted to GraphicWalker 0.6 TerseSpec and passed as `chart: [normalize(...)]` so the starting view is drawn on load. The deprecated `spec` prop is a different shape and must not receive a Vega-Lite `{mark, encoding}` object — that leaves the explorer blank. Auto Viz starts collapsed (`defaultUIConfig.panels.autoViz.expanded: false`); reviewers can still expand it and use Field List / Filters. The ticket drawer widens to 1280px for GraphicWalker so the plot area stays readable.

The renderer does not follow URLs from the snapshot payload. Reviewer edits in GraphicWalker or an editable AgGrid stay in an in-memory copy; reloading the ticket restores the committed snapshot.

There is no `node_modules` or frontend build step for v1. If you later vendor the libraries, add a `webui/viz/` package and a documented esbuild step, keep `node_modules/` gitignored, and point the import map at the local bundle.

## v2 widgets

The host also renders `kanban-viz/v2` snapshots. v1 snapshots keep rendering and stay read-only.

| Widget | Build | License |
| --- | --- | --- |
| GeoMap (Leaflet 1.9.4) | OSS, pinned CDN + vendored Natural Earth 110m admin-0 atlas | BSD-2-Clause (Leaflet), public domain (Natural Earth) |
| MermaidDiagram (mermaid.js 11.17.2) | OSS, pinned CDN, `securityLevel: "strict"`, `htmlLabels: false` | MIT |
| GanttChart (interactive on v2 only) | First-party SVG/HTML in this host | MIT (this repo) |

### CDN pins (loaded only when that widget is in the snapshot)

- `https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js` plus official `leaflet.css`
- `https://cdn.jsdelivr.net/npm/mermaid@11.17.2/+esm`

Country polygons are served from `/static/viz/atlas/countries-iso3166-1.geojson` (vendored). The renderer does not fetch GeoJSON, tile URLs, or other resources named in the snapshot. Optional Carto Positron tiles are host-pinned; if they fail, the choropleth still draws on the vendored polygons.

v2 `GanttChart` and `MermaidDiagram` support an explicit Save (`PUT /api/tickets/{id}/visualization`) that writes only the bound `/tasks` or `/source` after the same validation and redaction as submit. A `revision` SHA-256 of the artifact bytes is required; a mismatch returns 409. AgGrid, GraphicWalker, and GeoMap have no write-back. Official acceptance criteria are not changed by Save.
