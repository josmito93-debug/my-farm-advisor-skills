# InnovaTech Bio Agronomic Formulas

All metrics are deterministic and implemented in the pillar `src/` modules. The
dashboard, report, and tests share the same functions.

## Growing season conventions

- Weather metrics use April 1 – September 30 for Northern Hemisphere sites.
- Seasonal totals are labelled as seasonal, never as annual.
- Optical indices use only scenes with `cloud_free_pct >= 95.0`.

## Pillar 1 · Biofertilizer Trial & ROI

### Canopy vigor AUC

Trapezoidal area under each optical index over day-of-year, using accepted scenes:

```text
AUC_index = ∫ index(DOY) dDOY
```

Computed separately for `NDVI`, `NDRE`, and `EVI`.

### Synthetic NPK offset

```text
baseline_total = N + P2O5 + K2O (baseline protocol)
treated_total  = N + P2O5 + K2O (treated protocol)

NPK_offset_pct = 100 × (baseline_total − treated_total) / baseline_total
```

### Fertilizer cost savings (USD/ha)

```text
savings = Σ_nutrient (baseline_kg − treated_kg) × unit_cost_usd_kg
```

### Net margin delta (USD/ha)

```text
gross_revenue_lift = (yield_treated − yield_control) × crop_price_usd_ton
net_margin_delta   = gross_revenue_lift + fertilizer_savings − bio_input_cost
bio_input_roi_pct  = 100 × net_margin_delta / bio_input_cost
```

### Stress resilience rating

| Rating | Rule |
| --- | --- |
| `HIGH_STRESS_BUFFERING` | Yield lift > 0, CV reduction ≥ 3 pp, and heat days ≥ 15 or dry spell ≥ 12 days |
| `HIGH_UNIFORMITY_LIFT` | Yield lift > 0, CV reduction ≥ 3 pp, no strong stress context |
| `MODERATE_STABILITY_GAIN` | Yield lift > 0 and CV reduction ≥ 0 |
| `NEUTRAL_OR_VARIABLE` | Otherwise |

## Pillar 2 · Pasture & Livestock (`potreros`)

### Forage dry matter (kg DM/ha)

```text
total_DM = max(0, a·EVI + b·NDMI + c)

grazeable_DM = max(0, total_DM − residual_DM) × utilization_factor
```

Species calibration defaults:

| Species | a (EVI) | b (NDMI) | c | Residual (kg DM/ha) | Entry (kg DM/ha) | Utilization |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| *Brachiaria* | 5200 | 1800 | −350 | 1400 | 2600 | 0.65 |
| *Panicum* | 5600 | 2000 | −400 | 1500 | 2800 | 0.65 |
| *Cynodon* | 4800 | 1600 | −300 | 1200 | 2400 | 0.70 |
| *Lolium* | 5000 | 1700 | −320 | 1300 | 2500 | 0.68 |

### Recovery rate

```text
recovery_rate = (DM_latest − DM_first) / days_elapsed   [kg DM/ha/day]
```

### Carrying capacity (UGG/ha)

```text
1 UGG = 450 kg live weight
daily intake = 13.5 kg DM/day (3.0% of live weight)

carrying_capacity = grazeable_DM / (13.5 × occupation_days)
```

### Rotation status

| Status | Rule |
| --- | --- |
| `OVERGRAZED` | `total_DM < residual_DM`, or `NDMI < 0.05`, or stocking > 1.15 × capacity while below the entry threshold |
| `READY_FOR_ROTATION` | `total_DM ≥ entry_threshold` and `NDVI ≥ 0.62` |
| `RECOVERING` | Everything else |

## Pillar 2b · Herd Thermal Comfort & Microclimate Cooling

### Temperature-Humidity Index (THI)

```text
THI = (1.8 × T + 32) − [(0.55 − 0.0055 × RH) × (1.8 × T − 26)]
```

`T` is air temperature (°C); `RH` is relative humidity (%).

| Alert level | THI |
| --- | --- |
| `COMFORT` | < 72 |
| `MILD_STRESS` | 72 – 78.99 |
| `MODERATE_STRESS` | 79 – 88.99 |
| `SEVERE_STRESS` | ≥ 89 |

Example: `T = 30 °C`, `RH = 60%` → `THI = 79.84` (`MODERATE_STRESS`).

### Thermal Comfort Score (0–100)

Four layers, weighted and renormalized over whichever layers are present:

| Layer | Default weight | Score rule |
| --- | ---: | --- |
| Tree canopy shade | 40% | `clip(shade_pct / 50, 0, 1) × 100`; `shade_pct` is the paddock share with `CHM > 2.5 m` or a tree-cover proxy, adjusted for afternoon solar exposure when available |
| Evapotranspirative cooling | 30% | `0.6 × clip(NDMI / 0.5, 0, 1) + 0.4 × clip((NDVI − 0.2) / 0.65, 0, 1)`, each ×100 |
| Topographic moisture persistence | 20% | `clip((TWI_P95 − 4) / 8, 0, 1) × 100` |
| Measured surface thermal anomaly | 10% | `clip(0.5 − ΔLST / 12, 0, 1) × 100`, `ΔLST = LST_paddock − ranch mean LST` |

```text
score = Σ(w_i × s_i) / Σ(w_i)     for available layers only
```

- Missing LST drops the 10% weight and renormalizes the rest.
- Missing shade/CHM drops the 40% weight and renormalizes the rest.
- Every partial paddock is badged; scores are never extrapolated to missing units.

### Cooling advantage (°C)

```text
cooling_advantage = (score − ranch_mean_score) / 100 × 4.0 °C
```

A 0–4 °C screening span relative to the ranch mean. Negative values are warmer
than the ranch mean. This is a ranking estimate, not a measured air temperature.

### Heat-refuge rotation

When any forecast day reaches `THI ≥ 72`:

1. Keep paddocks with `Thermal Comfort Score ≥ 70` and `grazeable_DM > 0`.
2. Rank by Thermal Comfort Score (descending).
3. Prefer `READY_FOR_ROTATION` paddocks and flag `RECOVERING` ones.
4. Recommend the top 3 as heat-refuge paddocks.

If no paddock clears both filters, the ranking falls back to score-only and then
to grazeable forage, with a warning. If no forecast day reaches `THI 72`, no
refuge recommendation is emitted.


## Pillar 3 · Tree & Orchard Early Warning

### Rolling Z-score

```text
Z_t = (X_t − mean(baseline)) / max(std(baseline), 0.015)
```

`baseline` is the three most recent accepted scenes before the current scene.

### Sudden dip and canopy thinning

```text
delta_NDRE  = NDRE_t − NDRE_(t−1)
delta_NDMI  = NDMI_t − NDMI_(t−1)
thinning_%  = 100 × (mean(baseline canopy cover) − canopy_cover_t) / mean(baseline canopy cover)
water_stress = NDWI_t < 0.10 or delta_NDMI <= −0.07
```

### Severity

| Severity | Rule |
| --- | --- |
| `CRITICAL` | `Z_NDRE ≤ −2.5` or (`delta_NDRE ≤ −0.08` and water stress) |
| `WATCH` | `−2.5 < Z_NDRE ≤ −1.5`, or `delta_NDRE ≤ −0.05`, or canopy thinning ≥ 8% |
| `LOW` | `−1.5 < Z_NDRE ≤ −1.0` |
| none | Everything else |

## Pillar 4 · Drone & VRT

### Canopy Height Model

```text
CHM = max(0, DSM − DTM)
```

### Slope and Topographic Wetness Index

```text
slope = arctan(√((∂z/∂x)² + (∂z/∂y)²))

TWI = ln(A_s / tan(max(slope, 0.1°)))
```

`A_s` is specific catchment area from D8 flow accumulation (cell count × cell
area / cell width).

### Stands and gaps

- Canopy pixels: `CHM ≥ 1.5 m` and `NDVI ≥ 0.35`.
- Stands: 8-connected components with at least 3 pixels.
- Gap fraction: `100 × (1 − canopy_pixels / field_pixels)`.

### K-means zones and rates

- Features: standardized `NDVI`, `NDRE`, `GNDVI`, `CHM`, `TWI`.
- `k ∈ {3, 4, 5}`, deterministic `random_state=42`.
- Vigor index: `0.65 × mean_NDVI + 0.35 × normalized_mean_CHM`.
- Lowest-vigor zone receives `max_rate_l_ha`; highest-vigor zone receives
  `min_rate_l_ha` (default 10–25 L/ha).
