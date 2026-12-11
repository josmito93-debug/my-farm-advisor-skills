# InnovaTech Bio Suite — Local Instructions

## Purpose

This directory owns the four InnovaTech Bio precision-agriculture pillars (`bio-input-intelligence`, `pasture-livestock-monitor`, `tree-orchard-alerts`, `drone-analytics-pipeline`), their shared CRS/quality-gate core, and the unified Streamlit multi-vertical interface.

## Technical Guardrails

1. **CRS Alignment:** Validate `EPSG:4326` on load/save and project to the local UTM zone (`EPSG:326xx` / `EPSG:327xx`) via `core/crs_governance.py` before any area, distance, volume, or TWI computation.
2. **Optical Cloud Gate (`>=95%`):** Screen optical satellite scenes through `core/quality_gates.py` (`cloud_free_pct >= 95.0`). Never interpolate rejected scenes.
3. **Explicit Coverage Badges:** Emit coverage badges (`covered/total`) for every pillar. Never extrapolate partial sensor or trial coverage as a farm-wide average.
4. **Asset Policy:** Keep committed fixtures under `examples/fixtures/` lightweight (`<100 KB` total). Generate synthetic GeoTIFF rasters in temporary directories during tests; keep runtime orthomosaics and generated `GeoPackage`/`Shapefile`/`ISO-XML` exports gitignored.
5. **Runtime Adapter:** `core/runtime_adapter.py` reads real grower data without writing to `${DATA_PIPELINE_DATA_ROOT}`. Keep NDVI/EVI/NDRE/NDMI proxy caveats and coverage badges; never present partial field coverage as a grower average.
6. **Native UI:** Keep the dashboard on native Streamlit components (`st.metric`, `st.info`/`st.warning`, `st.plotly_chart(..., use_container_width=True)`, `st.dataframe`, `st.segmented_control`, `st.expander`). Do not add custom CSS, HTML cards, or theme overrides. Preserve the 5-second hierarchy: title + data-source toggle + coverage caption, four KPI metrics, "Today's field decision" callout, 65/35 map + ranking canvas, then audit tables inside expanders.

## Local-delta-only reminder

Defer to `../../AGENTS.md` for root-wide repository and validator rules.
