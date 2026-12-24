# Examples and Review Artifacts

The grower intelligence workflow produces a portable data package plus a static
preview. Generated data packages are **not** committed; only lightweight review
artifacts are.

## Committed artifacts

| File | Purpose |
| --- | --- |
| [`output/dashboard_preview_il-grower.png`](output/dashboard_preview_il-grower.png) | Static four-panel preview of the dashboard for the README |
| [`output/kpi_summary_il-grower.csv`](output/kpi_summary_il-grower.csv) | One-row KPI summary for `il-grower` |
| [`output/kpi_summary_all_growers.csv`](output/kpi_summary_all_growers.csv) | One-row-per-grower KPI comparison across IL, IA, and NE |

Both are regenerated from runtime data. They are small, reviewable, and contain
no raw rasters or geospatial payloads.

## Generated, gitignored package

Running the builder writes per grower:

```text
output/<grower>/
├── field_metrics.csv
├── weather_seasonal.csv
├── crop_history.csv
├── ndvi_scenes.csv
├── ndvi_year_metrics.csv
├── fields.geojson
├── kpi_summary.json
└── interpretation.md
```

These files are ignored by [`output/.gitignore`](output/.gitignore). Keep them
out of Git; the runtime data root is the source of truth.

## Regenerate

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"

"${PY}" my-farm-advisor/eda/grower-intelligence-dashboard/src/build_dataset.py \
  --grower-slug il-grower --grower-slug ia-grower --grower-slug ne-grower \
  --output-dir my-farm-advisor/eda/grower-intelligence-dashboard/examples/output

"${PY}" my-farm-advisor/eda/grower-intelligence-dashboard/src/make_preview.py \
  --grower-slug il-grower \
  --output my-farm-advisor/eda/grower-intelligence-dashboard/examples/output/dashboard_preview_il-grower.png
```
