# Kanban A2UI visualization host (v1)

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

The renderer does not follow URLs from the snapshot payload. Reviewer edits in GraphicWalker or an editable AgGrid stay in an in-memory copy; reloading the ticket restores the committed snapshot.

There is no `node_modules` or frontend build step for v1. If you later vendor the libraries, add a `webui/viz/` package and a documented esbuild step, keep `node_modules/` gitignored, and point the import map at the local bundle.
