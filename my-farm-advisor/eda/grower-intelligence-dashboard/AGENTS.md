# Grower Intelligence Dashboard — Local Instructions

## Purpose

This subskill owns the grower-level row-crop intelligence dashboard. It reads
all fields of one grower, computes coverage-aware metrics, and serves a six-tab
Streamlit + Plotly app plus a portable data package.

## Safe edit scope

Edits stay in this folder unless the task explicitly asks for parent routing or
root README updates. Do not modify sibling EDA workflows, runtime data, or root
policy from this subskill.

## Runtime contract

- `DATA_PIPELINE_DATA_ROOT` is required and must point outside the checkout.
- Pipeline root is `${DATA_PIPELINE_DATA_ROOT}/data-pipeline` when it exists,
  otherwise the data root itself.
- Read only approved artifacts under
  `growers/<grower>/farms/<farm>/` and `shared/geoadmin/`.
- Never write inside the runtime tree. The builder writes to `--output-dir`.
- Normalize field IDs before joins: lowercase, underscores → hyphens.

## Design constraints

- Keep the app to six tabs: Overview, Field Map, Crop System, Weather &
  Climate, Soil & Canopy, Interpretation.
- Keep the map on real field boundaries, not synthetic points.
- Show coverage for every partial product. Do not present 3-of-10-field soil or
  NDVI metrics as grower-wide averages.
- Use the shared metric functions in `src/metrics.py`; do not duplicate
  formulas in the app or report.
- Use a token-free Plotly basemap (`open-street-map`).
- Keep the palette and KPI card markup in `src/theme.py`.
- Generated data packages stay under `examples/output/` and are gitignored
  except the lightweight preview PNG and the all-grower KPI summary CSV.
- Do not commit runtime data, raw rasters, or geoadmin payloads.

## Command runbook

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"

# Install dashboard extras
"${PY}" -m pip install -r \
  my-farm-advisor/eda/grower-intelligence-dashboard/requirements.txt

# Build all three growers
"${PY}" my-farm-advisor/eda/grower-intelligence-dashboard/src/build_dataset.py \
  --grower-slug il-grower --grower-slug ia-grower --grower-slug ne-grower \
  --output-dir my-farm-advisor/eda/grower-intelligence-dashboard/examples/output

# Render the preview
"${PY}" my-farm-advisor/eda/grower-intelligence-dashboard/src/make_preview.py \
  --grower-slug il-grower \
  --output my-farm-advisor/eda/grower-intelligence-dashboard/examples/output/dashboard_preview_il-grower.png

# Run the app
"${PY}" -m streamlit run \
  my-farm-advisor/eda/grower-intelligence-dashboard/src/app.py
```

## Local validation

```bash
DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime \
  "${PY}" -m unittest discover \
  -s my-farm-advisor/eda/grower-intelligence-dashboard/tests -v
```

Then run the app headlessly and check `/_stcore/health`, or use
`streamlit.testing.v1.AppTest` to exercise all three growers and all six tabs.
Finally run `./scripts/validate.sh` from the repository root.

## Local-delta-only reminder

This nested AGENTS.md records only instructions that differ from the parent or
root files. Do not duplicate root-wide asset, vendor, or validation policy here
except this pointer to `../../../AGENTS.md`.
