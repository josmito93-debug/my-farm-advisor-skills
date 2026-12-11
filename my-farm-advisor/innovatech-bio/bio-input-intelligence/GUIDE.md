---
name: bio-input-intelligence
description: Connect yield-eval (yield_comparison.json) outputs with spatial field/zone boundaries (GeoPackage/GeoJSON), compare Treated vs. Control NDVI/NDRE/EVI AUC and yield stability, and compute Bio-Input ROI and synthetic NPK fertilizer offsets in USD/ha.
version: 1.0.0
author: Jose Figueroa / Boreal Bytes
tags: [innovatech-bio, biofertilizer, roi, yield-eval, ndre, npk-offset]
---

# Workflow: bio-input-intelligence

## Overview

Connects `yield_comparison.json` trial outputs to spatial boundaries
(`GeoJSON` or `GeoPackage`), screens optical scenes at `>= 95.0%` cloud-free
pixels, computes seasonal `NDVI`, `NDRE`, and `EVI` Area Under the Curve (AUC),
and runs the **Bio-Input ROI & Synthetic Fertilizer Offset Calculator** across:

- row crops (corn, soybeans, wheat),
- Andean/horticultural crops (potato, garlic, vegetables),
- perennial/tropical systems (avocado, coffee).

## Inputs

| Input | Required | Notes |
| --- | --- | --- |
| `yield_comparison.json` | yes | From `yield-eval`; see [`../references/data-contracts.md`](../references/data-contracts.md) |
| Trial zones GeoJSON/GeoPackage | recommended | `EPSG:4326`, joined on `zone_id` or `field_id` |
| `protocol` block | yes | Product, bio-input cost, NPK baseline/treated, unit prices, crop price |
| `stress_context` block | optional | Heat days ≥ 32 °C, dry-spell days, seasonal precipitation |

## Run

```bash
PY="${DATA_PIPELINE_DATA_ROOT:-$HOME/my-farm-advisor-runtime}/data-pipeline/.venv/bin/python"
"${PY}" - <<'PY'
import sys
from pathlib import Path
root = Path("my-farm-advisor/innovatech-bio").resolve()
sys.path[:0] = [str(root), str(root / "bio-input-intelligence" / "src")]
import yield_eval as ye, roi_calculator as rc

fix = root / "examples" / "fixtures"
bundle = ye.load_yield_comparison(fix / "yield_comparison_sample.json", fix / "trial_zones_sample.geojson")
roi = rc.evaluate_trial_roi(bundle)
print(bundle.coverage_badge.format_badge())
print(roi.to_dict())
PY
```

## Outputs

- `zones_df` — per-zone yield, CV, usable scenes, `NDVI`/`NDRE`/`EVI` AUC, peaks.
- `zones_gdf` — the same joined to boundaries, with UTM `area_ha` and centroids.
- `paired_replicates` — matched Treated/Control deltas by replicate.
- `BioInputRoiSummary` — NPK offset (kg/ha and %), fertilizer savings, net margin
  delta, ROI %, CV reduction, and stress-resilience rating.

## Rules

- Scenes below 95% cloud-free are rejected and reported; they are never imputed.
- ROI is reported only for matched Treated/Control pairs.
- Yields are `ton/ha`; economics are `USD/ha`; prices are per crop in the protocol.
- CSSI/ROI outputs are screening diagnostics, not certifications.
