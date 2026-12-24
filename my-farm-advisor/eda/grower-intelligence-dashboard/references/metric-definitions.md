# Metric Definitions

Every metric below is computed from runtime artifacts. Thresholds are fixed in
`src/metrics.py`; the app and builder use the same functions so the dashboard,
CSV exports, and written interpretation cannot drift apart.

## Growing season

- Start: April 1 (day of year 91).
- End: September 30 (day of year 273).
- Seasonal metrics use daily rows inside that window only.

## Weather and climate

### Daily growing degree days (GDD)

```text
gdd = max(0, (min(T2M_MAX, 30) + max(T2M_MIN, 10)) / 2 - 10)
```

- Base temperature: 10 °C.
- Upper temperature cap: 30 °C.
- Lower temperature floor: 10 °C.
- Units: °C-days.

The lower floor is the same convention used by the existing
`field-season-storylines` workflow. It prevents strongly negative nights from
pulling the daily mean below the base before the final zero clip.

### Seasonal GDD

Sum of daily GDD over April 1–September 30.

### Seasonal precipitation

Sum of `PRECTOTCORR` over April 1–September 30, in millimetres. This is a
seasonal total, not an annual total. Do not relabel it as annual precipitation.

### Heat-stress days

Count of seasonal days with `T2M_MAX >= 32 °C`.

### Heavy-rain days

Count of seasonal days with `PRECTOTCORR >= 25 mm`.

### Dry spell

Longest run of consecutive seasonal days with `PRECTOTCORR < 1 mm`.

### Climate screening labels

| Label | Rule |
| --- | --- |
| Heat exposure low | Mean seasonal heat-stress days < 15 |
| Heat exposure moderate | 15 ≤ mean heat-stress days < 30 |
| Heat exposure high | Mean heat-stress days ≥ 30 |
| Moisture dry | Mean seasonal precipitation < 450 mm |
| Moisture near-normal | 450–600 mm |
| Moisture wet | Mean seasonal precipitation > 600 mm |

These are screening bands for the seeded Corn Belt / High Plains growers, not
universal agronomic thresholds.

## Cropping System Sustainability Index (CSSI)

CSSI is a 0–100 rotation indicator for row-crop fields. It combines three
transparent components:

```text
evenness = Shannon entropy of the 2019–2023 crop sequence
           normalized by ln(number of distinct crops)

legume_frequency = soybean years / sequence length

corn_run_avoidance = 1 - (longest consecutive corn run / sequence length)

CSSI = 100 × (0.40 × evenness
            + 0.30 × legume_frequency
            + 0.30 × corn_run_avoidance)
```

- Sequence source: dominant CDL crop per year, 2019–2023.
- A single-crop sequence has evenness 0.
- Continuous corn (five corn years) scores 0.
- A field with no corn or soybean years (for example grass/pasture) is marked
  **Perennial / not scored** rather than penalized.
- Classes: **Strong** ≥ 70, **Moderate** 50–69.9, **Low** < 50.

CSSI is a screening indicator. It is **not** a carbon credit, a soil-health
certification, or an economic sustainability score.

## Soil Health Score

Only computed for fields with an SSURGO summary row. The score is a transparent
0–100 diagnostic built from six subscores whose maxima sum to 100:

| Component | Max points | Rule |
| --- | ---: | --- |
| Organic matter | 25 | `clip((OM% − 1) / 3, 0, 1) × 25` |
| Available water capacity | 20 | `clip(AWC_in / 3, 0, 1) × 20` |
| pH | 20 | `clip(1 − |pH − 6.5| / 1.5, 0, 1) × 20` |
| CEC | 15 | `clip((CEC − 10) / 20, 0, 1) × 15` |
| Erosion risk | 10 | low = 10, moderate = 5, high = 0 |
| Drainage class | 10 | well = 10, moderately well = 8, somewhat poorly = 5, poorly = 3, very poorly = 1 |

Missing optional sub-metrics receive a neutral midpoint. Classes: **Strong**
≥ 75, **Moderate** 50–74.9, **Constrained** < 50.

The score is not a laboratory soil-health test. It is a coverage-aware
diagnostic for the fields that have SSURGO summaries.

## Canopy vigor and stress screening

For fields with Sentinel NDVI scenes:

- Usable scene: valid pixels ≥ 35% of the best-covered scene in that field-year
  and a mean NDVI in −1…1.
- Peak NDVI: maximum usable scene mean.
- Seasonal mean NDVI: mean of usable scene means.
- Cumulative NDVI: trapezoidal integral of usable scene means over day of year.
- NDVI dip: a drop of ≤ −0.10 between consecutive usable scenes within 45
  days, ending at NDVI ≥ 0.30.
- Canopy vigor class: **High** ≥ 0.70, **Moderate** 0.50–0.69, **Low** < 0.50.

Canopy vigor is a screening signal, not a yield estimate or a diagnosis.

## Coverage

Every product reports `covered / total` fields. Coverage is computed from the
actual joined field keys, not from file presence alone.
