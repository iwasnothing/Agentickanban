# Vendored country atlas (ISO 3166-1)

`countries-iso3166-1.geojson` is a slimmed FeatureCollection derived from
[Natural Earth](https://www.naturalearthdata.com/) 110m admin-0 countries
(public domain). Geometry coordinates are rounded; only ISO codes and English
name fields are kept.

- **Source file:** `ne_110m_admin_0_countries` from the Natural Earth vector distribution
  (`nvkelso/natural-earth-vector`).
- **License:** public domain / CC0 (Natural Earth).
- **Keying:** ISO 3166-1 alpha-2 (`isoA2`) and alpha-3 (`isoA3`). When Natural Earth's
  `ISO_A2` is not a two-letter code (for example France, Norway, Taiwan), `ISO_A2_EH`
  is used. Features without a usable ISO code are kept for name match only.
- **Limits:** This 110m admin-0 layer does not include every ISO 3166-1 territory
  (Hong Kong, Macao, and Singapore have no polygon at this scale). The host must not
  invent boundaries; unmatched region codes appear in the Unmapped list.

Do not replace this with worker-supplied GeoJSON.
