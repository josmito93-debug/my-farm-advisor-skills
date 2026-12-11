---
name: drone-analytics-pipeline
description: Ingest high-resolution RGB/multispectral drone orthomosaics and DSM/DTM elevation models, compute Canopy Height Models (CHM), stand gaps, and Topographic Wetness Index (TWI), cluster K-means management zones (k=3..5), and export GeoPackage, Shapefile, and ISO-XML VRT prescriptions.
version: 1.0.0
author: Jose Figueroa / Boreal Bytes
tags: [innovatech-bio, drone, chm, twi, kmeans, vrt, isoxml]
---

# Workflow: drone-analytics-pipeline

## Overview

Processes high-resolution RGB and multispectral drone rasters (`GeoTIFF`)
alongside `DSM`/`DTM` terrain models in local UTM projection to derive:

1. `CHM = DSM − DTM` canopy height,
2. stand counts and canopy gap fraction,
3. slope and Topographic Wetness Index (`TWI`),
4. `k ∈ {3, 4, 5}` K-means management zones,
5. Variable-Rate Application (VRT) prescriptions.

## Modules

| Module | Role |
| --- | --- |
| [`src/drone_ingest.py`](src/drone_ingest.py) | CRS validation, UTM reprojection, common grid, boundary mask |
| [`src/micro_topography.py`](src/micro_topography.py) | CHM, slope, D8 flow accumulation, TWI, stand/gap detection |
| [`src/vrt_prescription.py`](src/vrt_prescription.py) | K-means zones, rate assignment, GPKG/SHP/ISO-XML export |
| [`src/run_vrt_demo.py`](src/run_vrt_demo.py) | End-to-end demo on synthetic rasters |

## Run the demo

```bash
PY="${DATA_PIPELINE_DATA_ROOT:-$HOME/my-farm-advisor-runtime}/data-pipeline/.venv/bin/python"
"${PY}" my-farm-advisor/innovatech-bio/drone-analytics-pipeline/src/run_vrt_demo.py \
  --output-dir my-farm-advisor/innovatech-bio/examples/output/vrt_demo \
  --k 3
```

## Inputs

| Layer | Units | Notes |
| --- | --- | --- |
| `rgb_ortho.tif` | 8-bit | RGB orthomosaic |
| `multispectral_ndvi.tif` | −1…1 | NDVI |
| `multispectral_ndre.tif` | −1…1 | NDRE |
| `multispectral_gndvi.tif` | −1…1 | GNDVI |
| `dsm.tif` | m | Surface model |
| `dtm.tif` | m | Terrain model |
| Boundary | `EPSG:4326` | Optional field mask |

## Outputs

| File | Format | Notes |
| --- | --- | --- |
| `vrt_prescription.gpkg` | GeoPackage | Layer `vrt_zones`, `EPSG:4326` |
| `vrt_prescription.shp` | Shapefile | 10-character field names |
| `TASKDATA.XML` | ISO 11783-10 | Task, product, and per-zone rate payload |
| `vrt_zones_summary.csv` | CSV | Lightweight review copy |
| `vrt_prescription.json` | JSON | Metrics and parameters |

## Rules

- All analytics run in local UTM; only storage/web layers are `EPSG:4326`.
- Lowest-vigor zone receives the highest biological rate (default 10–25 L/ha).
- ISO-XML carries the task and rate payload; geometry is exchanged via the
  companion GeoPackage/Shapefile because full ISO 11783-10 polygon encoding uses
  a separate binary format.
- Synthetic demo rasters are test fixtures; operational use requires real flight data.
