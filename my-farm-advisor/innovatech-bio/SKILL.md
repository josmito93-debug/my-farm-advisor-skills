---
name: innovatech-bio
description: >
  InnovaTech Bio commercial digital intelligence suite for microbial biofertilizers
  and biological inoculants across four pillars: (1) Biofertilizer Trial & ROI
  Intelligence, (2) Livestock & Pasture Management (Potreros), (3) Tree & Orchard
  Early-Warning Alert System, and (4) Drone Imagery & High-Resolution VRT Prescriptions.
license: Apache-2.0
metadata:
  author: Jose Figueroa / Boreal Bytes
  version: "1.0.0"
  skill-author: Jose Figueroa / Boreal Bytes
  skill-version: "1.0.0"
---

# InnovaTech Bio Digital Intelligence Suite

Use this nested sub-skill when working on **InnovaTech Bio** (`https://www.innovatechbio.com`) precision agriculture and biological input workflows across row crops, Andean/horticultural crops, pastures, perennial orchards, and drone VRT prescriptions.

## Start Here

- Read [README.md](README.md) for architecture, runtime contract, and Streamlit launch commands.
- Read [INDEX.md](INDEX.md) to route into the four operational pillars.
- Read [AGENTS.md](AGENTS.md) for strict CRS (`EPSG:4326` storage vs. local UTM metrics), `>=95%` cloud-free optical scene gates, and explicit coverage badge rules.

## Four Operational Pillars

1. **[Biofertilizer Trial & ROI Intelligence](bio-input-intelligence/GUIDE.md)** — `yield_comparison.json` connector, Treated vs. Control `NDVI`/`NDRE`/`EVI` AUC, synthetic NPK offset %, yield stability under stress, and net margin (`USD/ha`).
2. **[Livestock & Pasture Management](pasture-livestock-monitor/GUIDE.md)** — Rotational grazing paddocks (`potreros`) across *Brachiaria*, *Panicum*, *Cynodon*, and *Lolium*, forage dry matter (`kg DM/ha`), recovery days, and `UGG/ha` stocking alerts.
3. **[Tree & Orchard Early-Warning Alerts](tree-orchard-alerts/GUIDE.md)** — Sub-parcel and individual crown `NDVI`/`NDRE`/`NDMI`/`NDWI` Z-score dip detection and georeferenced `LOW`/`WATCH`/`CRITICAL` alert pins.
4. **[Drone Imagery & VRT Prescription Pipeline](drone-analytics-pipeline/GUIDE.md)** — `CHM = DSM - DTM`, stand/gap detection, Topographic Wetness Index (`TWI`), K-means zones (`k=3..5`), and `GeoPackage`/`Shapefile`/`ISO-XML` prescriptions.
