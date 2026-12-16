"""Strict CRS governance for InnovaTech Bio workflows.

Rules:
- Storage & web maps must be EPSG:4326 (WGS84 lon/lat).
- Metric calculations (area, volume, crown diameter, buffer, TWI) must use the
  automatically derived local UTM zone (EPSG:326xx North / EPSG:327xx South).
"""

from __future__ import annotations

import math
from typing import Any

import geopandas as gpd
import pandas as pd


STORAGE_EPSG = 4326
SQM_PER_HECTARE = 10_000.0
SQM_PER_ACRE = 4_046.8564224


def utm_epsg_for(lon: float, lat: float) -> int:
    """Return the local UTM EPSG code (32601..32660 North, 32701..32760 South)."""
    if not (-180.0 <= float(lon) <= 180.0):
        raise ValueError(f"Longitude out of valid WGS84 range [-180, 180]: {lon}")
    if not (-80.0 <= float(lat) <= 84.0):
        raise ValueError(f"Latitude out of valid UTM range [-80, 84]: {lat}")
    zone = int(math.floor((float(lon) + 180.0) / 6.0)) + 1
    zone = max(1, min(60, zone))
    base = 32600 if float(lat) >= 0.0 else 32700
    return base + zone


def assert_storage_crs(gdf: gpd.GeoDataFrame, allow_assign_if_missing: bool = False) -> gpd.GeoDataFrame:
    """Validate that a GeoDataFrame uses EPSG:4326 storage CRS and lies in valid lon/lat bounds."""
    if gdf.empty:
        if gdf.crs is None:
            return gdf.set_crs(epsg=STORAGE_EPSG)
        return gdf

    if gdf.crs is None:
        if not allow_assign_if_missing:
            raise ValueError("GeoDataFrame is missing a CRS; EPSG:4326 is required for storage.")
        gdf = gdf.set_crs(epsg=STORAGE_EPSG)

    epsg = gdf.crs.to_epsg()
    if epsg != STORAGE_EPSG:
        raise ValueError(
            f"Invalid storage CRS (expected EPSG:{STORAGE_EPSG}, got {gdf.crs.to_string()})."
        )

    minx, miny, maxx, maxy = gdf.total_bounds
    if minx < -180.0 or maxx > 180.0 or miny < -90.0 or maxy > 90.0:
        raise ValueError(
            f"Geometry bounds {gdf.total_bounds.tolist()} exceed WGS84 lon/lat limits."
        )
    return gdf


def infer_local_utm_epsg(gdf: gpd.GeoDataFrame) -> int:
    """Determine the local UTM EPSG code from the bounding centroid of an EPSG:4326 GeoDataFrame."""
    checked = assert_storage_crs(gdf)
    if checked.empty:
        return 32616
    minx, miny, maxx, maxy = checked.total_bounds
    center_lon = 0.5 * (float(minx) + float(maxx))
    center_lat = 0.5 * (float(miny) + float(maxy))
    return utm_epsg_for(center_lon, center_lat)


def to_metric(gdf: gpd.GeoDataFrame) -> tuple[gpd.GeoDataFrame, int]:
    """Project an EPSG:4326 GeoDataFrame to its local UTM CRS and return (projected_gdf, utm_epsg)."""
    checked = assert_storage_crs(gdf)
    utm_epsg = infer_local_utm_epsg(checked)
    return checked.to_crs(epsg=utm_epsg), utm_epsg


def to_storage(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Reproject any GeoDataFrame with a valid CRS back to EPSG:4326 for storage or web mapping."""
    if gdf.crs is None:
        raise ValueError("Cannot reproject to EPSG:4326 when source CRS is None.")
    if gdf.crs.to_epsg() == STORAGE_EPSG:
        return assert_storage_crs(gdf)
    return assert_storage_crs(gdf.to_crs(epsg=STORAGE_EPSG))


def compute_metric_areas(gdf: gpd.GeoDataFrame) -> pd.DataFrame:
    """Compute accurate metric area (m2, ha, acres) and EPSG:4326 centroids per feature via local UTM."""
    checked = assert_storage_crs(gdf)
    if checked.empty:
        return pd.DataFrame(
            columns=["utm_epsg", "area_sqm", "area_ha", "area_acres", "centroid_lon", "centroid_lat"],
            index=gdf.index,
        )
    rep_pts = checked.geometry.representative_point()
    epsgs = pd.Series(
        [utm_epsg_for(float(pt.x), float(pt.y)) for pt in rep_pts],
        index=checked.index,
        dtype=int,
    )
    area_sqm = pd.Series(index=checked.index, dtype=float)
    c_lon = pd.Series(index=checked.index, dtype=float)
    c_lat = pd.Series(index=checked.index, dtype=float)

    for epsg, idxs in epsgs.groupby(epsgs).groups.items():
        grp = checked.loc[idxs].to_crs(epsg=int(epsg))
        area_sqm.loc[idxs] = grp.geometry.area.astype(float)
        cents_4326 = gpd.GeoSeries(grp.geometry.centroid, crs=f"EPSG:{int(epsg)}").to_crs(epsg=STORAGE_EPSG)
        c_lon.loc[idxs] = cents_4326.x.astype(float)
        c_lat.loc[idxs] = cents_4326.y.astype(float)

    return pd.DataFrame(
        {
            "utm_epsg": epsgs,
            "area_sqm": area_sqm.round(2),
            "area_ha": (area_sqm / SQM_PER_HECTARE).round(4),
            "area_acres": (area_sqm / SQM_PER_ACRE).round(4),
            "centroid_lon": c_lon.round(6),
            "centroid_lat": c_lat.round(6),
        },
        index=gdf.index,
    )


def enrich_with_metric_geometry(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Return a copy of the EPSG:4326 GeoDataFrame enriched with UTM area_ha, area_acres, and centroids."""
    checked = assert_storage_crs(gdf).copy()
    metrics = compute_metric_areas(checked)
    for col in metrics.columns:
        checked[col] = metrics[col]
    return checked
