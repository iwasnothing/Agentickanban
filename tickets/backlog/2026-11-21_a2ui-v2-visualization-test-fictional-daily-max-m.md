---
id: 2026-11-21_a2ui-v2-visualization-test-fictional-daily-max-m
title: 'A2UI v2 visualization test: fictional daily max/mean/min temperatures of Hong Kong in 2027 (illustrative fixture, not official statistics)'
status: backlog
assignee_bot: null
github_issue: null
github_project_item_id: null
priority: low
labels: [example, a2ui-v2, fictional, visualization-example]
created_at: '2026-11-21'
updated_at: '2026-11-21'
---

# Objective
This is an A2UI v2 board-visualization test ticket, not a real climate-research assignment. Publish an exploratory time-series visualization of a clearly fictional 2027 daily maximum, mean and minimum temperature series for Hong Kong, so the local board drawer can be tested. Official daily temperatures for 2027 cannot exist yet (today is 21 November 2026). All figures in the snapshot are a synthetic illustrative fixture generated for this test; they must never be presented or labeled as official Hong Kong Observatory or government statistics, observations, or forecasts.

# Requirements
- (none)

# Context
- Local A2UI v2 visualization test only; do not treat this as official research.
- Today is 21 November 2026. The year 2027 has not occurred, so official HKO daily maximum, mean and minimum temperatures for Hong Kong in 2027 cannot exist.
- Hong Kong Observatory does publish official tables with this title for past years (dataset: https://data.gov.hk/en-data/dataset/hk-hko-rss-daily-temperature-info-hko ; Climate API: https://data.weather.gov.hk/weatherAPI/opendata/opendata.php). Those official series were not copied or relabeled as 2027.
- This ticket uses a complete 365-day fictional 2027 example series (2027 is not a leap year), generated with documented seed 20271121 for board testing only. Not official statistics; never call these figures HKO data.
- Widget choice: GraphicWalker time series (date, series, temperature_c in °C). This is a single-place Hong Kong series, so GeoMap is not appropriate.
- Do not tick official acceptance criteria. Do not sync this example to the public GitHub repo.

# Acceptance Criteria
- [ ] (to be defined)

# Attachments
- attachments/2026-11-21_a2ui-v2-visualization-test-fictional-daily-max-m/a2ui-v1.json

# Visualization
- status: published
- component: GraphicWalker
- reason: Illustrative GraphicWalker time series of a fictional 2027 daily max/mean/min temperature fixture for Hong Kong (365 days, °C). Not official HKO or government statistics; 2027 has not occurred as of 21 November 2026.
- catalog_id: https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v2/catalog.json
- protocol_version: 1.0
- surface_id: viz_2026_11_21_a2ui_v2_visualization_test_fictional_daily_max_m_final
- artifact: attachments/2026-11-21_a2ui-v2-visualization-test-fictional-daily-max-m/a2ui-v1.json
- published_at: 2026-11-21

# Execution Log
## Visualization
- Visualization published: GraphicWalker

# Final Review
- (filled when done)
