# Approved Data Contract

The grower intelligence dashboard reads **only** artifacts produced by the
`data-pipeline` skill. It never downloads data, never calls external APIs, and
never writes inside the runtime tree.

## Root resolution

1. `DATA_PIPELINE_DATA_ROOT` must be set and absolute (or pass `--data-root`).
2. Pipeline root = `${DATA_PIPELINE_DATA_ROOT}/data-pipeline` when that
   directory exists, otherwise `${DATA_PIPELINE_DATA_ROOT}`.
3. Grower root = `<pipeline_root>/growers/<grower_slug>`.
4. Farm root = `<grower_root>/farms/<farm_slug>`.

## Inputs used

| Product | Relative path | Format / units | Notes |
| --- | --- | --- | --- |
| Grower metadata | `growers/<grower>/grower.json` | JSON | Optional display metadata |
| Farm metadata | `growers/<grower>/farms/<farm>/farm.json` | JSON | `display_name`, `state`, `farm_slug` |
| Field boundaries | `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson` | GeoJSON, EPSG:4326 | Real OSM polygons; one feature per field |
| Field inventory | `growers/<grower>/farms/<farm>/manifests/field-inventory.csv` | CSV | `field_id`, `field_slug` |
| Field metadata | `.../fields/<field>/field.json` | JSON | Optional display name |
| Daily weather | `.../derived/tables/<farm>_weather_<start>_<end>.csv` | CSV | One row per field-day; see columns below |
| CDL composition | `.../derived/tables/<farm>_cdl_2019_2023_full_composition.csv` | CSV | `field_id`, `year`, `crop_code`, `crop_name`, `pixel_count`, `pct`, `crop_source` |
| CDL by year (fallback) | `.../derived/tables/<farm>_<year>_cdl.csv` | CSV | Used only when the full composition table is absent |
| Rotation summary | `.../derived/tables/<farm>_crop_rotation.csv` | CSV | `rotation_sequence`, `predicted_next_crop`, etc. |
| SSURGO summary | `.../derived/tables/<farm>_ssurgo_summary.csv` | CSV | Partial coverage; see below |
| Sentinel NDVI scenes | `.../fields/<field>/satellite/sentinel/<year>/sentinel_<YYYYMMDD>/sentinel_<YYYYMMDD>_ndvi.tif` | GeoTIFF, EPSG:4326, float −1…1 | One raster per acquisition |
| NDVI summary marker | `.../fields/<field>/derived/summaries/ndvi_yearly_summary.json` | JSON | Presence gates raster processing |
| Admin context | `shared/geoadmin/l1_states/`, `shared/geoadmin/l2_counties/` | Parquet / metadata | Optional locator context; not required by the app |

## Weather columns

| Column | Meaning | Units |
| --- | --- | --- |
| `field_id` | Field identifier | text |
| `lat`, `lon` | Sampling point | degrees |
| `date` | Calendar date | ISO date |
| `T2M` | Mean air temperature at 2 m | °C |
| `T2M_MAX` | Maximum air temperature at 2 m | °C |
| `T2M_MIN` | Minimum air temperature at 2 m | °C |
| `PRECTOTCORR` | Bias-corrected precipitation | mm/day |
| `ALLSKY_SFC_SW_DWN` | All-sky shortwave downward irradiance | MJ/m²/day |
| `RH2M` | Relative humidity at 2 m | % |
| `WS10M` | Wind speed at 10 m | m/s |

## SSURGO summary columns

| Column | Meaning | Units |
| --- | --- | --- |
| `field_id` | Field identifier | text |
| `avg_om_pct` | Area-weighted organic matter | % |
| `avg_ph` | Area-weighted pH | pH |
| `total_aws_inches` | Available water storage | inches |
| `avg_cec` | Cation exchange capacity | meq/100 g |
| `avg_clay_pct`, `avg_sand_pct` | Texture | % |
| `dominant_soil` | Dominant map-unit component | text |
| `drainage_class` | SSURGO drainage class | text |
| `erosion_risk` | Pipeline erosion-risk class | text |

## Coverage in the seeded runtime

| Grower | Fields | Soil summaries | Sentinel NDVI | CDL years | Weather years |
| --- | ---: | ---: | ---: | --- | --- |
| `il-grower` | 10 | 3 | 3 | 2019–2023 | 2021–2025 |
| `ia-grower` | 10 | 3 | 3 | 2019–2023 | 2021–2025 |
| `ne-grower` | 10 | 0 | 0 | 2019–2023 | 2021–2025 |

The app and the builder must display this coverage explicitly. A soil or NDVI
metric computed on 3 of 10 fields is **not** a grower-wide average.

## Identifier normalization

Boundary, weather, CDL, soil, and rotation tables use different identifier
styles (`OSM_123`, `osm-123`, `osm-123`). All joins normalize to lowercase with
underscores replaced by hyphens: `OSM_123` → `osm-123`.

## No writes to the runtime

The builder writes only to `--output-dir`. The app reads only. No workflow in
this folder may modify `${DATA_PIPELINE_DATA_ROOT}`.
