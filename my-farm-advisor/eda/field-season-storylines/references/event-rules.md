# Event Rules

All rules are deterministic and threshold-driven. Every numeric threshold is a
CLI flag so the workflow is reusable beyond the prototype field. Defaults are
listed below and are chosen for a US Midwest corn/soybean season.

## NDVI events

| Event | Rule | Default | Why |
| --- | --- | --- | --- |
| Rapid green-up | ΔNDVI between consecutive usable scenes ≥ `--greenup-delta` within 30 days | `0.15` | Captures canopy closure; a 0.15 jump is well above scene noise for a uniform field |
| NDVI dip | ΔNDVI ≤ `--dip-delta` before day-of-year 300 | `-0.10` | Flags a possible stress or senescence event early enough to compare with weather |
| Low coverage | Valid pixels < 35% of the best-covered scene in the year | `0.35` | Prevents a thin cloud-free sliver from masquerading as a field mean |

NDVI events use the zonal mean inside the field boundary. Consecutive scenes
more than 30 days apart are not used for green-up detection because the rate is
no longer meaningful.

## Precipitation events

| Event | Rule | Default | Why |
| --- | --- | --- | --- |
| Heavy rain | Daily precipitation ≥ `--heavy-rain-mm` | `25 mm` | Roughly a 1-inch day; a common field-work and runoff threshold |
| Wet spell | ≥ `--wet-spell-days` consecutive days with ≥ 1 mm | `3 days` | Identifies sustained field-capacity recharge |
| Dry spell | ≥ `--dry-spell-days` consecutive days with < 1 mm | `14 days` | A two-week dry window is agronomically meaningful in the Midwest |

The heaviest rain days are labelled on the plot; all events go to the CSV.

## Temperature events

| Event | Rule | Default | Why |
| --- | --- | --- | --- |
| Heat stress | `T2M_MAX` ≥ `--heat-threshold` | `32 °C` | Approximate upper-90s °F; corn/soybean heat-stress onset |
| Extreme heat | `T2M_MAX` ≥ `--extreme-heat` | `35 °C` | Severe heat; reported separately in metrics |
| Frost | `T2M_MIN` ≤ `--frost-threshold` | `0 °C` | Freezing minimum |
| Cool snap | ≥ `--cool-run-days` consecutive days with `T2M_MIN` ≤ `--cool-threshold` | `3 days ≤ 5 °C` | Cool nights that can slow early development |

The hottest day and the last spring / first fall frost dates are annotated.

## GDD definition

```
Tmax_c = min(T2M_MAX, 30 °C)
Tmin_c = max(T2M_MIN, 10 °C)
GDD_day = max(((Tmax_c + Tmin_c) / 2) - 10, 0)
```

This matches the existing pipeline convention in
`generate_eda_multigrower.py`. Accumulation starts January 1. The April 1 –
October 31 window is shaded and its subtotal is reported; the 25/50/75%
milestones are computed against that season subtotal.

## Annotation policy

- The plot labels at most `--max-event-labels` events per panel (default 3),
  chosen by magnitude, to avoid clutter.
- Every detected event is written to
  `field_season_events_<grower>_<field>.csv` regardless of whether it is
  labelled.
- Callouts are generated from the same numbers as the plot, so the caption and
  the visual cannot drift apart.

## Limitations

These rules are heuristic screening aids, not calibrated agronomic diagnoses.
They ignore planting date, hybrid/variety, irrigation, soil water-holding
capacity, and management. A flagged dip or heat window should be confirmed
against field notes before being treated as crop damage.
