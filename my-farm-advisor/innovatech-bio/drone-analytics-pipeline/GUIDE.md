---
name: drone-analytics-pipeline
description: Ingest high-resolution RGB/multispectral drone orthomosaics and DSM/DTM elevation models, compute Canopy Height Models (CHM), stand gaps, and Topographic Wetness Index (TWI), cluster K-means management zones (k=3..5), and export GeoPackage, Shapefile, and ISO-XML VRT prescriptions.
version: 1.0.0
author: Jose Figueroa / Boreal Bytes
tags: [innovatech-bio, drone, chm, twi, kmeans, vrt, isoxml]
---

# Workflow: drone-analytics-pipeline

## Overview

Processes high-resolution RGB and multispectral drone rasters (`GeoTIFF`) alongside `DSM`/`DTM` terrain models in local UTM projection to derive Canopy Height Models (`CHM = DSM - DTM`), stand-count/gap fractions, Topographic Wetness Index (`TWI`), and $k \in \{3, 4, 5\}$ K-means management zones, exporting Variable-Rate Application (`VRT`) prescriptions in `GeoPackage`, `Shapefile`, and `ISO-XML` (`TASKDATA.XML`) formats.
