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

## Herd thermal comfort & microclimate cooling

[`src/thermal_comfort.py`](src/thermal_comfort.py) adds THI heat-stress
forecasting and a 0–100 paddock Thermal Comfort Score.

### THI forecast

```text
THI = (1.8 × T + 32) − [(0.55 − 0.0055 × RH) × (1.8 × T − 26)]
```

| Level | THI |
| --- | --- |
| `COMFORT` | < 72 |
| `MILD_STRESS` | 72 – 78.99 |
| `MODERATE_STRESS` | 79 – 88.99 |
| `SEVERE_STRESS` | ≥ 89 |

The 7-day forecast comes from `pasture_heat_forecast_sample.csv`
(`date`, `forecast_temp_c`, `forecast_rh_pct`).

### Thermal Comfort Score

| Layer | Weight | Input |
| --- | ---: | --- |
| Tree canopy shade | 40% | `shade_pct` (CHM > 2.5 m or tree-cover proxy) |
| Evapotranspirative cooling | 30% | `latest_ndmi` + `latest_ndvi` |
| Topographic moisture persistence | 20% | `twi_p95` |
| Measured surface thermal anomaly | 10% | `lst_c` vs. ranch mean |

Missing layers are dropped and weights renormalized; each partial paddock is
badged. `cooling_advantage_c` is a 0–4 °C screening estimate vs. the ranch mean.

### Heat-refuge rotation

When any forecast day reaches `THI ≥ 72`, paddocks with a Thermal Comfort Score
≥ 70 and grazeable forage are ranked by score, and the top 3 are recommended,
preferring `READY_FOR_ROTATION` paddocks. If no paddock clears both filters, the
ranking relaxes to score-only and then to grazeable forage. If no day reaches
72, no recommendation is made.

```bash
PY="${DATA_PIPELINE_DATA_ROOT:-$HOME/my-farm-advisor-runtime}/data-pipeline/.venv/bin/python"
"${PY}" - <<'PY'
import sys
from pathlib import Path
import pandas as pd
root = Path("my-farm-advisor/innovatech-bio").resolve()
sys.path[:0] = [str(root), str(root / "pasture-livestock-monitor" / "src")]
import pasture_metrics as pm, thermal_comfort as tc

fix = root / "examples" / "fixtures"
pasture = pm.evaluate_pasture_paddocks(fix / "pasture_paddocks_sample.geojson", fix / "pasture_timeseries_sample.csv")
thermal = tc.evaluate_thermal_comfort(pasture.paddocks_gdf, pd.read_csv(fix / "pasture_heat_forecast_sample.csv"))
print(thermal.banner_text)
print(thermal.paddocks[["paddock_id", "thermal_comfort_score", "cooling_advantage_c"]].to_string(index=False))
print(thermal.refuges[["paddock_id", "thermal_comfort_score", "rotation_priority"]].to_string(index=False))
PY
```

Formulas: [`../references/agronomic-formulas.md`](../references/agronomic-formulas.md).

## Rules

- Rejected scenes are never interpolated.
- Partial paddock coverage is badged and never reported as a farm average.
- Forage and thermal-comfort models are calibrated screening estimates, not
  weigh-wagon or on-animal sensor measurements.
- Shade and TWI are site properties, not InnovaTech Bio product effects; NDMI and
  vigor differences are the product-relevant signals.
