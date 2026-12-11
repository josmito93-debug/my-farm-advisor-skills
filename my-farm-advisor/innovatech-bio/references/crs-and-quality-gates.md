# CRS Governance and Quality Gates

## Coordinate reference systems

| Purpose | CRS | Rule |
| --- | --- | --- |
| Storage, GeoJSON, web maps | `EPSG:4326` | Mandatory. Non-4326 input is rejected on load. |
| Area, distance, volume, TWI, crown size | Local UTM (`EPSG:326xx` / `EPSG:327xx`) | Derived automatically from the centroid. |

UTM zone from longitude:

```text
zone = floor((lon + 180) / 6) + 1
EPSG = 32600 + zone   (northern hemisphere)
EPSG = 32700 + zone   (southern hemisphere)
```

Examples:

| Site | lon / lat | UTM |
| --- | --- | --- |
| Iroquois County, IL | −87.84 / 40.76 | `EPSG:32616` |
| Kossuth County, IA | −94.20 / 43.20 | `EPSG:32615` |
| York County, NE | −97.60 / 40.87 | `EPSG:32614` |
| Caldas, Colombia | −75.51 / 5.07 | `EPSG:32618` |
| Peruvian Andes | −78.50 / −1.50 | `EPSG:32717` |

`compute_metric_areas()` returns UTM `area_sqm`, `area_ha`, `area_acres`, and
EPSG:4326 centroid coordinates. The unit test compares a 500 m × 400 m UTM
rectangle against a known 20.0 ha area.

## Optical scene quality gate

- Threshold: `cloud_free_pct >= 95.0` (equivalently `valid_pixel_ratio >= 0.95`
  or `cloud_frac <= 0.05`).
- A scene at 94.9% is rejected; a scene at 95.0% is accepted.
- Rejected scenes are recorded in a ledger with the scene date, identifier, and
  reason. They are never interpolated, back-filled, or averaged into a metric.
- NDVI/NDRE/EVI time series, AUC, pasture biomass, and orchard Z-scores all run
  on the accepted subset only.

## Coverage badges

Every pillar reports:

```text
[COMPLETE]    domain: covered/total units (100.0%) — complete coverage
[PARTIAL]     domain: covered/total units (x%) — partial coverage — do not extrapolate as farm-wide average
[UNAVAILABLE] domain: 0/total units (0.0%) — no coverage — metric unavailable
```

Rules:

1. Coverage is computed from joined identifiers, not file presence.
2. A partial product is never presented as a grower-wide average.
3. A missing product is reported as a coverage gap, not as a low value.
4. Trial ROI is only reported for matched Treated/Control pairs; unmatched zones
   are listed, not imputed.

## Drone raster alignment

1. Read each GeoTIFF and require a valid CRS.
2. Derive the local UTM zone from the raster or boundary centroid.
3. Reproject every layer to that UTM CRS with bilinear resampling.
4. Resample to a common grid (DSM reference, optional target pixel size).
5. Optionally rasterize an EPSG:4326 field boundary into the grid mask.
6. Mask out non-finite DSM/DTM/NDVI pixels before analytics.
7. Reproject polygons back to EPSG:4326 for storage and web mapping.

## Asset governance

- Committed fixtures: `examples/fixtures/`, `< 100 KB` total.
- Synthetic GeoTIFFs for tests: generated into a temporary directory at runtime.
- Generated GeoPackage, Shapefile, ISO-XML, and rasters: gitignored under
  `examples/output/` or `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`.
- Never write inside the runtime data root from these workflows.
