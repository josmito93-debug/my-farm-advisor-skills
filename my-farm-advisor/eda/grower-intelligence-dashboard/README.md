# Grower Intelligence Dashboard

A reusable grower-level workflow and Streamlit dashboard for the Final Project
**Row Crop Intelligence Data Dashboard**. It reads all fields of a selected
grower from the runtime data pipeline and turns them into KPI cards, exploratory
charts, a real-boundary map, climate views, coverage-aware soil and canopy
diagnostics, and a written interpretation.

![Dashboard preview](examples/output/dashboard_preview_il-grower.png)

## What it answers

- How large is the grower, and what is the latest crop mix?
- Which fields are continuous corn or otherwise rotation-constrained?
- How do seasonal GDD, precipitation, heat stress, and rainfall extremes vary?
- Where are the fields, and how do metrics vary across real boundaries?
- Which covered fields have weaker soil or canopy indicators?
- What actions follow from the data, and what does the data not support?

## Growers and coverage

| Grower | Farm | State / county | Fields | Acres | Soil | NDVI |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| `il-grower` | Prairie Ridge Farm | IL / Iroquois | 10 | 1,488.0 | 3/10 | 3/10 |
| `ia-grower` | Hawkeye Valley Farm | IA / Kossuth | 10 | 1,474.8 | 3/10 | 3/10 |
| `ne-grower` | Platte Valley Farm | NE / York | 10 | 1,060.0 | 0/10 | 0/10 |

Coverage is a first-class result. Soil and NDVI metrics are diagnostic for the
covered fields, not grower-wide averages.

## Quick start

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"

# Dashboard extras only; the runtime already has pandas, numpy, geopandas,
# rasterio, rasterstats, scipy, and pyarrow.
"${PY}" -m pip install -r \
  my-farm-advisor/eda/grower-intelligence-dashboard/requirements.txt

# Run the app
"${PY}" -m streamlit run \
  my-farm-advisor/eda/grower-intelligence-dashboard/src/app.py \
  --server.headless true --server.port 8501 --server.address 0.0.0.0
```

Then open `http://localhost:8501` locally, or forward port `8501` from your
Coder workspace / VS Code **Ports** panel, and choose a grower in the sidebar.

## Runtime dataset locations

All inputs are read-only under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline`:

```text
growers/<grower>/
├── grower.json
└── farms/<farm>/
    ├── farm.json
    ├── boundary/field_boundaries.geojson
    ├── manifests/field-inventory.csv
    ├── derived/tables/
    │   ├── <farm>_weather_2021_2025.csv
    │   ├── <farm>_cdl_2019_2023_full_composition.csv
    │   ├── <farm>_crop_rotation.csv
    │   └── <farm>_ssurgo_summary.csv          # partial coverage
    └── fields/<field>/
        ├── satellite/sentinel/<year>/sentinel_<YYYYMMDD>/sentinel_<YYYYMMDD>_ndvi.tif
        └── derived/summaries/ndvi_yearly_summary.json

shared/geoadmin/
├── l1_states/
└── l2_counties/
```

The app does not require `shared/geoadmin/`; it is available for optional
locator context. The exact schemas and units are in
[`references/data-contract.md`](references/data-contract.md).

## Dependencies

The runtime virtual environment supplies:

- Python 3.14
- pandas, numpy, geopandas, shapely
- rasterio, rasterstats
- scipy, pyarrow

This workflow adds:

```text
streamlit>=1.68,<2
plotly>=7.2,<8
```

See [`requirements.txt`](requirements.txt).

## Build the portable data package

```bash
"${PY}" my-farm-advisor/eda/grower-intelligence-dashboard/src/build_dataset.py \
  --grower-slug il-grower \
  --grower-slug ia-grower \
  --grower-slug ne-grower \
  --output-dir my-farm-advisor/eda/grower-intelligence-dashboard/examples/output
```

Per grower, the builder writes `field_metrics.csv`, `weather_seasonal.csv`,
`crop_history.csv`, `ndvi_scenes.csv`, `ndvi_year_metrics.csv`,
`fields.geojson`, `kpi_summary.json`, and `interpretation.md`. At the output
root it writes [`kpi_summary_il-grower.csv`](examples/output/kpi_summary_il-grower.csv)
and [`kpi_summary_all_growers.csv`](examples/output/kpi_summary_all_growers.csv).

The builder is optional: the Streamlit app can load the runtime directly.

## Render the static preview

```bash
"${PY}" my-farm-advisor/eda/grower-intelligence-dashboard/src/make_preview.py \
  --grower-slug il-grower \
  --output my-farm-advisor/eda/grower-intelligence-dashboard/examples/output/dashboard_preview_il-grower.png
```

## Dashboard tabs

| Tab | What it shows |
| --- | --- |
| **Overview** | Eight KPI cards, field portfolio, coverage table, field-size chart |
| **Field Map** | Plotly choropleth over real field boundaries with a metric selector |
| **Crop System** | Crop composition, rotation heatmap, CSSI ranking, rotation table |
| **Weather & Climate** | GDD accumulation, seasonal precipitation, heat stress, rainfall extremes, field spread |
| **Soil & Canopy** | OM vs AWC, soil health score, NDVI seasonal curve, peak NDVI |
| **Interpretation** | Generated findings, actions, coverage, caveats, downloadable Markdown |

## Metrics

- **Cropping System Sustainability Index (CSSI, 0–100):** 40% rotation
  evenness + 30% legume frequency + 30% corn-run avoidance, computed for every
  row-crop field from the 2019–2023 CDL sequence.
- **Soil Health Score (0–100):** organic matter, available water capacity, pH,
  CEC, erosion risk, and drainage. Only for fields with SSURGO summaries.
- **Canopy vigor:** peak and seasonal NDVI, cumulative NDVI, and NDVI-dip count.
  Only for fields with Sentinel NDVI.

Full formulas are in
[`references/metric-definitions.md`](references/metric-definitions.md). The
deterministic narrative rules are in
[`references/interpretation-rules.md`](references/interpretation-rules.md).

## Documentation

- [`GUIDE.md`](GUIDE.md) — workflow frontmatter, inputs, runbook, outputs.
- [`AGENTS.md`](AGENTS.md) — local edit scope, runtime contract, validation.
- [`references/data-contract.md`](references/data-contract.md) — exact paths,
  schemas, units, coverage.
- [`references/metric-definitions.md`](references/metric-definitions.md) —
  formulas and thresholds.
- [`references/interpretation-rules.md`](references/interpretation-rules.md) —
  deterministic narrative and action rules.
- [`../../../FINAL_PROJECT_REPORT.md`](../../../FINAL_PROJECT_REPORT.md) —
  project overview, dataset description, dashboard explanation, analytical
  interpretation, and AI usage documentation.

## Tests

```bash
DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime \
  "${PY}" -m unittest discover \
  -s my-farm-advisor/eda/grower-intelligence-dashboard/tests -v
```

The runtime tests skip automatically when `DATA_PIPELINE_DATA_ROOT` is absent.
They assert 10 fields per grower, 30 total, soil coverage 3/3/0, NDVI coverage
3/3/0, complete weather/CDL/rotation joins, and three continuous-corn fields in
Nebraska.

## Limitations

- CDL covers 2019–2023; 2024–2025 crop labels are unavailable.
- Weather is gridded NASA POWER reanalysis sampled at field centroids.
- OSM boundaries are volunteer-mapped, not legal farm boundaries.
- Soil and NDVI coverage is partial; the dashboard says so on every relevant
  tab.
- CSSI is a screening indicator, not a carbon or sustainability certification.

## Generated artifacts

The data package under `examples/output/<grower>/` is generated and gitignored.
Only the lightweight preview PNG and the all-grower KPI summary CSV are
committed for review. Runtime data and large geospatial payloads are never
committed.
