# Visualization prompt

Ticket `{ticket_id}` needs a final-work visualization as the last worker step.

Catalog id: `https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json`
Protocol: A2UI v1.0
Tool: `ticket_submit_visualization` (this is the only way to write the `# Visualization` section and `attachments/<ticket-id>/a2ui-v1.json`). Do not dump raw A2UI JSON into the ticket body with `ticket_update`.

Catalog instructions: Use this catalog only for the ticket's final-work snapshot. Pick exactly one primary widget: AgGrid for structured tables and statuses, GraphicWalker for exploratory charts/aggregations/maps, GanttChart for timelines and dependencies. Bind data with @path into the surface data model; do not embed raw HTML, CSS, or scripts. If the work has no natural visual, skip the visualization and give a reason instead of forcing a chart. Interactive exploration is allowed on a copy of the snapshot; it must not change the ticket.

How to publish:

1. After the substantive work, choose one primary widget (or skip).
2. Build a JSON array of A2UI v1.0 `agent_to_renderer` messages. Preferred form is a single `createSurface` with inline `components` and `dataModel`, `version` `"1.0"`, `catalogId` set to the A2UI basic catalog (`https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json`), and `sendDataModel` absent or false.
3. Layout with basic `Column` / `Row` / `Text` / `Button`. Give the root component `id` `root`. Custom widgets must set `@catalogId` to the kanban-viz catalog id above. Bind data with `{"@path": "/rows"}` (or `/tasks`, `/fields`) that exists in the data model. Do not include `deleteSurface`, `callRendererFunction`, or `agentFunctionResponse`.
4. Call `ticket_submit_visualization` with `ticket_id`, `component` (`AgGrid`, `GraphicWalker`, or `GanttChart`), `reason`, and `messages`.
5. To skip: `ticket_submit_visualization` with `skipped=true` and a `skip_reason`. Use skip for a small code change or investigation with no natural visual. Do not publish a `Text`-only surface as the primary widget.

This is a requirement, not an official acceptance-criteria checkbox. Publishing a visualization does not tick official AC and does not by itself mark the ticket done. Payload data must come from this ticket's own artifacts. Do not invent official statistics. Never include secrets, tokens, emails, remote URLs, or scripts.
