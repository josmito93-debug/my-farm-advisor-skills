---
name: field-season-storylines
description: Single-field, single-season weather and Sentinel NDVI storylines for Assignment 3. Renders a four-panel aligned dashboard (NDVI, daily precipitation, Tmax/Tmin, cumulative GDD) with deterministic event annotations and short generated callouts, plus a cross-year contact sheet and event summary tables.
version: 1.0.0
author: Boreal Bytes
tags: [eda, ndvi, sentinel, weather, gdd, cdl, dashboard, matplotlib, rasterio]
---

# Workflow: field-season-storylines

## Description

Turns one field-season of approved `data-pipeline` artifacts into a single
reviewable image. Four panels share one time axis:

1. Sentinel NDVI time series (per-scene zonal mean with a p25–p75 band)
2. Daily precipitation
3. Temperature and extremes (Tmax / Tmin)
4. Cumulative growing degree days (GDD)

Heavy rain, heat stress, frost/cool periods, dry and wet spells, rapid NDVI
green-up, and NDVI dips are detected deterministically and drawn on the plot as
short callouts. The same run also emits a cross-year contact sheet and
machine-readable event/summary tables.

## When to Use This Workflow

- Explaining one field-season as a compact weather + canopy timeline
- Submitting an Assignment 3 storyline with defensible, reproducible evidence
- Comparing the same field across multiple years on a common phenology axis
- Flagging candidate stress windows before a deeper agronomic review

Do not use it to compare growers, classify crops, or estimate yield. CDL only
labels the crop-year; it is not a management record.

## Inputs

Read-only runtime artifacts under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`:

| Input | Path | Used for |
| --- | --- | --- |
| Sentinel NDVI scenes | `growers/<grower>/farms/<farm>/fields/<field>/satellite/sentinel/<year>/sentinel_<YYYYMMDD>/sentinel_<YYYYMMDD>_ndvi.tif` | NDVI time series |
| Field boundary | `.../fields/<field>/boundary/field_boundary.geojson` | Zonal mask |
| Daily weather | `.../fields/<field>/weather/daily_weather.csv` | Precipitation, temperature, GDD |
| CDL by year | `growers/<grower>/farms/<farm>/derived/tables/<farm>_<year>_cdl.csv` | Crop-year label |
| NDVI yearly composite | `.../fields/<field>/derived/features/ndvi_year_<year>_composite.tif` | Optional context only |

Exact schemas and units are in
[`references/data-contract.md`](references/data-contract.md).

## Run the Workflow

Prototype one season first:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/eda/field-season-storylines/src/generate_field_season_storylines.py \
  --grower-slug il-grower \
  --farm-slug il-grower-illinois \
  --field-slug osm-1499317763 \
  --years 2023
```

Then render every available year and the contact sheet:

```bash
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/eda/field-season-storylines/src/generate_field_season_storylines.py \
  --grower-slug il-grower \
  --farm-slug il-grower-illinois \
  --field-slug osm-1499317763 \
  --all-years \
  --contact-sheet
```

The script prints a JSON summary with output paths, byte sizes, and per-year
metrics. Default output directory is this workflow's `examples/output/`.

## Outputs

| File | What it shows |
| --- | --- |
| `field_season_<grower>_<field>_<year>.png` | One aligned four-panel season dashboard |
| `field_season_contact_sheet_<grower>_<field>_<first>-<last>.png` | Cross-year NDVI, GDD, precipitation, and metric comparison |
| `field_season_events_<grower>_<field>.csv` | Every detected event with date range, magnitude, and detail |
| `field_season_summary_<grower>_<field>.csv` | One row per year with season metrics and callouts |
| `field_season_summary_<grower>_<field>.json` | Metrics, callouts, thresholds, and input provenance |

## Panel Design

- **NDVI.** Per-scene zonal mean inside the field boundary, with a p25–p75
  band. Scenes with less than 35% of the best-covered scene's valid pixels are
  drawn as open markers and excluded from the trend, peak, and green-up/dip
  detection.
- **Precipitation.** Daily `PRECTOTCORR` bars in millimetres. The heaviest
  events are labelled.
- **Temperature.** `T2M_MAX` and `T2M_MIN` with a shaded daily range, a
  heat-threshold line, and a frost line. The hottest day and frost dates are
  annotated.
- **GDD.** Cumulative GDD from January 1 using base 10 °C and a 30 °C Tmax cap,
  with the April 1 – October 31 growing window shaded. Season subtotal and
  25/50/75% milestone dates are marked.

All four panels share the same January–December date axis.

## Event Detection

Thresholds and rationale are documented in
[`references/event-rules.md`](references/event-rules.md). Defaults: heavy rain
≥ 25 mm/day, heat stress ≥ 32 °C, extreme heat ≥ 35 °C, frost ≤ 0 °C, cool snap
≥ 3 days ≤ 5 °C, rapid green-up ΔNDVI ≥ +0.15, NDVI dip ≤ −0.10. Every
threshold is a CLI flag.

## Reading the Results

- A green-up callout marks canopy development, not a management decision.
- An NDVI dip is a candidate stress signal; confirm against rainfall, heat, and
  scene coverage before drawing a conclusion.
- CDL dominance below about 50% means the field is mixed; the title keeps the
  measured share so the label is not overstated.
- GDD is a thermal summary, not a maturity prediction. It ignores planting
  date, hybrid, and water stress.

## Limitations

- Sentinel scenes are irregular in time and cloud-masked; gaps are expected.
- The 2021–2023 CDL tables label crops. 2024–2025 have NDVI and weather but no
  CDL, so they are labelled "Unclassified / CDL not available" rather than
  inferred.
- Weather is gridded NASA POWER reanalysis sampled at a point/centroid, not an
  on-farm sensor.
- Event rules are heuristic and configurable; they are not calibrated to a
  specific hybrid or management system.

## Regenerating the Committed Artifacts

PNGs, event tables, and summary files under `examples/output/` are small review
artifacts committed on purpose, following the Assignment 2 precedent. Raw
runtime data stays under `DATA_PIPELINE_DATA_ROOT` and must not be committed.
Regenerate with the commands above against the same grower/farm/field slugs.
