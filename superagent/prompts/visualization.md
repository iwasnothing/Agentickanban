# Visualization brief

Ticket `{ticket_id}` needs a final-work visualization as the last worker step.

Catalog id: `https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v2/catalog.json`

Tool: `ticket_submit_visualization` (this is the only way to write the `# Visualization` section and `attachments/<ticket-id>/a2ui-v1.json`). Do not dump raw A2UI JSON into the ticket body with `ticket_update`.

Worker path (bots have no ticket tools): the worker writes `.ticket/visualization.json` in its workspace as
`{"ticket_id", "component", "reason", "messages"}` (or `{"ticket_id", "skipped": true, "skip_reason"}`).
After every `bot_send_prompt` turn the control plane validates and publishes that file automatically and
logs `Visualization auto-publish: ...` in the turn result (the `visualization` field of the tool result).
To publish or retry by hand, call `ticket_submit_visualization(ticket_id, messages_file=".ticket/visualization.json")`
— the server reads the file, so never paste large JSON into the tool call. Keep snapshots under ~200 KB
(hard limit 1 MiB for files); aggregate or sample instead of dumping raw rows. Writing a JSON file is not
publishing: it is published only when the tool (or auto-publish) returns ok and `# Visualization` says `published`.

Catalog instructions: Use this catalog only for the ticket's final-work snapshot. Pick exactly one primary widget: AgGrid for structured tables and statuses; GraphicWalker for exploratory charts and aggregations (including a map as one of several views the reviewer may pivot among); GeoMap when the primary result is geographic distribution (choropleth by region or markers at coordinates) — do not treat GraphicWalker's map mark as a substitute for GeoMap; GanttChart for project plans and schedules the reviewer may adjust; MermaidDiagram for process-flow, sequence, state, ER, class, or architecture diagrams expressed as Mermaid source text. Bind data with @path into the surface data model; do not embed raw HTML, CSS, or scripts, custom GeoJSON, or resource URLs. If the work has no natural visual, skip the visualization and give a reason instead of forcing a chart. AgGrid, GraphicWalker, and GeoMap exploration (including pan/zoom) stay on an in-memory copy and must not change the ticket. For GanttChart and MermaidDiagram, reviewer edits also start on an in-memory copy; only an explicit Save on the board writes the bound data back to the artifact. Do not present illustrative or fixture data as official statistics.

How to publish:

1. After the substantive work, choose one primary widget (or skip). Superagent does not pick the component for you. The user may name a preferred type in the ticket.
2. Build a JSON array of A2UI v1.0 `agent_to_renderer` messages. Preferred form is a single `createSurface` with inline `components` and `dataModel`, `version` `"1.0"`, `catalogId` set to the A2UI basic catalog (`https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json`), and `sendDataModel` absent or false.
3. Layout with basic `Column` / `Row` / `Text` / `Button`. Give the root component `id` `root`. Custom widgets must set `@catalogId` to the kanban-viz **v2** catalog id above. Bind data with `{"@path": "/rows"}` (or `/tasks`, `/fields`, `/regions`, `/points`, `/source`) that exists in the data model. Do not include `deleteSurface`, `callRendererFunction`, or `agentFunctionResponse`.
4. Workers: write the object above to `.ticket/visualization.json` (auto-published after the turn). Superagent: call `ticket_submit_visualization` with `ticket_id` and `messages_file` (preferred), or with `component` (`AgGrid`, `GraphicWalker`, `GeoMap`, `GanttChart`, or `MermaidDiagram`), `reason`, and small inline `messages`.
5. To skip: the worker writes `{"ticket_id", "skipped": true, "skip_reason"}` to the same file, or Superagent calls `ticket_submit_visualization` with `skipped=true` and a `skip_reason`. Use skip for a small code change or investigation with no natural visual. Do not publish a `Text`-only surface as the primary widget.

Choice guide (pick one primary widget):

- `AgGrid` — structured rows: statuses, schedules, file or test lists, tabular results.
- `GraphicWalker` — exploratory analysis: aggregations and charts, including a map as one of several possible views the reviewer may pivot among. Do not use GraphicWalker when the *primary* deliverable is a regional map (use `GeoMap`), a project plan (use `GanttChart`), or a process/architecture diagram (use `MermaidDiagram`).
- `GeoMap` — data whose meaning is geographic distribution: choropleth by ISO 3166-1 region, or markers at WGS84 coordinates. Prefer ISO codes. If no supported atlas covers the regions, use `AgGrid` or `GraphicWalker`, or skip; do not invent boundaries or supply custom GeoJSON or tile URLs.
- `GanttChart` — a project plan or schedule the reviewer may adjust (start/end bars, milestones, dependencies, progress).
- `MermaidDiagram` — a process flow, sequence, state machine, ER model, or architecture/class diagram as Mermaid source text (not an image, not HTML). Do not use Mermaid `gantt` (use `GanttChart`).

Do not publish both `GeoMap` and `GraphicWalker` as the primary widget; pick one. Do not treat GraphicWalker's map mark as a substitute for `GeoMap`.

This is a requirement, not an official acceptance-criteria checkbox. Publishing a visualization does not tick official AC and does not by itself mark the ticket done. Payload data must come from this ticket's own artifacts. Do not invent official statistics. Never include secrets, tokens, emails, remote URLs, or scripts.
