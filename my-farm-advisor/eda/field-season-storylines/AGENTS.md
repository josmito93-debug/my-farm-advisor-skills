# Field-Season Storylines — Local Instructions

## Purpose

This subskill owns the single-field, single-season "weather & NDVI storyline"
workflow for Assignment 3. It reads Sentinel-derived NDVI, NASA POWER daily
weather, and USDA CDL crop-year tables, then renders one aligned four-panel
dashboard per growing season with automatic event annotations and short
generated callouts.

## Safe edit scope

Edits stay in this folder. Do not change parent `SKILL.md`, sibling EDA
workflows, or root policy from this subskill unless the task explicitly asks
for it.

## Runtime contract

- `DATA_PIPELINE_DATA_ROOT` is required and must be an absolute path outside
  the skill checkout.
- Pipeline root is `${DATA_PIPELINE_DATA_ROOT}/data-pipeline` when it exists,
  otherwise the data root itself.
- Read only approved runtime artifacts under
  `growers/<grower>/farms/<farm>/fields/<field>/`:
  - `satellite/sentinel/<year>/sentinel_<YYYYMMDD>/sentinel_<YYYYMMDD>_ndvi.tif`
  - `weather/daily_weather.csv`
  - `boundary/field_boundary.geojson`
  - `derived/features/ndvi_year_<year>_composite.tif` (optional context only)
- Read crop-year identification from
  `growers/<grower>/farms/<farm>/derived/tables/<farm>_<year>_cdl.csv`.
- Never write inside the runtime tree. Generated outputs go to `--output-dir`,
  which defaults to this subskill's `examples/output/`.

## Design constraints

- Static output only: one PNG per season, one contact-sheet PNG, one event CSV,
  and one summary CSV/JSON. No interactive dashboards or web apps.
- Four vertically stacked panels with a shared time axis: NDVI, daily
  precipitation, Tmax/Tmin, cumulative GDD.
- Event rules are deterministic and configurable; thresholds live in
  [`references/event-rules.md`](references/event-rules.md).
- Committed figures stay under 1 MB each at dpi 150. Do not commit raw runtime
  data or geospatial payloads.
- Standard data stack only: pandas, numpy, rasterio, geopandas, matplotlib.
- Do not invent crop labels beyond CDL. Years without a CDL table are rendered
  as "Unclassified / CDL not available".

## Command runbook

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/eda/field-season-storylines/src/generate_field_season_storylines.py \
  --grower-slug il-grower \
  --farm-slug il-grower-illinois \
  --field-slug osm-1499317763 \
  --years 2023
```

Omit `--years` (or pass `--all-years`) to render every year that has both
Sentinel NDVI and weather coverage.

## Local validation

Run the prototype year first and inspect the PNG for panel alignment,
annotation clutter, and low-coverage scene handling. Then render all years and
confirm each PNG is under 1 MB. Run `./scripts/validate.sh` from the repository
root after structural changes.

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or
root files. Do not duplicate root-wide asset, vendor, or validation policy here
except this pointer to `../../../AGENTS.md`.
