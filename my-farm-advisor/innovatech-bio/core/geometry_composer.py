"""Polygon composition and geometry governance for InnovaTech Bio maps.

All area, buffer, and clipping operations run in the local UTM CRS and are
returned in ``EPSG:4326`` with explicit ``geometry_kind`` and ``has_coverage``
tags so composed/estimated shapes and missing-data fields remain transparent.
"""

from __future__ import annotations

import json
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import force_2d
from shapely.validation import make_valid

SQM_PER_HA = 10_000.0

# Fixed scouting radii (meters) — not biological spread models.
ALERT_BUFFER_METERS: dict[str, float] = {
    "CRITICAL": 50.0,
    "WATCH": 100.0,
    "LOW": 150.0,
}


def validate_polygons(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Repair invalid geometries, drop empties, force 2D, and ensure EPSG:4326."""
    if gdf is None or gdf.empty:
        return gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:4326")
    out = gdf.copy()
    if out.crs is None:
        out = out.set_crs("EPSG:4326")
    elif str(out.crs).upper() != "EPSG:4326":
        out = out.to_crs("EPSG:4326")
    out["geometry"] = out.geometry.apply(
        lambda g: force_2d(make_valid(g)) if g is not None and not g.is_empty else None
    )
    out = out[out.geometry.notna() & ~out.geometry.is_empty].copy()
    return gpd.GeoDataFrame(out, geometry="geometry", crs="EPSG:4326").reset_index(drop=True)


def _utm_area_ha(gdf: gpd.GeoDataFrame) -> pd.Series:
    if gdf.empty:
        return pd.Series(dtype=float)
    utm = gdf.estimate_utm_crs()
    return (gdf.to_crs(utm).geometry.area / SQM_PER_HA).round(3)


def compose_fields(
    gdf: gpd.GeoDataFrame,
    metric_col: str | None = None,
    source_layer: str = "fields",
    grower_slug: str = "",
) -> gpd.GeoDataFrame:
    """Tag field/trial polygons with ``geometry_kind='zone'`` and ``has_coverage``."""
    out = validate_polygons(gdf)
    if out.empty:
        return out
    out["geometry_kind"] = "zone"
    if metric_col and metric_col in out.columns:
        out["has_coverage"] = out[metric_col].notna().astype(bool)
    else:
        out["has_coverage"] = True
    out["source_layer"] = source_layer
    if grower_slug and "grower_slug" not in out.columns:
        out["grower_slug"] = grower_slug
    if "area_ha" not in out.columns:
        out["area_ha"] = _utm_area_ha(out)
    return out


def compose_paddocks(
    paddocks_gdf: gpd.GeoDataFrame,
    refuges_df: pd.DataFrame | None = None,
    metric_col: str | None = "thermal_comfort_score",
    grower_slug: str = "",
) -> gpd.GeoDataFrame:
    """Compose paddock polygons plus ``refuge_zone`` features when heat-wave refuges exist."""
    base = compose_fields(paddocks_gdf, metric_col=metric_col, source_layer="pasture_paddocks", grower_slug=grower_slug)
    if base.empty or refuges_df is None or refuges_df.empty or "paddock_id" not in refuges_df.columns:
        return base
    refuge_ids = set(refuges_df["paddock_id"].astype(str))
    ref_gdf = base[base["paddock_id"].astype(str).isin(refuge_ids)].copy()
    if ref_gdf.empty:
        return base
    ref_gdf["geometry_kind"] = "refuge_zone"
    ref_gdf["source_layer"] = "thermal_refuges"
    return gpd.GeoDataFrame(pd.concat([base, ref_gdf], ignore_index=True), geometry="geometry", crs="EPSG:4326")


def compose_alert_buffers(
    alerts_df: pd.DataFrame,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    grower_slug: str = "",
) -> gpd.GeoDataFrame:
    """Create UTM-buffered scouting polygons (50/100/150 m) clipped to field boundaries."""
    if alerts_df is None or alerts_df.empty:
        return gpd.GeoDataFrame(columns=["unit_id", "severity", "geometry_kind", "has_coverage", "geometry"], geometry="geometry", crs="EPSG:4326")
    pts = gpd.GeoDataFrame(
        alerts_df.copy(),
        geometry=gpd.points_from_xy(alerts_df["lon"], alerts_df["lat"]),
        crs="EPSG:4326",
    )
    utm = pts.estimate_utm_crs()
    pts_utm = pts.to_crs(utm)
    radii = pts_utm["severity"].map(lambda s: ALERT_BUFFER_METERS.get(str(s).upper(), 100.0))
    pts_utm["geometry"] = [geom.buffer(float(r)) for geom, r in zip(pts_utm.geometry, radii)]

    if boundary_gdf is not None and not boundary_gdf.empty:
        b_valid = validate_polygons(boundary_gdf).to_crs(utm)
        union_geom = b_valid.geometry.union_all()
        pts_utm["geometry"] = pts_utm.geometry.intersection(union_geom)

    out = validate_polygons(pts_utm.to_crs("EPSG:4326"))
    if out.empty:
        return out
    out["geometry_kind"] = "alert_buffer"
    out["has_coverage"] = True
    out["source_layer"] = "orchard_alert_buffers"
    if grower_slug and "grower_slug" not in out.columns:
        out["grower_slug"] = grower_slug
    out["buffer_radius_m"] = out["severity"].map(lambda s: ALERT_BUFFER_METERS.get(str(s).upper(), 100.0))
    out["area_ha"] = _utm_area_ha(out)
    return out


def compose_vrt_zones(
    zones_gdf: gpd.GeoDataFrame,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    grower_slug: str = "",
) -> gpd.GeoDataFrame:
    """Clip VRT prescription zones to the field boundary in UTM and recalculate area."""
    out = validate_polygons(zones_gdf)
    if out.empty:
        return out
    if boundary_gdf is not None and not boundary_gdf.empty:
        utm = out.estimate_utm_crs()
        out_utm = out.to_crs(utm)
        b_utm = validate_polygons(boundary_gdf).to_crs(utm)
        union_geom = b_utm.geometry.union_all()
        out_utm["geometry"] = out_utm.geometry.intersection(union_geom)
        out = validate_polygons(out_utm.to_crs("EPSG:4326"))
    if out.empty:
        return out
    out["geometry_kind"] = "zone"
    out["has_coverage"] = True
    out["source_layer"] = "drone_vrt_zones"
    if grower_slug and "grower_slug" not in out.columns:
        out["grower_slug"] = grower_slug
    out["area_ha"] = _utm_area_ha(out)
    return out


def geometry_audit_summary(gdf: gpd.GeoDataFrame) -> pd.DataFrame:
    """Summarize feature counts and UTM area by ``geometry_kind`` and ``has_coverage``."""
    if gdf is None or gdf.empty or "geometry_kind" not in gdf.columns:
        return pd.DataFrame(columns=["geometry_kind", "has_coverage", "features", "area_ha"])
    work = gdf.copy()
    if "area_ha" not in work.columns:
        work["area_ha"] = _utm_area_ha(work)
    if "has_coverage" not in work.columns:
        work["has_coverage"] = True
    return (
        work.groupby(["geometry_kind", "has_coverage"], as_index=False)
        .agg(features=("geometry", "count"), area_ha=("area_ha", "sum"))
        .assign(area_ha=lambda d: d["area_ha"].round(2))
    )


def to_geojson_bytes(gdf: gpd.GeoDataFrame) -> bytes:
    """Serialize a GeoDataFrame to NaN-safe UTF-8 GeoJSON bytes."""
    if gdf is None or gdf.empty:
        return json.dumps({"type": "FeatureCollection", "features": []}, indent=2).encode("utf-8")
    clean = validate_polygons(gdf)
    raw = json.loads(clean.to_json(default=str))
    for feat in raw.get("features", []):
        props = feat.get("properties", {})
        for k, v in list(props.items()):
            if isinstance(v, float) and (np.isnan(v) or np.isinf(v)):
                props[k] = None
    return (json.dumps(raw, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
