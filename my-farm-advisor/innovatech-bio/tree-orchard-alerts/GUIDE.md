---
name: tree-orchard-alerts
description: Sub-parcel and individual tree-crown early-warning alert system using NDVI, NDRE, NDWI, and NDMI Z-score anomaly and sudden-dip detection to emit georeferenced LOW, WATCH, and CRITICAL pins.
version: 1.0.0
author: Jose Figueroa / Boreal Bytes
tags: [innovatech-bio, orchard, tree-crowns, z-score, ndre, early-warning]
---

# Workflow: tree-orchard-alerts

## Overview

Monitors perennial tree crops, orchards, and agroforestry blocks at sub-parcel or
individual crown level. Screens scenes at `>=95%` cloud-free, computes rolling
baseline Z-scores and sudden drops in `NDRE`, `NDVI`, `NDWI`, `NDMI`, and canopy
cover, then exports georeferenced `LOW`, `WATCH`, and `CRITICAL` pins with
biological intervention recommendations.

## Detection rules

| Signal | Rule |
| --- | --- |
| Z-score | `Z = (X_t − mean(baseline)) / max(std(baseline), 0.015)` |
| Sudden dip | `ΔNDRE ≤ −0.05` (WATCH) or `≤ −0.08` with water stress (CRITICAL) |
| Water stress | `NDWI < 0.10` or `ΔNDMI ≤ −0.07` |
| Canopy thinning | Relative canopy-cover drop ≥ 8% |

Full formulas: [`../references/agronomic-formulas.md`](../references/agronomic-formulas.md).

## Run

```bash
PY="${DATA_PIPELINE_DATA_ROOT:-$HOME/my-farm-advisor-runtime}/data-pipeline/.venv/bin/python"
"${PY}" - <<'PY'
import json, sys
from pathlib import Path
root = Path("my-farm-advisor/innovatech-bio").resolve()
sys.path[:0] = [str(root), str(root / "tree-orchard-alerts" / "src")]
import orchard_alerts as oa

fix = root / "examples" / "fixtures"
bundle = oa.evaluate_orchard_alerts(fix / "orchard_blocks_sample.geojson", fix / "orchard_timeseries_sample.csv")
print(bundle.coverage_badge.format_badge())
print(bundle.alerts_df.to_string(index=False))
Path("/tmp/orchard_alerts.geojson").write_text(json.dumps(bundle.alerts_geojson(), indent=2))
PY
```

## Outputs

- `alerts_export.geojson` / `.csv` — georeferenced pins with severity, trigger,
  Z-scores, deltas, water-stress flag, canopy thinning, and recommended action.
- `unit_diagnostics` — every unit, including `NONE` rows for audited health.
- `units_gdf` — blocks/crowns with diagnostics joined and UTM area/centroids.
- Rejected-scene ledger from the `>=95%` cloud gate.

## Intervention guidance

| Severity | Action |
| --- | --- |
| `CRITICAL` | Scout within 48h, confirm pathogen/nematode/water driver, then targeted soil consortium + foliar biostimulant |
| `WATCH` | Scout within 7 days; preventive drench or foliar biostimulant |
| `LOW` | Monitor next acquisition; rule out phenology or atmosphere artifact |

## Rules

- Alerts are screening flags, not confirmed diagnoses.
- Pins are stored in `EPSG:4326`; distances and crown metrics use local UTM.
- Partial unit coverage is badged, never extrapolated.
