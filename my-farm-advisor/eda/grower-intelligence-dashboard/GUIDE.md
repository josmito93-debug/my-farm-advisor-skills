---
name: grower-intelligence-dashboard
description: Grower-level row-crop intelligence workflow. Builds a portable data package from runtime boundaries, weather, CDL, rotation, SSURGO soil, and Sentinel NDVI, then serves a six-tab Streamlit + Plotly dashboard with KPI cards, real field-boundary maps, exploratory charts, climate views, coverage-aware soil/canopy metrics, and generated interpretation.
version: 1.0.0
author: Boreal Bytes
tags: [eda, dashboard, streamlit, plotly, grower, boundaries, weather, cdl, ssurgo, ndvi, sustainability, final-project]
---

# Workflow: grower-intelligence-dashboard

## Description

Turns every field of a selected grower into one reusable intelligence package
and one interactive dashboard. The workflow joins:

- real OSM field boundaries,
- daily NASA POWER weather,
- USDA CDL crop history 2019–2023,
- rotation summaries,
- SSURGO soil summaries where available,
- Sentinel NDVI scenes where available.

It computes grower and field metrics, exposes them in six tabs, and writes a
deterministic Markdown interpretation.

## When to Use This Workflow

- You need a grower-level view across **all fields of one grower**, not a
  single field.
- You need KPI summary cards plus exploratory, geospatial, climate, soil, and
  canopy views in one app.
- You need a transparent cropping-system sustainability indicator that can be
  computed for every row-crop field.
- You need coverage-aware soil and NDVI diagnostics without pretending they are
  grower-wide averages.
- You are preparing the Final Project "Row Crop Intelligence Data Dashboard".

Do not use it to estimate yield, prescribe inputs, certify sustainability, or
replace an on-farm soil test.

## Inputs

Read-only runtime artifacts under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`:

| Input | Path |
| --- | --- |
| Field boundaries | `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson` |
| Farm metadata | `growers/<grower>/farms/<farm>/farm.json` |
| Daily weather | `.../derived/tables/<farm>_weather_<start>_<end>.csv` |
| CDL composition | `.../derived/tables/<farm>_cdl_2019_2023_full_composition.csv` |
| Rotation summary | `.../derived/tables/<farm>_crop_rotation.csv` |
| SSURGO summary | `.../derived/tables/<farm>_ssurgo_summary.csv` |
| Sentinel NDVI | `.../fields/<field>/satellite/sentinel/<year>/sentinel_<YYYYMMDD>/sentinel_<YYYYMMDD>_ndvi.tif` |
| NDVI summary marker | `.../fields/<field>/derived/summaries/ndvi_yearly_summary.json` |

Exact schemas, units, and seeded coverage are in
[`references/data-contract.md`](references/data-contract.md).

## Install

The runtime virtual environment already provides pandas, numpy, geopandas,
rasterio, rasterstats, scipy, and pyarrow. Add only the dashboard extras:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
"${PY}" -m pip install -r \
  my-farm-advisor/eda/grower-intelligence-dashboard/requirements.txt
```

`requirements.txt` adds `streamlit>=1.68,<2` and `plotly>=7.2,<8`.

## Run the Dashboard

From the repository root:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
"${PY}" -m streamlit run \
  my-farm-advisor/eda/grower-intelligence-dashboard/src/app.py
```

Open the printed URL (default `http://localhost:8501`). Pick a grower in the
sidebar; the app loads all fields for that grower.

## Build the Portable Data Package

```bash
"${PY}" my-farm-advisor/eda/grower-intelligence-dashboard/src/build_dataset.py \
  --grower-slug il-grower \
  --grower-slug ia-grower \
  --grower-slug ne-grower \
  --output-dir my-farm-advisor/eda/grower-intelligence-dashboard/examples/output
```

Omit `--grower-slug` to include every grower with field boundaries.

## Render the Static Preview

```bash
"${PY}" my-farm-advisor/eda/grower-intelligence-dashboard/src/make_preview.py \
  --grower-slug il-grower \
  --output my-farm-advisor/eda/grower-intelligence-dashboard/examples/output/dashboard_preview_il-grower.png
```

## Outputs

The builder writes, per grower:

| File | Contents |
| --- | --- |
| `field_metrics.csv` | One row per field: area, crop shares, rotation, CSSI, climate, soil, NDVI, coverage flags |
| `weather_seasonal.csv` | One row per field-year: GDD, precipitation, heat days, heavy rain, dry spell |
| `crop_history.csv` | Field-year crop composition |
| `ndvi_scenes.csv` | Field-year-date zonal NDVI mean, p25, p75, coverage (covered fields only) |
| `ndvi_year_metrics.csv` | Field-year NDVI peak, season mean, cumulative, dips |
| `fields.geojson` | Boundaries joined to metrics for the map |
| `kpi_summary.json` | Grower KPIs, coverage, farms, warnings |
| `interpretation.md` | Deterministic narrative and actions |

At the output root it also writes `kpi_summary_all_growers.csv`.

## Dashboard Tabs

| Tab | Contents |
| --- | --- |
| **Overview** | Eight KPI cards, field portfolio table, coverage table, field-size chart |
| **Field Map** | Plotly choropleth over real field boundaries; metric selector; field table |
| **Crop System** | Crop composition by year, rotation heatmap, CSSI ranking, rotation table |
| **Weather & Climate** | GDD accumulation by year, seasonal precipitation, heat days, rainfall extremes, field spread |
| **Soil & Canopy** | OM vs AWC scatter, soil health score, NDVI seasonal curve, peak NDVI, coverage warnings |
| **Interpretation** | Generated findings, actions, coverage, caveats, downloadable Markdown |

## Metric Summary

- **CSSI (0–100):** 40% rotation evenness, 30% legume frequency, 30% corn-run
  avoidance. Computed for every row-crop field from the 2019–2023 CDL sequence.
- **Soil Health Score (0–100):** OM, AWC, pH, CEC, erosion risk, drainage.
  Only for fields with SSURGO summaries.
- **Canopy vigor:** peak and seasonal NDVI, cumulative NDVI, dip count. Only
  for fields with Sentinel NDVI.

Full formulas and thresholds are in
[`references/metric-definitions.md`](references/metric-definitions.md).

## Reading the Results

- Coverage badges are part of the result. Soil and NDVI are partial in the
  seeded runtime.
- CSSI is a rotation screening indicator, not a certification.
- NDVI is a canopy stress flag, not a yield estimate.
- Weather is gridded reanalysis at field centroids, not an on-farm sensor.
- CDL labels stop at 2023; 2024–2025 crop years are unclassified.

Interpretation rules are in
[`references/interpretation-rules.md`](references/interpretation-rules.md).

## Validation

```bash
DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime \
  "${PY}" -m unittest discover \
  -s my-farm-advisor/eda/grower-intelligence-dashboard/tests -v

./scripts/validate.sh
```

The runtime tests assert 10 fields per grower, 30 total, soil coverage 3/3/0,
NDVI coverage 3/3/0, complete weather/CDL/rotation joins, and three
continuous-corn fields in Nebraska.

## Limitations

- Soil and NDVI coverage is uneven: 3/10 fields in Illinois and Iowa, 0/10 in
  Nebraska.
- CDL covers 2019–2023 only.
- OSM boundaries are volunteer-mapped, not legal farm boundaries.
- The app is a screening and communication tool, not a prescription engine.
