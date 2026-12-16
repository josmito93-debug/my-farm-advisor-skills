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
from shapely.geometry import MultiPolygon, Polygon
from shapely.validation import make_valid

from core import crs_governance as crs_gov

SQM_PER_HA = 10_000.0

# Fixed scouting radii (meters) — not biological spread models.
ALERT_BUFFER_METERS: dict[str, float] = {
    "CRITICAL": 50.0,
    "WATCH": 100.0,
    "LOW": 150.0,
}


def _only_polygons(geom: Any) -> Any:
    if geom is None or geom.is_empty:
        return None
    g = force_2d(make_valid(geom))
    if isinstance(g, (Polygon, MultiPolygon)):
        return g
    if hasattr(g, "geoms"):
        polys = [p for p in g.geoms if isinstance(p, (Polygon, MultiPolygon)) and not p.is_empty]
        if not polys:
            return None
        return polys[0] if len(polys) == 1 else MultiPolygon(
            [p for item in polys for p in (item.geoms if isinstance(item, MultiPolygon) else [item])]
        )
    return None


def validate_polygons(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Repair invalid geometries, drop non-polygon/empty parts, force 2D, and ensure EPSG:4326."""
    if gdf is None or gdf.empty:
        return gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:4326")
    out = gdf.copy()
    if out.crs is None:
        out = out.set_crs("EPSG:4326")
    elif str(out.crs).upper() != "EPSG:4326":
        out = out.to_crs("EPSG:4326")
    out["geometry"] = out.geometry.apply(_only_polygons)
    out = out[out.geometry.notna() & ~out.geometry.is_empty].copy()
    return gpd.GeoDataFrame(out, geometry="geometry", crs="EPSG:4326").reset_index(drop=True)


def _utm_area_ha(gdf: gpd.GeoDataFrame) -> pd.Series:
    """Compute area_ha per feature using each feature's own local UTM zone."""
    if gdf.empty:
        return pd.Series(dtype=float)
    areas = pd.Series(index=gdf.index, dtype=float)
    cents = gdf.geometry.centroid
    epsgs = [crs_gov.utm_epsg_for(float(c.x), float(c.y)) for c in cents]
    work = gdf.copy()
    work["_utm_epsg"] = epsgs
    for epsg, grp in work.groupby("_utm_epsg"):
        areas.loc[grp.index] = (grp.to_crs(epsg=int(epsg)).geometry.area / SQM_PER_HA).round(3)
    return areas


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
    out["zone_role"] = source_layer
    out["is_estimated"] = False
    if metric_col and metric_col in out.columns:
        out["has_coverage"] = out[metric_col].notna().astype(bool)
    else:
        out["has_coverage"] = True
    out["source_layer"] = source_layer
    out["feature_id"] = [f"{source_layer}:{i}" for i in range(len(out))]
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
    ref_gdf["zone_role"] = "thermal_refuge"
    ref_gdf["is_estimated"] = True
    ref_gdf["source_layer"] = "thermal_refuges"
    ref_gdf["feature_id"] = [f"thermal_refuges:{i}" for i in range(len(ref_gdf))]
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
    b_valid = validate_polygons(boundary_gdf) if boundary_gdf is not None and not boundary_gdf.empty else None
    b_id_col = "unit_id" if b_valid is not None and "unit_id" in b_valid.columns else None

    buffered_geoms: list[Any] = []
    for _, row in pts.iterrows():
        pt = row.geometry
        epsg = crs_gov.utm_epsg_for(float(pt.x), float(pt.y))
        radius = float(ALERT_BUFFER_METERS.get(str(row.get("severity", "WATCH")).upper(), 100.0))
        pt_utm = gpd.GeoSeries([pt], crs="EPSG:4326").to_crs(epsg=epsg).iloc[0]
        buf_utm = pt_utm.buffer(radius)
        if b_valid is not None and not b_valid.empty:
            if b_id_col and "unit_id" in row and pd.notna(row["unit_id"]):
                match = b_valid[b_valid[b_id_col].astype(str) == str(row["unit_id"])]
                target = match if not match.empty else b_valid
            else:
                target = b_valid
            target_utm = target.to_crs(epsg=epsg).geometry.union_all()
            buf_utm = buf_utm.intersection(target_utm)
        buf_4326 = gpd.GeoSeries([buf_utm], crs=f"EPSG:{epsg}").to_crs("EPSG:4326").iloc[0]
        buffered_geoms.append(buf_4326)

    pts["geometry"] = buffered_geoms
    out = validate_polygons(pts)
    if out.empty:
        return out
    out["geometry_kind"] = "alert_buffer"
    out["zone_role"] = "scouting_buffer"
    out["is_estimated"] = True
    out["has_coverage"] = True
    out["source_layer"] = "orchard_alert_buffers"
    out["feature_id"] = [f"orchard_alert_buffers:{i}" for i in range(len(out))]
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
    out["zone_role"] = "vrt_prescription"
    out["is_estimated"] = False
    out["has_coverage"] = True
    out["source_layer"] = "drone_vrt_zones"
    out["feature_id"] = [f"drone_vrt_zones:{i}" for i in range(len(out))]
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
