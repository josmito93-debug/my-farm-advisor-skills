---
name: tree-orchard-alerts
description: Sub-parcel and individual tree-crown early-warning alert system using NDVI, NDRE, NDWI, and NDMI Z-score anomaly and sudden-dip detection to emit georeferenced LOW, WATCH, and CRITICAL pins.
version: 1.0.0
author: Jose Figueroa / Boreal Bytes
tags: [innovatech-bio, orchard, tree-crowns, z-score, ndre, early-warning]
---

# Workflow: tree-orchard-alerts

## Overview

Monitors perennial tree crops, orchards, and agroforestry blocks at sub-parcel or individual crown level. Screens optical scenes at `>=95%` cloud-free pixels, computes rolling baseline Z-scores and sudden drops in `NDRE`, `NDVI`, `NDWI`, `NDMI`, and canopy cover, and exports georeferenced `LOW`, `WATCH`, and `CRITICAL` alert pins with biological intervention recommendations.
