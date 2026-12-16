# InnovaTech Bio Data Contracts

All vector data is stored in `EPSG:4326` (WGS84 lon/lat) and projected to the
local UTM zone for metric area, distance, volume, and terrain calculations.
Heavy rasters, orthomosaics, GeoPackages, Shapefiles, and ISO-XML payloads stay
outside Git under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline` or a gitignored
output folder. Lightweight fixtures live in `examples/fixtures/`.

## 1. `yield_comparison.json` (Pillar 1)

Produced by the `yield-eval` workflow and consumed by `bio-input-intelligence`.

```json
{
  "schema_version": "1.0.0",
  "trial_id": "ITB-2025-IL-001",
  "grower_slug": "il-grower",
  "farm_slug": "prairie-ridge-farm",
  "field_id": "osm-1499317764",
  "crop": "corn",
  "system": "row_crop",
  "season_year": 2025,
  "stay_green_threshold": 0.45,
  "max_cloud_frac": 0.05,
  "protocol": {
    "product_name": "InnovaTech Bio RhizoMax + NitroFix",
    "application_type": "seed_inoculant_plus_foliar_biostimulant",
    "bio_input_cost_usd_ha": 45.0,
    "baseline_npk_kg_ha": {"N": 180.0, "P2O5": 70.0, "K2O": 90.0},
    "treated_npk_kg_ha": {"N": 135.0, "P2O5": 52.5, "K2O": 75.0},
    "fertilizer_unit_cost_usd_kg": {"N": 1.20, "P2O5": 1.35, "K2O": 0.85},
    "crop_price_usd_ton": 210.0
  },
  "stress_context": {
    "heat_stress_days_gte_32c": 24,
    "max_dry_spell_days": 16,
    "seasonal_precip_mm": 468.0
  },
  "zones": [
    {
      "zone_id": "Z-TREATED-01",
      "field_id": "osm-1499317764",
      "treatment": "treated",
      "replicate": 1,
      "crop": "corn",
      "system": "row_crop",
      "area_ha": 12.4,
      "yield_ton_ha": 12.9,
      "yield_cv_pct": 5.8,
      "seasonal_indices": [
        {"date": "2025-07-22", "doy": 203, "ndvi": 0.87, "ndre": 0.66, "evi": 0.76, "cloud_free_pct": 99.1}
      ]
    }
  ],
  "fields": [
    {
      "field_id": "osm-1499317764",
      "crop": "corn",
      "post_treated_yield_kg_ha": 12900.0,
      "post_control_yield_kg_ha": 11650.0,
      "delta_yield_kg_ha": 1250.0,
      "delta_yield_pct": 10.73
    }
  ]
}
```

- `system`: `row_crop` | `andean_horticultural` | `perennial_tropical`.
- `zones[]` drives zone-level ROI. `fields[]` is the BACI summary block from
  `yield-eval`; when `zones[]` is absent, the loader synthesizes paired zone rows
  from `post_treated_yield_kg_ha` / `post_control_yield_kg_ha`.
- `seasonal_indices[]` must carry `cloud_free_pct` (or `valid_pixel_ratio` /
  `cloud_frac`). Scenes below 95% are rejected and listed in the rejection ledger.

## 2. Trial boundaries (Pillar 1)

`trial_zones_sample.geojson` (or `.gpkg`) is an `EPSG:4326` polygon layer with
`zone_id`, `field_id`, `treatment`, `replicate`, `crop`, and `system`. The loader
joins on `zone_id` when present, otherwise `field_id`, and verifies UTM area.

## 3. Pasture paddocks (`potreros`, Pillar 2)

`pasture_paddocks_sample.geojson` (`EPSG:4326`):

| Field | Type | Notes |
| --- | --- | --- |
| `paddock_id` | text | Primary key |
| `paddock_name` | text | Display label |
| `treatment` | text | `innovatech_inoculated` \| `untreated` |
| `forage_species` | text | *Brachiaria*, *Panicum*, *Cynodon*, *Lolium* |
| `target_residual_dm_kg_ha` | float | Residual dry matter after grazing |
| `entry_threshold_dm_kg_ha` | float | Rest-rotation entry threshold |
| `current_herd_ugg` | float | Current herd in UGG (1 UGG = 450 kg LW) |
| `last_grazing_exit_date` | ISO date | Start of recovery window |
| `target_occupation_days` | int | Planned grazing days |
| `shade_pct` | float | Share of paddock with CHM > 2.5 m or tree-cover proxy |
| `twi_p95` | float | P95 Topographic Wetness Index (from `micro_topography.py` or DEM proxy) |
| `lst_c` | float or null | Land Surface Temperature (°C); null when LST is unavailable |
| `chm_available` | bool | Whether a drone CHM supported `shade_pct` |
| `forecast_temp_c`, `forecast_rh_pct` | float | Current conditions used for the paddock THI snapshot |
| geometry | Polygon | EPSG:4326 |

`pasture_timeseries_sample.csv`:

| Column | Units |
| --- | --- |
| `paddock_id` | text |
| `date` | ISO date |
| `ndvi`, `evi`, `ndmi` | index |
| `cloud_free_pct` | % (scene gate `>= 95.0`) |
| `gdd_daily` | °C-days |
| `precip_mm` | mm/day |

`pasture_heat_forecast_sample.csv` (7-day horizon):

| Column | Units |
| --- | --- |
| `date` | ISO date |
| `forecast_temp_c` | °C (daily max or hourly value) |
| `forecast_rh_pct` | % |

For hourly feeds, `thermal_comfort.daily_peak_thi()` accepts a `timestamp`
column and aggregates to daily peak THI before the alert tiers are applied.

## 4. Orchard blocks and tree crowns (Pillar 3)

`orchard_blocks_sample.geojson` (`EPSG:4326`): `unit_id`, `unit_type`
(`block` | `tree_crown`), `crop_variety`, `planting_year`, `treatment`,
geometry.

`orchard_timeseries_sample.csv`: `unit_id`, `date`, `ndvi`, `ndre`, `ndwi`,
`ndmi`, `canopy_cover_pct`, `cloud_free_pct`.

Alert output (`alerts_export.geojson` / `.csv`): `alert_id`, `unit_id`,
`unit_type`, `crop_variety`, `treatment`, `date`, `severity`
(`LOW` | `WATCH` | `CRITICAL`), `primary_trigger`, `z_ndre`, `delta_ndre`,
`ndre`, `ndvi`, `ndwi`, `ndmi`, `canopy_cover_pct`, `canopy_thinning_pct`,
`lon`, `lat`, `recommended_intervention`.

## 5. Drone rasters and VRT outputs (Pillar 4)

Input GeoTIFFs (any CRS; reprojected to the local UTM zone on load):

| Layer | Contents | Units |
| --- | --- | --- |
| `rgb_ortho.tif` | RGB orthomosaic | 8-bit |
| `multispectral_ndvi.tif` | NDVI | −1…1 |
| `multispectral_ndre.tif` | NDRE | −1…1 |
| `multispectral_gndvi.tif` | GNDVI | −1…1 |
| `dsm.tif` | Digital Surface Model | m |
| `dtm.tif` | Digital Terrain Model | m |

Outputs (generated, gitignored):

- `vrt_prescription.gpkg` — layer `vrt_zones`, `EPSG:4326`.
- `vrt_prescription.shp` — Shapefile with 10-character fields.
- `TASKDATA.XML` — ISO 11783-10 TaskData skeleton with product and per-zone rates.
- `vrt_zones_summary.csv` and `vrt_prescription.json` — lightweight review copies.

## 6. Runtime layout

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/
├── trials/yield-eval/
│   ├── yield_comparison.json
│   └── trial_zones.gpkg | trial_zones.geojson
├── livestock/
│   ├── paddocks.geojson
│   └── paddock_sentinel_timeseries.csv
├── orchard/
│   ├── blocks_and_crowns.geojson
│   ├── orchard_spectral_timeseries.csv
│   └── alerts_export.geojson
└── drone/<flight_date>/
    ├── rgb_ortho.tif
    ├── multispectral_ndvi.tif
    ├── multispectral_ndre.tif
    ├── multispectral_gndvi.tif
    ├── dsm.tif
    ├── dtm.tif
    └── prescriptions/
```

## 7. Runtime adapter mapping (`core/runtime_adapter.py`)

`DATA_PIPELINE_DATA_ROOT` is resolved to `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`
when that folder exists. The adapter discovers every
`growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson` and never
writes inside the runtime tree.

### Discovered inputs

| Layer | Runtime path | Use |
| --- | --- | --- |
| Field boundaries | `farms/<farm>/boundary/field_boundaries.geojson` | Real `EPSG:4326` polygons, UTM `area_ha`, centroids |
| Crop history | `derived/tables/<farm>_cdl_2019_2023_full_composition.csv` | Latest dominant crop and crop share |
| Daily weather | `derived/tables/<farm>_weather_<start>_<end>.csv` | GDD, precipitation, heat days ≥32 °C, RH, VPD, dry spell |
| Soil | `derived/tables/<farm>_ssurgo_summary.csv` | OM, pH, AWC, CEC, drainage, erosion (partial) |
| Sentinel NDVI | `fields/<field>/satellite/sentinel/<year>/<scene>/*_ndvi.tif` | Accepted scenes, zonal mean NDVI, AUC, peak |
| Landsat NDVI | `fields/<field>/satellite/landsat/.../*_ndvi.tif` | Fallback when Sentinel is absent |
| DEM | `fields/<field>/terrain/dem/dem_clipped.tif` | TWI P95 and elevation context |

Scene manifests supply `cloud_cover`; `cloud_free_pct = 100 − cloud_cover` must be
`>= 95.0` or the scene is logged as rejected. Duplicate dates prefer Sentinel
over Landsat. Rejected rows retain field, date, source, cloud-free %, and the rejection
reason, and surface in every tab's rejected-scene audit expander.

### Pillar mapping

| Pillar | Mapping on real data | Explicit caveat |
| --- | --- | --- |
| Bio-Input ROI | Fields paired within the same crop, alternating treated/control cohorts. Yield is a CDL crop base adjusted by relative NDVI AUC. | Observational paired-field comparison, not a randomized trial. |
| Pasture & Livestock | Each field is a rotational unit (`paddock_id = field_id`), species `Lolium perenne`, herd `1.2 × area_ha` UGG. | Forage metrics only for fields with accepted scenes. |
| Thermal comfort | `twi_p95` from DEM, NDVI/NDMI proxies for evapotranspiration, 7-day peak-heat window from the latest seasonal weather. | CHM/shade and LST are absent at runtime; weights renormalize and badges report `0/N`. |
| Orchard alerts | Each field is a block; rolling Z-scores on NDVI, derived NDRE/NDMI/NDWI proxies, canopy cover = NDVI × 100. | NDRE/NDMI/NDWI are NDVI-derived proxies, not true red-edge/SWIR indices. |
| Drone VRT | Real field geometry; real DEM and latest NDVI when present, otherwise a synthetic grid over the real polygon. | Badge states exactly which layers are real vs. synthetic. |

### Seeded coverage

| Grower | Fields | SSURGO | NDVI scenes | DEM/TWI | Cloud gate |
| --- | ---: | ---: | ---: | ---: | --- |
| `il-grower` | 10 | 3/10 | 3/10 (180/221 scenes) | 3/10 | ≥95% |
| `ia-grower` | 10 | 3/10 | 3/10 | 3/10 | ≥95% |
| `ne-grower` | 10 | 0/10 | 0/10 | 0/10 | no optical scenes |

### Dashboard switching

`Runtime Data` in the header reveals a **Grower / Farm** selector
(`All Growers`, `il-grower`, `ia-grower`, `ne-grower`). Switching updates all six
tabs. `All Growers` concatenates field-level results; coverage captions report
the combined counts.

### Map rendering contract (`core/map_helpers.py`)

- All web-map geometry and overlays are emitted in `EPSG:4326`; metric layers
  remain in the local UTM grid.
- Basemap tiles are Esri World Imagery (`sourcetype="raster"`); field polygons
  and alert pins sit above the imagery.
- Map center/zoom are computed from the combined geometry bounds
  (`fit_map_view`) so every field of a grower fits the viewport; no fixed zoom.
- The Drone & VRT NDVI overlay uses only the **latest accepted** scene
  (`cloud_free_pct >= 95`). Pixels outside the field mask are transparent; no
  inpainting or extrapolation. Fields without an accepted scene show the field
  boundary over imagery plus an explicit caption and a synthetic preview in the
  UTM raster preview expander.

## 8. Unified Final Project join, polygon governance, and biological timing/consortia

- **Final Project adapter (`core/final_project_adapter.py`):** Reads tracked
  portable snapshots under `eda/grower-intelligence-dashboard/examples/output/<grower>/`
  (`field_metrics.csv`, `weather_seasonal.csv`, `crop_history.csv`,
  `ndvi_scenes.csv`, `ndvi_year_metrics.csv`, `kpi_summary.json`) read-only and
  joins them on normalized `unit_id` inside `core/data_inspector.py` without
  extrapolating `NaN` values.
- **Polygon composition (`core/geometry_composer.py`):** Repairs geometries to
  2D `Polygon`/`MultiPolygon`, computes areas and buffers per feature in each
  feature's local UTM zone (`core/crs_governance.py`), returns `EPSG:4326`, and
  tags features with `feature_id`, `geometry_kind` (`zone` | `refuge_zone` |
  `alert_buffer`), `zone_role`, `is_estimated`, and `has_coverage`. Missing-metric
  polygons render in a dedicated gray `No coverage` trace in `mh.polygon_map`.
- **Bio-Spray Window (`bio-input-intelligence/src/bio_spray_window.py`):**
  Scores application windows (`0–100`, `OPTIMAL` | `CAUTION` | `AVOID`) from
  temperature (°C), relative humidity (%), precipitation (mm), wind (km/h), and
  solar/UV exposure (`MJ/m²`).
- **Bio-Consortium Recommender (`drone-analytics-pipeline/src/bio_consortium_recommender.py`):**
  Assigns `consortium_profile` (`stress-resilience` | `root-protection` |
  `nutrient-mobilizing` | `maintenance`), `priority` (`HIGH` | `MEDIUM` | `LOW`),
  bounded `recommended_rate_l_ha`, and an explainable `rationale` (reading VRT
  `mean_twi` / `vigor_idx` + field `cssi`), persisted into VRT `GPKG` and `CSV` exports.

