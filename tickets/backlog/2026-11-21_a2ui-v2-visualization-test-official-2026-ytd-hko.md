---
id: 2026-11-21_a2ui-v2-visualization-test-official-2026-ytd-hko
title: 'A2UI v2 visualization test: official 2026 YTD HKO daily max/mean/min temperatures (through latest published day)'
status: backlog
assignee_bot: null
github_issue: null
github_project_item_id: null
priority: low
labels: [example, a2ui-v2, visualization-example, official-hko-2026]
created_at: '2026-11-21'
updated_at: '2026-11-21'
---

# Objective
This is an A2UI v2 board-visualization test ticket, not a real climate-research assignment. Publish a GraphicWalker time series of official Hong Kong Observatory daily maximum, mean and minimum temperatures (°C) at the Hong Kong Observatory station for calendar year 2026, year-to-date through the latest day officially published as of 21 November 2026. Use official HKO sources only; do not invent, interpolate, or forecast missing days, and do not present this as 2027 data.

# Requirements
- (none)

# Context
- Local A2UI v2 visualization test only; do not treat this as a research assignment.
- Retrieved 21 November 2026, 11:31–11:32 HKT (Asia/Hong_Kong). Station: Hong Kong Observatory (HKO). Units: °C.
- Official range used: 1 January 2026 to 19 November 2026 inclusive (323 complete daily observations). 20–21 November 2026 were not yet published and are omitted.
- 1 Jan–31 Oct 2026 (304 days, all completeness C): HKO Climate Open Data API — Maximum https://data.weather.gov.hk/weatherAPI/opendata/opendata.php?dataType=CLMMAXT&station=HKO&year=2026&rformat=csv ; Mean https://data.weather.gov.hk/weatherAPI/opendata/opendata.php?dataType=CLMTEMP&station=HKO&year=2026&rformat=csv ; Minimum https://data.weather.gov.hk/weatherAPI/opendata/opendata.php?dataType=CLMMINT&station=HKO&year=2026&rformat=csv. Dataset: https://data.gov.hk/en-data/dataset/hk-hko-rss-daily-temperature-info-hko.
- 1–19 Nov 2026 (19 days): official HKO Daily Extract https://www.hko.gov.hk/cis/dailyExtract/dailyExtract_202611.xml (human page https://www.hko.gov.hk/en/cis/dailyExtract.htm?y=2026&m=11; file last-modified 20 November 2026, 10:30:37 HKT). The Climate API year=2026 feed had not released November yet (monthly update; the month=11 query returned no rows).
- The official Daily Extract file for July 2026 ends on 30 July (file last-modified 31 July 2026, 10:30:22 HKT) and omits 31 July. That day is included from the Climate API (2026-07-31: max 27.6, mean 26.0, min 23.9 °C, completeness C). No other calendar days in 1 Jan–19 Nov 2026 are missing.
- Widget: GraphicWalker line chart of date × temperature_c (°C), colored by Maximum / Mean / Minimum, kanban-viz/v2. Single-station Hong Kong Observatory series, so GeoMap is not appropriate.
- Leave official acceptance criteria unticked. Do not sync this test ticket to the public GitHub repo. Do not overwrite the separate fictional 2027 fixture ticket.

# Acceptance Criteria
- [ ] (to be defined)

# Attachments
- attachments/2026-11-21_a2ui-v2-visualization-test-official-2026-ytd-hko/a2ui-v1.json

# Visualization
- status: published
- component: GraphicWalker
- reason: Official GraphicWalker time series of HKO daily maximum, mean and minimum temperatures (°C) at the Hong Kong Observatory, 1 January–19 November 2026 (latest published day at retrieval on 21 November 2026). Official observations only; not a forecast and not 2027 data.
- catalog_id: https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v2/catalog.json
- protocol_version: 1.0
- surface_id: viz_2026_11_21_a2ui_v2_visualization_test_official_2026_ytd_hko_final
- artifact: attachments/2026-11-21_a2ui-v2-visualization-test-official-2026-ytd-hko/a2ui-v1.json
- published_at: 2026-11-21

# Execution Log
## Visualization
- Visualization published: GraphicWalker

# Final Review
- (filled when done)
