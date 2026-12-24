# Approved Data Contract

This workflow reads **only** artifacts produced by the `data-pipeline` skill and
its children. It never downloads data, never calls external APIs, and never
writes inside the runtime tree.

## Root resolution

1. `DATA_PIPELINE_DATA_ROOT` must be set and absolute.
2. Pipeline root = `${DATA_PIPELINE_DATA_ROOT}/data-pipeline` when that
   directory exists, otherwise `${DATA_PIPELINE_DATA_ROOT}`.
3. Field root =
   `<pipeline_root>/growers/<grower_slug>/farms/<farm_slug>/fields/<field_slug>`.

## Inputs

| Artifact | Relative path | Format / units | Notes |
| --- | --- | --- | --- |
| Sentinel NDVI scene | `satellite/sentinel/<year>/sentinel_<YYYYMMDD>/sentinel_<YYYYMMDD>_ndvi.tif` | GeoTIFF, EPSG:4326, float, values −1…1, nodata NaN | One raster per acquisition |
| Field boundary | `boundary/field_boundary.geojson` | GeoJSON, EPSG:4326 | Polygon or MultiPolygon |
| Daily weather | `weather/daily_weather.csv` | CSV | One row per day |
| CDL crop-year | `../../derived/tables/<farm>_<year>_cdl.csv` | CSV | Farm-level table, filter by `field_id` |
| NDVI yearly composite | `derived/features/ndvi_year_<year>_composite.tif` | GeoTIFF | Optional visual/context reference only |

## Weather columns used

| Column | Meaning | Unit |
| --- | --- | --- |
| `date` | Calendar date | ISO `YYYY-MM-DD` |
| `T2M` | Daily mean air temperature at 2 m | °C |
| `T2M_MAX` | Daily maximum air temperature | °C |
| `T2M_MIN` | Daily minimum air temperature | °C |
| `PRECTOTCORR` | Corrected total precipitation | mm/day |

Additional columns (`ALLSKY_SFC_SW_DWN`, `RH2M`, `WS10M`) are preserved in the
input but not plotted.

## CDL columns used

| Column | Meaning |
| --- | --- |
| `field_id` | Field identifier (matches `field-slug` with `osm-` prefix) |
| `year` | Crop year |
| `crop_name` | Dominant CDL class name |
| `pct` | Share of field pixels in that class |
| `crop_source` | Provenance marker (`cdl`) |

The crop-year label is the row with the largest `pct` for the requested
`field_id` and `year`. If no table exists for that year, the label is
`Unclassified / CDL not available`.

## Missing-data handling

- Raster nodata and non-finite pixels are removed before computing statistics.
- Values outside `[-1, 1]` are discarded as non-physical.
- A scene whose valid-pixel count is below 35% of the best-covered scene in the
  same year is marked `low_coverage`, plotted as an open marker, and excluded
  from trend, peak, and NDVI event detection.
- Weather days are not imputed. Precipitation sums treat missing values as 0
  but the count of missing values is reported in the summary JSON.
- Years are only rendered when both Sentinel NDVI and weather exist.

## Provenance

Every run writes `field_season_summary_<grower>_<field>.json` containing:

- generation timestamp (UTC) and script version/hash
- resolved pipeline root and field root
- SHA-256 of every input file actually read
- the exact event thresholds used
- per-year metrics and generated callouts
