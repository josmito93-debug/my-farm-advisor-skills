"""Deterministic lightweight fixture factory for InnovaTech Bio.

Generates:
1. Committed vector/tabular fixtures under examples/fixtures/ (< 100 KB total):
   - yield_comparison_sample.json (supports row crops, Andean potato, and tropical systems + BACI compatibility)
   - trial_zones_sample.geojson
   - pasture_paddocks_sample.geojson
   - pasture_timeseries_sample.csv
   - orchard_blocks_sample.geojson
   - orchard_timeseries_sample.csv
2. On-the-fly temporary synthetic drone GeoTIFFs (RGB, DSM, DTM, NDVI, NDRE, GNDVI)
   for unit tests and offline previews without committing binary rasters.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


FIXTURES_DIR = Path(__file__).resolve().parent.parent / "examples" / "fixtures"


def _rect_polygon(lon0: float, lat0: float, dlon: float, dlat: float) -> dict[str, Any]:
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [round(lon0, 6), round(lat0, 6)],
                [round(lon0 + dlon, 6), round(lat0, 6)],
                [round(lon0 + dlon, 6), round(lat0 + dlat, 6)],
                [round(lon0, 6), round(lat0 + dlat, 6)],
                [round(lon0, 6), round(lat0, 6)],
            ]
        ],
    }


def build_yield_comparison_payload() -> dict[str, Any]:
    """Build a multi-system yield_comparison.json compatible with both zone-level ROI and BACI field summaries."""
    return {
        "schema_version": "1.0.0",
        "trial_id": "ITB-2025-MULTI-001",
        "created_utc": "2026-12-11T00:00:00Z",
        "utc_code": "ITB-BIO-EVAL",
        "grower_slug": "il-grower",
        "farm_slug": "prairie-ridge-farm",
        "field_id": "osm-1499317764",
        "crop": "corn",
        "system": "row_crop",
        "season_year": 2025,
        "stay_green_threshold": 0.45,
        "max_cloud_frac": 0.05,
        "cloud_rows_dropped": 1,
        "protocol": {
            "product_name": "InnovaTech Bio RhizoMax + NitroFix Consortium",
            "application_type": "seed_inoculant_plus_foliar_biostimulant",
            "bio_input_cost_usd_ha": 45.0,
            "baseline_npk_kg_ha": {"N": 180.0, "P2O5": 70.0, "K2O": 90.0},
            "treated_npk_kg_ha": {"N": 135.0, "P2O5": 52.5, "K2O": 75.0},
            "fertilizer_unit_cost_usd_kg": {"N": 1.20, "P2O5": 1.35, "K2O": 0.85},
            "crop_price_usd_ton": 210.0,
        },
        "stress_context": {
            "heat_stress_days_gte_32c": 24,
            "max_dry_spell_days": 16,
            "seasonal_precip_mm": 468.0,
        },
        "zones": [
            {
                "zone_id": "Z-TREATED-01",
                "field_id": "osm-1499317764",
                "treatment": "treated",
                "replicate": 1,
                "crop": "corn",
                "system": "row_crop",
                "area_ha": 12.4,
                "yield_ton_ha": 12.90,
                "yield_cv_pct": 5.8,
                "seasonal_indices": [
                    {"date": "2025-05-15", "doy": 135, "ndvi": 0.43, "ndre": 0.29, "evi": 0.36, "cloud_free_pct": 98.5},
                    {"date": "2025-06-18", "doy": 169, "ndvi": 0.74, "ndre": 0.53, "evi": 0.63, "cloud_free_pct": 97.2},
                    {"date": "2025-07-02", "doy": 183, "ndvi": 0.61, "ndre": 0.44, "evi": 0.51, "cloud_free_pct": 88.0},
                    {"date": "2025-07-22", "doy": 203, "ndvi": 0.87, "ndre": 0.66, "evi": 0.76, "cloud_free_pct": 99.1},
                    {"date": "2025-08-25", "doy": 237, "ndvi": 0.78, "ndre": 0.58, "evi": 0.67, "cloud_free_pct": 96.4},
                ],
            },
            {
                "zone_id": "Z-CONTROL-01",
                "field_id": "osm-1499317764",
                "treatment": "control",
                "replicate": 1,
                "crop": "corn",
                "system": "row_crop",
                "area_ha": 12.1,
                "yield_ton_ha": 11.65,
                "yield_cv_pct": 11.2,
                "seasonal_indices": [
                    {"date": "2025-05-15", "doy": 135, "ndvi": 0.40, "ndre": 0.26, "evi": 0.33, "cloud_free_pct": 98.5},
                    {"date": "2025-06-18", "doy": 169, "ndvi": 0.68, "ndre": 0.46, "evi": 0.57, "cloud_free_pct": 97.2},
                    {"date": "2025-07-02", "doy": 183, "ndvi": 0.55, "ndre": 0.39, "evi": 0.45, "cloud_free_pct": 88.0},
                    {"date": "2025-07-22", "doy": 203, "ndvi": 0.79, "ndre": 0.55, "evi": 0.66, "cloud_free_pct": 99.1},
                    {"date": "2025-08-25", "doy": 237, "ndvi": 0.66, "ndre": 0.45, "evi": 0.54, "cloud_free_pct": 96.4},
                ],
            },
            {
                "zone_id": "Z-TREATED-02",
                "field_id": "osm-1525396389",
                "treatment": "treated",
                "replicate": 2,
                "crop": "potato",
                "system": "andean_horticultural",
                "area_ha": 8.5,
                "yield_ton_ha": 34.80,
                "yield_cv_pct": 6.4,
                "seasonal_indices": [
                    {"date": "2025-05-15", "doy": 135, "ndvi": 0.46, "ndre": 0.32, "evi": 0.39, "cloud_free_pct": 97.8},
                    {"date": "2025-06-18", "doy": 169, "ndvi": 0.79, "ndre": 0.59, "evi": 0.69, "cloud_free_pct": 98.0},
                    {"date": "2025-07-22", "doy": 203, "ndvi": 0.85, "ndre": 0.65, "evi": 0.75, "cloud_free_pct": 99.0},
                    {"date": "2025-08-25", "doy": 237, "ndvi": 0.74, "ndre": 0.54, "evi": 0.63, "cloud_free_pct": 95.8},
                ],
            },
            {
                "zone_id": "Z-CONTROL-02",
                "field_id": "osm-1525396389",
                "treatment": "control",
                "replicate": 2,
                "crop": "potato",
                "system": "andean_horticultural",
                "area_ha": 8.3,
                "yield_ton_ha": 31.20,
                "yield_cv_pct": 12.1,
                "seasonal_indices": [
                    {"date": "2025-05-15", "doy": 135, "ndvi": 0.42, "ndre": 0.28, "evi": 0.35, "cloud_free_pct": 97.8},
                    {"date": "2025-06-18", "doy": 169, "ndvi": 0.71, "ndre": 0.50, "evi": 0.60, "cloud_free_pct": 98.0},
                    {"date": "2025-07-22", "doy": 203, "ndvi": 0.76, "ndre": 0.54, "evi": 0.64, "cloud_free_pct": 99.0},
                    {"date": "2025-08-25", "doy": 237, "ndvi": 0.62, "ndre": 0.43, "evi": 0.51, "cloud_free_pct": 95.8},
                ],
            },
        ],
        "fields": [
            {
                "field_id": "osm-1499317764",
                "crop": "corn",
                "post_yield_source": "harvest_anchors",
                "n_baseline_seasons": 3,
                "baseline_yield_kg_ha": 11200.0,
                "baseline_rainfall_mm": 510.0,
                "post_rainfall_mm": 468.0,
                "post_treated_yield_kg_ha": 12900.0,
                "post_control_yield_kg_ha": 11650.0,
                "delta_yield_kg_ha": 1250.0,
                "delta_yield_pct": 10.73,
                "wue_post_kg_mm": 27.56,
                "wue_control_kg_mm": 24.89,
                "delta_wue_kg_mm": 2.67,
                "nue_post_kg_kg": 95.56,
                "nue_baseline_kg_kg": 64.72,
                "delta_nue_kg_kg": 30.84,
            }
        ],
    }


def build_trial_zones_geojson() -> dict[str, Any]:
    """Build EPSG:4326 GeoJSON polygons for the 4 trial zones."""
    base_lon, base_lat = -87.845, 40.762
    zones = [
        ("Z-TREATED-01", "osm-1499317764", "treated", 1, "corn", "row_crop", 0.0, 0.0),
        ("Z-CONTROL-01", "osm-1499317764", "control", 1, "corn", "row_crop", 0.0042, 0.0),
        ("Z-TREATED-02", "osm-1525396389", "treated", 2, "potato", "andean_horticultural", 0.0, 0.0038),
        ("Z-CONTROL-02", "osm-1525396389", "control", 2, "potato", "andean_horticultural", 0.0042, 0.0038),
    ]
    features = []
    for zid, fid, trt, rep, crop, sys_name, ox, oy in zones:
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "zone_id": zid,
                    "field_id": fid,
                    "treatment": trt,
                    "replicate": rep,
                    "crop": crop,
                    "system": sys_name,
                },
                "geometry": _rect_polygon(base_lon + ox, base_lat + oy, 0.0038, 0.0032),
            }
        )
    return {
        "type": "FeatureCollection",
        "name": "trial_zones_sample",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "features": features,
    }


def build_pasture_paddocks_geojson() -> dict[str, Any]:
    """Build EPSG:4326 GeoJSON rotational grazing paddocks (potreros) across tropical and temperate species."""
    base_lon, base_lat = -75.512, 5.068  # Tropical Andean/foothill pasture coordinates
    specs = [
        # pid, name, treatment, species, residual, entry, herd_ugg, exit_date, shade, twi_p95, lst_c, chm, ox, oy
        ("PAD-01", "Potrero La Vega 1", "innovatech_inoculated", "Brachiaria brizantha", 1400.0, 2600.0, 22.0, "2025-07-02", 38.0, 10.8, 31.2, True, 0.0, 0.0),
        ("PAD-02", "Potrero La Vega 2", "untreated", "Brachiaria brizantha", 1400.0, 2600.0, 24.0, "2025-07-02", 8.0, 7.1, 36.4, True, 0.0032, 0.0),
        ("PAD-03", "Potrero El Roble 3", "innovatech_inoculated", "Panicum maximum", 1500.0, 2800.0, 18.0, "2025-07-12", 45.0, 11.2, 30.6, True, 0.0064, 0.0),
        ("PAD-04", "Potrero El Roble 4", "untreated", "Panicum maximum", 1500.0, 2800.0, 32.0, "2025-07-18", 4.0, 6.2, None, True, 0.0, 0.0030),
        ("PAD-05", "Potrero San Jose 5", "innovatech_inoculated", "Cynodon nlemfuensis", 1200.0, 2400.0, 16.0, "2025-07-05", 34.0, 10.2, 32.0, False, 0.0032, 0.0030),
        ("PAD-06", "Potrero Alto 6", "innovatech_inoculated", "Lolium perenne", 1300.0, 2500.0, 15.0, "2025-07-10", 15.0, 8.1, None, False, 0.0064, 0.0030),
    ]
    features = []
    for pid, name, trt, species, res_dm, entry_dm, herd_ugg, exit_dt, shade, twi_p95, lst_c, chm, ox, oy in specs:
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "paddock_id": pid,
                    "paddock_name": name,
                    "treatment": trt,
                    "forage_species": species,
                    "target_residual_dm_kg_ha": res_dm,
                    "entry_threshold_dm_kg_ha": entry_dm,
                    "current_herd_ugg": herd_ugg,
                    "target_occupation_days": 4,
                    "last_grazing_exit_date": exit_dt,
                    "shade_pct": shade,
                    "twi_p95": twi_p95,
                    "lst_c": lst_c,
                    "chm_available": chm,
                    "forecast_temp_c": 28.0,
                    "forecast_rh_pct": 55.0,
                },
                "geometry": _rect_polygon(base_lon + ox, base_lat + oy, 0.0028, 0.0026),
            }
        )
    return {
        "type": "FeatureCollection",
        "name": "pasture_paddocks_sample",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "features": features,
    }


def build_heat_forecast_df() -> pd.DataFrame:
    """Build a 7-day heat-wave forecast where THI crosses 72, 79, and 89."""
    rows = [
        ("2025-08-02", 24.0, 50.0),
        ("2025-08-03", 28.0, 55.0),
        ("2025-08-04", 30.0, 60.0),
        ("2025-08-05", 33.0, 65.0),
        ("2025-08-06", 35.0, 72.0),
        ("2025-08-07", 36.0, 60.0),
        ("2025-08-08", 31.0, 50.0),
    ]
    return pd.DataFrame(rows, columns=["date", "forecast_temp_c", "forecast_rh_pct"])


def build_pasture_timeseries_df() -> pd.DataFrame:
    """Build Sentinel-2 NDVI/EVI/NDMI + weather time series for the 6 rotational paddocks."""
    dates = ["2025-07-05", "2025-07-15", "2025-07-20", "2025-07-25", "2025-08-04"]
    cloud_pct = [98.2, 97.6, 89.4, 99.1, 98.5]  # 2025-07-20 will be rejected by >=95% gate
    profiles = {
        # Rapid post-grazing recovery on inoculated Brachiaria -> READY_FOR_ROTATION
        "PAD-01": [(0.48, 0.34, 0.16), (0.61, 0.47, 0.24), (0.65, 0.50, 0.25), (0.71, 0.57, 0.31), (0.77, 0.64, 0.36)],
        # Slower recovery on untreated Brachiaria -> RECOVERING
        "PAD-02": [(0.46, 0.32, 0.14), (0.52, 0.38, 0.17), (0.55, 0.40, 0.18), (0.57, 0.43, 0.20), (0.61, 0.46, 0.22)],
        # Inoculated Panicum recovering well -> READY_FOR_ROTATION
        "PAD-03": [(0.54, 0.40, 0.20), (0.51, 0.37, 0.18), (0.58, 0.44, 0.22), (0.66, 0.52, 0.28), (0.75, 0.62, 0.35)],
        # Overgrazed untreated Panicum with low biomass & moisture -> OVERGRAZED
        "PAD-04": [(0.52, 0.39, 0.18), (0.48, 0.34, 0.14), (0.41, 0.27, 0.08), (0.35, 0.22, 0.03), (0.33, 0.20, 0.02)],
        # Inoculated Stargrass -> READY_FOR_ROTATION
        "PAD-05": [(0.49, 0.36, 0.18), (0.60, 0.46, 0.24), (0.64, 0.50, 0.26), (0.69, 0.55, 0.30), (0.74, 0.60, 0.34)],
        # Inoculated Ryegrass mid-recovery -> RECOVERING (total_dm ~ 2368 < entry 2500)
        "PAD-06": [(0.50, 0.37, 0.19), (0.47, 0.34, 0.17), (0.52, 0.39, 0.20), (0.56, 0.42, 0.22), (0.60, 0.45, 0.26)],
    }
    gdds = [14.2, 15.1, 14.8, 15.6, 15.0]
    precips = [18.0, 12.5, 4.0, 22.0, 16.0]
    rows: list[dict[str, Any]] = []
    for pid, series in profiles.items():
        for idx, dt in enumerate(dates):
            ndvi, evi, ndmi = series[idx]
            rows.append(
                {
                    "paddock_id": pid,
                    "date": dt,
                    "ndvi": ndvi,
                    "evi": evi,
                    "ndmi": ndmi,
                    "cloud_free_pct": cloud_pct[idx],
                    "gdd_daily": gdds[idx],
                    "precip_mm": precips[idx],
                }
            )
    return pd.DataFrame(rows)


def build_orchard_blocks_geojson() -> dict[str, Any]:
    """Build EPSG:4326 GeoJSON orchard blocks and tree-crown units."""
    base_lon, base_lat = -75.620, 4.815
    units = [
        ("ORCH-BLK-01", "block", "Hass Avocado", 2019, "innovatech_bio_consortium", 0.0, 0.0, 0.0022, 0.0020),
        ("ORCH-BLK-02", "block", "Hass Avocado", 2019, "untreated_control", 0.0025, 0.0, 0.0022, 0.0020),
        ("ORCH-CRN-101", "tree_crown", "Hass Avocado", 2019, "innovatech_bio_consortium", 0.0004, 0.0024, 0.0005, 0.0005),
        ("ORCH-CRN-102", "tree_crown", "Hass Avocado", 2019, "untreated_control", 0.0012, 0.0024, 0.0005, 0.0005),
        ("ORCH-CRN-103", "tree_crown", "Citrus Valencia", 2020, "untreated_control", 0.0020, 0.0024, 0.0005, 0.0005),
        ("ORCH-CRN-104", "tree_crown", "Coffee Castillo", 2021, "innovatech_bio_consortium", 0.0028, 0.0024, 0.0005, 0.0005),
    ]
    features = []
    for uid, utype, crop, yr, trt, ox, oy, w, h in units:
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "unit_id": uid,
                    "unit_type": utype,
                    "crop_variety": crop,
                    "planting_year": yr,
                    "treatment": trt,
                },
                "geometry": _rect_polygon(base_lon + ox, base_lat + oy, w, h),
            }
        )
    return {
        "type": "FeatureCollection",
        "name": "orchard_blocks_sample",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "features": features,
    }


def build_orchard_timeseries_df() -> pd.DataFrame:
    """Build multi-date NDVI, NDRE, NDWI, NDMI, and canopy cover % for orchard early-warning detection."""
    dates = ["2025-05-01", "2025-05-20", "2025-06-10", "2025-06-30", "2025-07-15", "2025-08-01"]
    clouds = [99.0, 98.4, 97.5, 91.0, 98.8, 99.2]  # 2025-06-30 rejected by >=95% cloud gate
    # Each entry: (ndvi, ndre, ndwi, ndmi, canopy_cover_pct)
    trajectories = {
        # Healthy bio-treated block
        "ORCH-BLK-01": [
            (0.78, 0.56, 0.28, 0.31, 88.0),
            (0.79, 0.57, 0.29, 0.32, 88.5),
            (0.80, 0.58, 0.28, 0.31, 89.0),
            (0.75, 0.52, 0.25, 0.28, 87.0),
            (0.79, 0.57, 0.28, 0.32, 88.8),
            (0.80, 0.58, 0.29, 0.33, 89.2),
        ],
        # Control block entering WATCH stress (moderate NDRE dip + canopy thinning)
        "ORCH-BLK-02": [
            (0.76, 0.54, 0.26, 0.29, 86.0),
            (0.77, 0.55, 0.26, 0.29, 86.2),
            (0.75, 0.53, 0.25, 0.28, 85.5),
            (0.71, 0.49, 0.20, 0.22, 82.0),
            (0.73, 0.51, 0.22, 0.24, 81.0),
            (0.71, 0.49, 0.16, 0.19, 76.0),
        ],
        # Healthy bio-treated tree crown
        "ORCH-CRN-101": [
            (0.81, 0.60, 0.31, 0.34, 92.0),
            (0.82, 0.61, 0.31, 0.35, 92.4),
            (0.81, 0.60, 0.30, 0.34, 92.1),
            (0.79, 0.58, 0.29, 0.32, 91.0),
            (0.82, 0.61, 0.31, 0.35, 92.5),
            (0.82, 0.61, 0.32, 0.35, 92.6),
        ],
        # CRITICAL root-rot / water stress crown (sharp NDRE drop + NDWI < 0.10 + canopy loss)
        "ORCH-CRN-102": [
            (0.79, 0.57, 0.27, 0.30, 90.0),
            (0.78, 0.56, 0.26, 0.29, 89.5),
            (0.79, 0.57, 0.27, 0.30, 89.8),
            (0.70, 0.46, 0.14, 0.16, 82.0),
            (0.72, 0.48, 0.15, 0.18, 83.0),
            (0.60, 0.36, 0.06, 0.09, 74.0),
        ],
        # LOW early anomaly crown (mild Z-score dip)
        "ORCH-CRN-103": [
            (0.75, 0.52, 0.24, 0.27, 84.0),
            (0.76, 0.53, 0.25, 0.28, 84.5),
            (0.75, 0.52, 0.24, 0.27, 84.2),
            (0.73, 0.50, 0.22, 0.25, 83.0),
            (0.74, 0.51, 0.23, 0.26, 83.5),
            (0.73, 0.50, 0.21, 0.24, 81.8),
        ],
        # Healthy inoculated coffee block
        "ORCH-CRN-104": [
            (0.77, 0.55, 0.27, 0.30, 87.0),
            (0.78, 0.56, 0.28, 0.31, 87.5),
            (0.78, 0.56, 0.28, 0.31, 87.8),
            (0.76, 0.54, 0.26, 0.29, 86.5),
            (0.78, 0.56, 0.28, 0.31, 87.9),
            (0.79, 0.57, 0.29, 0.32, 88.2),
        ],
    }
    rows: list[dict[str, Any]] = []
    for uid, pts in trajectories.items():
        for idx, dt in enumerate(dates):
            ndvi, ndre, ndwi, ndmi, cov = pts[idx]
            rows.append(
                {
                    "unit_id": uid,
                    "date": dt,
                    "ndvi": ndvi,
                    "ndre": ndre,
                    "ndwi": ndwi,
                    "ndmi": ndmi,
                    "canopy_cover_pct": cov,
                    "cloud_free_pct": clouds[idx],
                }
            )
    return pd.DataFrame(rows)


def write_committed_fixtures(target_dir: Path | None = None) -> dict[str, Path]:
    """Write all lightweight committed sample fixtures (< 100 KB total)."""
    out = Path(target_dir or FIXTURES_DIR)
    out.mkdir(parents=True, exist_ok=True)

    paths = {
        "yield_comparison": out / "yield_comparison_sample.json",
        "trial_zones": out / "trial_zones_sample.geojson",
        "pasture_paddocks": out / "pasture_paddocks_sample.geojson",
        "pasture_timeseries": out / "pasture_timeseries_sample.csv",
        "pasture_heat_forecast": out / "pasture_heat_forecast_sample.csv",
        "orchard_blocks": out / "orchard_blocks_sample.geojson",
        "orchard_timeseries": out / "orchard_timeseries_sample.csv",
    }

    paths["yield_comparison"].write_text(
        json.dumps(build_yield_comparison_payload(), indent=2) + "\n", encoding="utf-8"
    )
    paths["trial_zones"].write_text(
        json.dumps(build_trial_zones_geojson(), indent=2) + "\n", encoding="utf-8"
    )
    paths["pasture_paddocks"].write_text(
        json.dumps(build_pasture_paddocks_geojson(), indent=2) + "\n", encoding="utf-8"
    )
    build_pasture_timeseries_df().to_csv(paths["pasture_timeseries"], index=False)
    build_heat_forecast_df().to_csv(paths["pasture_heat_forecast"], index=False)
    paths["orchard_blocks"].write_text(
        json.dumps(build_orchard_blocks_geojson(), indent=2) + "\n", encoding="utf-8"
    )
    build_orchard_timeseries_df().to_csv(paths["orchard_timeseries"], index=False)
    return paths


def create_synthetic_drone_rasters(target_dir: Path, size: int = 48) -> dict[str, Path]:
    """Generate tiny georeferenced GeoTIFFs (DSM, DTM, NDVI, NDRE, GNDVI, RGB) in a temp/runtime folder."""
    import rasterio
    from rasterio.transform import from_bounds

    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    lon_min, lat_min, lon_max, lat_max = -87.8450, 40.7620, -87.8412, 40.7652
    transform = from_bounds(lon_min, lat_min, lon_max, lat_max, size, size)

    yy, xx = np.mgrid[0:size, 0:size]
    x_norm = xx / float(max(size - 1, 1))
    y_norm = yy / float(max(size - 1, 1))

    # Micro-topography: gentle slope with a central drainage swale
    dtm = (210.0 + 3.5 * x_norm + 2.0 * y_norm - 1.2 * np.exp(-((x_norm - 0.5) ** 2) / 0.04)).astype(np.float32)

    # Canopy height model: structured crop rows / tree crowns + a low-vigor gap in the lower-left quadrant
    row_wave = 0.5 * (1.0 + np.cos(2.0 * np.pi * x_norm * 8.0))
    canopy = (1.8 * row_wave + 0.9 * (1.0 - np.exp(-((x_norm - 0.65) ** 2 + (y_norm - 0.65) ** 2) / 0.08))).astype(
        np.float32
    )
    gap_mask = (x_norm < 0.35) & (y_norm < 0.35)
    canopy[gap_mask] = 0.08
    dsm = (dtm + canopy).astype(np.float32)

    # Spectral indices correlated with canopy vigor & micro-topography
    ndvi = np.clip(0.32 + 0.22 * canopy - 0.08 * gap_mask.astype(np.float32), 0.15, 0.92).astype(np.float32)
    ndre = np.clip(0.20 + 0.16 * canopy - 0.06 * gap_mask.astype(np.float32), 0.08, 0.72).astype(np.float32)
    gndvi = np.clip(0.28 + 0.19 * canopy - 0.07 * gap_mask.astype(np.float32), 0.12, 0.85).astype(np.float32)

    files = {
        "dtm": target_dir / "dtm.tif",
        "dsm": target_dir / "dsm.tif",
        "ndvi": target_dir / "multispectral_ndvi.tif",
        "ndre": target_dir / "multispectral_ndre.tif",
        "gndvi": target_dir / "multispectral_gndvi.tif",
        "rgb": target_dir / "rgb_ortho.tif",
    }

    profile_1b = {
        "driver": "GTiff",
        "height": size,
        "width": size,
        "count": 1,
        "dtype": "float32",
        "crs": "EPSG:4326",
        "transform": transform,
    }
    for key, arr in [("dtm", dtm), ("dsm", dsm), ("ndvi", ndvi), ("ndre", ndre), ("gndvi", gndvi)]:
        with rasterio.open(files[key], "w", **profile_1b) as dst:
            dst.write(arr, 1)

    rgb_profile = dict(profile_1b, count=3, dtype="uint8")
    r_band = np.clip((1.0 - ndvi) * 220, 20, 240).astype(np.uint8)
    g_band = np.clip(ndvi * 230, 30, 245).astype(np.uint8)
    b_band = np.clip((1.0 - ndre) * 140, 20, 180).astype(np.uint8)
    with rasterio.open(files["rgb"], "w", **rgb_profile) as dst:
        dst.write(r_band, 1)
        dst.write(g_band, 2)
        dst.write(b_band, 3)

    return files


if __name__ == "__main__":
    written = write_committed_fixtures()
    for name, path in written.items():
        print(f"wrote {name}: {path} ({path.stat().st_size} bytes)")
