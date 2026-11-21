# Catalogs

Official [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) schemas are vendored under `a2ui/v1.0/` for offline validation (Apache-2.0, [a2ui-project/a2ui](https://github.com/a2ui-project/a2ui)). Do not edit those JSON files.

The Agentic Kanban final-work catalog lives at `kanban-viz/v1/catalog.json` (`protocolVersion` `1.0`). `$ref`s such as `common_types.json#/$defs/DynamicString` and `DynamicValue` use the official v1.0 names.

The v2 catalog lives at `kanban-viz/v2/catalog.json` with catalogId
`https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v2/catalog.json`.
It keeps the v1 `AgGrid` and `GraphicWalker` contracts, enhances `GanttChart`
with optional editor flags, and adds `GeoMap` and `MermaidDiagram`. A properties-only
ISO 3166-1 country index used for validation is under `kanban-viz/v2/atlas/`.
v1 snapshots remain valid; new worker briefs should use the v2 catalog id.
