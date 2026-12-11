# InnovaTech Bio Intelligence Suite Index

Route requests into the appropriate pillar or shared governance module:

- [Core CRS & Quality Gate Governance](AGENTS.md) - `EPSG:4326` storage, automatic local UTM projection, `>=95%` cloud-free gate, and coverage badges
- [Pillar 1: Biofertilizer Trial & ROI Intelligence](bio-input-intelligence/GUIDE.md) - `yield_comparison.json` + spatial boundary join, `NDVI`/`NDRE`/`EVI` AUC, NPK offset %, and net margin (`USD/ha`)
- [Pillar 2: Livestock & Pasture Management (`Potreros`)](pasture-livestock-monitor/GUIDE.md) - forage dry matter (`kg DM/ha`), recovery rate, `UGG/ha` carrying capacity, and treated vs. untreated paddock comparisons
- [Pillar 3: Tree & Orchard Early-Warning Alert System](tree-orchard-alerts/GUIDE.md) - Z-score anomaly & sudden dip detection (`NDVI`, `NDRE`, `NDWI`, `NDMI`) with georeferenced `LOW`/`WATCH`/`CRITICAL` pins
- [Pillar 4: Drone Imagery & VRT Prescription Pipeline](drone-analytics-pipeline/GUIDE.md) - `CHM = DSM - DTM`, stand-count/gap detection, `TWI`, K-means (`k=3..5`) management zones, and `GeoPackage`/`Shapefile`/`ISO-XML` exports
