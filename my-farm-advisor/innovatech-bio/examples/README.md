# InnovaTech Bio Examples and Fixtures

Committed fixtures are deterministic, lightweight (`< 100 KB` total), and cover
all four pillars so the suite runs without runtime data:

| File | Pillar | Contents |
| --- | --- | --- |
| [`fixtures/yield_comparison_sample.json`](fixtures/yield_comparison_sample.json) | 1 | Multi-system trial with corn and Andean potato zones, NPK protocol, and BACI field block |
| [`fixtures/trial_zones_sample.geojson`](fixtures/trial_zones_sample.geojson) | 1 | `EPSG:4326` Treated/Control trial polygons |
| [`fixtures/pasture_paddocks_sample.geojson`](fixtures/pasture_paddocks_sample.geojson) | 2 | Six `potreros` across *Brachiaria*, *Panicum*, *Cynodon*, and *Lolium* |
| [`fixtures/pasture_timeseries_sample.csv`](fixtures/pasture_timeseries_sample.csv) | 2 | NDVI/EVI/NDMI, cloud cover, GDD, and rainfall |
| [`fixtures/pasture_heat_forecast_sample.csv`](fixtures/pasture_heat_forecast_sample.csv) | 2 | 7-day heat-wave forecast that crosses THI 72, 79, and 89 |
| [`fixtures/orchard_blocks_sample.geojson`](fixtures/orchard_blocks_sample.geojson) | 3 | Avocado/citrus/coffee blocks and tree crowns |
| [`fixtures/orchard_timeseries_sample.csv`](fixtures/orchard_timeseries_sample.csv) | 3 | NDVI/NDRE/NDWI/NDMI and canopy cover for early-warning detection |

## Regenerate fixtures

```bash
PY="${DATA_PIPELINE_DATA_ROOT:-$HOME/my-farm-advisor-runtime}/data-pipeline/.venv/bin/python"
"${PY}" my-farm-advisor/innovatech-bio/core/fixture_factory.py
```

The same module generates temporary synthetic GeoTIFFs (RGB, DSM, DTM, NDVI,
NDRE, GNDVI) for drone tests. Those rasters are never committed.

## Generated outputs

`examples/output/` is fully gitignored. GeoPackage, Shapefile, ISO-XML, raster,
CSV, and JSON products are regenerated on demand; commit only lightweight
fixtures and documentation.

```bash
"${PY}" my-farm-advisor/innovatech-bio/drone-analytics-pipeline/src/run_vrt_demo.py \
  --output-dir my-farm-advisor/innovatech-bio/examples/output/vrt_demo
```
