---
name: pasture-livestock-monitor
description: Track rotational grazing paddocks (potreros) across Brachiaria, Panicum, Cynodon, and Lolium using Sentinel-2 NDVI/EVI/NDMI and weather to estimate forage dry matter (kg DM/ha), post-grazing recovery rate, and UGG/ha stocking rate alerts.
version: 1.0.0
author: Jose Figueroa / Boreal Bytes
tags: [innovatech-bio, pasture, potreros, ugg-ha, livestock, ndmi, brachiaria]
---

# Workflow: pasture-livestock-monitor

## Overview

Monitors rotational grazing paddocks (`potreros`) using cloud-screened (`>=95%`) Sentinel-2 `NDVI`, `EVI`, and `NDMI` time series plus daily `GDD` and rainfall. Estimates total and grazeable forage dry matter (`kg DM/ha`), post-grazing recovery rate (`kg DM/ha/day`), recovery days to entry threshold, and carrying capacity (`UGG/ha`, where `1 UGG = 450 kg LW = 13.5 kg DM/day`), comparing paddocks treated with InnovaTech Bio inoculants against untreated paddocks.

## Modules

- [`src/pasture_metrics.py`](src/pasture_metrics.py) — Species-calibrated forage biomass model, post-grazing recovery slope, `UGG/ha` stocking alerts (`OVERGRAZED`, `RECOVERING`, `READY_FOR_ROTATION`), and treated vs. untreated paddock comparison.
