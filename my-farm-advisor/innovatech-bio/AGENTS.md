# InnovaTech Bio Suite — Local Instructions

## Purpose

This directory owns the four InnovaTech Bio precision-agriculture pillars (`bio-input-intelligence`, `pasture-livestock-monitor`, `tree-orchard-alerts`, `drone-analytics-pipeline`), their shared CRS/quality-gate core, and the unified Streamlit multi-vertical interface.

## Technical Guardrails

1. **CRS Alignment:** Validate `EPSG:4326` on load/save and project to the local UTM zone (`EPSG:326xx` / `EPSG:327xx`) via `core/crs_governance.py` before any area, distance, volume, or TWI computation.
2. **Optical Cloud Gate (`>=95%`):** Screen optical satellite scenes through `core/quality_gates.py` (`cloud_free_pct >= 95.0`). Never interpolate rejected scenes.
3. **Explicit Coverage Badges:** Emit coverage badges (`covered/total`) for every pillar. Never extrapolate partial sensor or trial coverage as a farm-wide average.
4. **Asset Policy:** Keep committed fixtures under `examples/fixtures/` lightweight (`<100 KB` total). Generate synthetic GeoTIFF rasters in temporary directories during tests; keep runtime orthomosaics and generated `GeoPackage`/`Shapefile`/`ISO-XML` exports gitignored.
5. **Visual System:** The dark-slate AgriTech design system lives in `app/theme.py`. Use its palette, KPI cards, coverage pills, decision banners, and `theme.apply_layout()` for every Plotly figure. Keep the 5-second hierarchy: header + quality pills, four hero KPI cards, "Today's field decision" banner, 65/35 map + ranking canvas, then technical audit tables inside expanders.

## Local-delta-only reminder

Defer to `../../AGENTS.md` for root-wide repository and validator rules.
