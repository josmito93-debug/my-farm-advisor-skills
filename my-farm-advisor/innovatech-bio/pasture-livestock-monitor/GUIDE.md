---
name: pasture-livestock-monitor
description: Track rotational grazing paddocks (potreros) across Brachiaria, Panicum, Cynodon, and Lolium using Sentinel-2 NDVI/EVI/NDMI and weather to estimate forage dry matter (kg DM/ha), post-grazing recovery rate, and UGG/ha stocking rate alerts.
version: 1.0.0
author: Jose Figueroa / Boreal Bytes
tags: [innovatech-bio, pasture, potreros, ugg-ha, livestock, ndmi, brachiaria]
---

# Workflow: pasture-livestock-monitor

## Overview

Monitors rotational grazing paddocks (`potreros`) using cloud-screened (`>=95%`)
Sentinel-2 `NDVI`, `EVI`, and `NDMI` time series plus daily `GDD` and rainfall.
Estimates total and grazeable forage dry matter (`kg DM/ha`), post-grazing
recovery rate (`kg DM/ha/day`), days to the entry threshold, and carrying
capacity (`UGG/ha`, where `1 UGG = 450 kg LW = 13.5 kg DM/day`). Compares
InnovaTech Bio inoculated paddocks against untreated paddocks.

## Species calibration

*Brachiaria brizantha*, *Panicum maximum*, *Cynodon nlemfuensis*, and
*Lolium perenne* ship with residual dry matter, entry threshold, and utilization
defaults. Paddock attributes can override the residual and entry thresholds.
Full table: [`../references/agronomic-formulas.md`](../references/agronomic-formulas.md).

## Run

```bash
PY="${DATA_PIPELINE_DATA_ROOT:-$HOME/my-farm-advisor-runtime}/data-pipeline/.venv/bin/python"
"${PY}" - <<'PY'
import sys
from pathlib import Path
root = Path("my-farm-advisor/innovatech-bio").resolve()
sys.path[:0] = [str(root), str(root / "pasture-livestock-monitor" / "src")]
import pasture_metrics as pm

fix = root / "examples" / "fixtures"
bundle = pm.evaluate_pasture_paddocks(fix / "pasture_paddocks_sample.geojson", fix / "pasture_timeseries_sample.csv")
print(bundle.coverage_badge.format_badge())
print(bundle.paddocks_summary.to_string(index=False))
print(bundle.treatment_comparison.to_string(index=False))
PY
```

## Outputs

| Output | Contents |
| --- | --- |
| `paddocks_summary` | Latest NDVI/EVI/NDMI, total/grazeable DM, recovery rate, days to entry, stocking vs. capacity, rotation status |
| `paddocks_gdf` | Paddock polygons with UTM area and summary joined |
| `treatment_comparison` | Inoculated vs. untreated biomass, recovery, capacity, ready/overgrazed counts |
| `timeseries_accepted` / `rejected` | Cloud-gated scene ledger |

## Alerts

| Status | Rule |
| --- | --- |
| `OVERGRAZED` | Biomass below residual, NDMI < 0.05, or stocking > 1.15 × capacity below entry |
| `READY_FOR_ROTATION` | Biomass ≥ entry threshold and NDVI ≥ 0.62 |
| `RECOVERING` | Everything else |

## Rules

- Rejected scenes are never interpolated.
- Partial paddock coverage is badged and never reported as a farm average.
- Forage models are calibrated screening estimates, not weigh-wagon measurements.
