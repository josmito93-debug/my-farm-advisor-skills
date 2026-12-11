---
name: bio-input-intelligence
description: Connect yield-eval (yield_comparison.json) outputs with spatial field/zone boundaries (GeoPackage/GeoJSON), compare Treated vs. Control NDVI/NDRE/EVI AUC and yield stability, and compute Bio-Input ROI and synthetic NPK fertilizer offsets in USD/ha.
version: 1.0.0
author: Jose Figueroa / Boreal Bytes
tags: [innovatech-bio, biofertilizer, roi, yield-eval, ndre, npk-offset]
---

# Workflow: bio-input-intelligence

## Overview

Connects `yield_comparison.json` trial outputs to spatial boundaries (`GeoJSON` or `GeoPackage`), screens optical satellite scenes at `>= 95.0%` cloud-free pixels, computes seasonal `NDVI`, `NDRE`, and `EVI` Area Under the Curve (AUC), and runs the **Bio-Input ROI & Synthetic Fertilizer Offset Calculator** across row crops, Andean/horticultural crops (potato, garlic, vegetables), and perennial/tropical systems.

## Modules

- [`src/yield_eval.py`](src/yield_eval.py) — Loader, schema validator, `>=95%` cloud gate, trapezoidal AUC computation, and spatial join to `EPSG:4326` boundaries with local UTM metric area calculation.
- [`src/roi_calculator.py`](src/roi_calculator.py) — Synthetic NPK offset %, fertilizer cost savings (`USD/ha`), yield stability under heat/drought stress, net margin delta (`USD/ha`), and ROI %.
