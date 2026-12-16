"""Map framing and raster-overlay helpers for the InnovaTech Bio dashboard.

All web-map layers are exchanged in ``EPSG:4326``. Basemap imagery comes from
Esri World Imagery raster tiles (no Mapbox token required). Helpers here are
Streamlit-free so zoom framing and overlay encoding can be unit tested.
"""

from __future__ import annotations

import base64
import io
import json
import math
from typing import Any

import geopandas as gpd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go

from core import crs_governance as crs_gov

ESRI_WORLD_IMAGERY = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/"
    "MapServer/tile/{z}/{y}/{x}"
)
ESRI_ATTRIBUTION = "Esri, Maxar, Earthstar Geographics"

_MIN_SPAN_DEG = 0.004
_MAX_ZOOM = 18
_MIN_ZOOM = 3

# RdYlGn-like ramp: low NDVI (red) -> mid (yellow) -> high (green).
_NDVI_STOPS: list[tuple[float, tuple[int, int, int]]] = [
    (0.00, (198, 45, 35)),
    (0.35, (244, 150, 60)),
    (0.55, (255, 232, 120)),
    (0.75, (140, 200, 100)),
    (1.00, (20, 120, 50)),
]


def bounds_4326(gdf: gpd.GeoDataFrame) -> tuple[float, float, float, float] | None:
    """Return ``(minx, miny, maxx, maxy)`` in EPSG:4326."""
    if gdf is None or gdf.empty:
        return None
    projected = gdf if gdf.crs is None or str(gdf.crs).upper() == "EPSG:4326" else gdf.to_crs("EPSG:4326")
    minx, miny, maxx, maxy = projected.total_bounds
    return float(minx), float(miny), float(maxx), float(maxy)


def _mercator_y(lat: float) -> float:
    lat = max(min(lat, 85.0511), -85.0511)
    return math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0))


def fit_map_view(
    gdf: gpd.GeoDataFrame,
    pad: float = 0.12,
    width_px: int = 760,
    height_px: int = 430,
) -> dict[str, Any]:
    """Fit center/zoom so every geometry in ``gdf`` stays inside the viewport."""
    bounds = bounds_4326(gdf)
    if bounds is None:
        return {"center": {"lat": 0.0, "lon": 0.0}, "zoom": 2}
    minx, miny, maxx, maxy = bounds
    cx = (minx + maxx) / 2.0
    cy = (miny + maxy) / 2.0
    dx = maxx - minx
    dy = maxy - miny
    if dx < _MIN_SPAN_DEG:
        minx, maxx = cx - _MIN_SPAN_DEG / 2.0, cx + _MIN_SPAN_DEG / 2.0
        dx = _MIN_SPAN_DEG
    if dy < _MIN_SPAN_DEG:
        miny, maxy = cy - _MIN_SPAN_DEG / 2.0, cy + _MIN_SPAN_DEG / 2.0
        dy = _MIN_SPAN_DEG
    minx -= dx * pad
    maxx += dx * pad
    miny -= dy * pad
    maxy += dy * pad
    center = {"lat": (miny + maxy) / 2.0, "lon": (minx + maxx) / 2.0}
    span_x = maxx - minx
    span_y = _mercator_y(maxy) - _mercator_y(miny)
    z_lon = math.log2(width_px * 360.0 / (span_x * 256.0))
    z_lat = math.log2(height_px * 2.0 * math.pi / (max(span_y, 1e-12) * 256.0))
    zoom = int(math.floor(min(z_lon, z_lat)))
    zoom = max(_MIN_ZOOM, min(_MAX_ZOOM, zoom))
    return {"center": center, "zoom": zoom}


def satellite_layers() -> list[dict[str, Any]]:
    """Esri World Imagery raster layer for Plotly MapLibre layouts."""
    return [
        {
            "below": "traces",
            "sourcetype": "raster",
            "sourceattribution": ESRI_ATTRIBUTION,
            "source": [ESRI_WORLD_IMAGERY],
            "minzoom": 0,
            "maxzoom": 19,
        }
    ]


def raster_bounds_4326(crs: Any, transform: Any, shape: tuple[int, int]) -> tuple[float, float, float, float]:
    """Convert a north-up raster grid extent from its CRS to EPSG:4326 bounds."""
    from rasterio.warp import transform_bounds

    height, width = int(shape[0]), int(shape[1])
    left = float(transform.c)
    top = float(transform.f)
    right = left + float(transform.a) * width
    bottom = top + float(transform.e) * height
    minx, miny, maxx, maxy = transform_bounds(crs, "EPSG:4326", left, bottom, right, top, densify_pts=21)
    return float(minx), float(miny), float(maxx), float(maxy)


def _ndvi_rgb(values: np.ndarray) -> np.ndarray:
    stops = np.clip(values, 0.0, 1.0)
    positions = np.array([stop[0] for stop in _NDVI_STOPS])
    channels = [np.array([stop[1][idx] for stop in _NDVI_STOPS], dtype=float) for idx in range(3)]
    return np.stack([np.interp(stops, positions, ch) for ch in channels], axis=-1)


def ndvi_image_layer(
    array: Any,
    bounds_4326: tuple[float, float, float, float],
    mask: Any | None = None,
    vmin: float = 0.05,
    vmax: float = 0.90,
    opacity: float = 0.65,
    max_pixels: int = 720,
) -> dict[str, Any] | None:
    """Encode a 2-D index array as a Plotly MapLibre image layer (4326 bounds).

    Pixels outside ``mask`` or with non-finite values become transparent, so the
    satellite basemap shows through uncovered areas. Returns ``None`` when no
    valid pixels remain.
    """
    from PIL import Image

    data = np.asarray(array, dtype="float32")
    if data.ndim != 2 or data.size == 0:
        return None
    valid = np.isfinite(data)
    if mask is not None:
        m = np.asarray(mask, dtype=bool)
        if m.shape != data.shape:
            return None
        valid &= m
    if not valid.any():
        return None
    norm = (np.clip(data, vmin, vmax) - vmin) / max(vmax - vmin, 1e-6)
    rgb = _ndvi_rgb(np.where(valid, norm, 0.0)).astype(np.uint8)
    alpha = np.where(valid, int(np.clip(opacity, 0.0, 1.0) * 255), 0).astype(np.uint8)
    rgba = np.dstack([rgb, alpha])

    height, width = data.shape
    scale = max(1, min(8, max_pixels // max(height, width)))
    image = Image.fromarray(rgba, mode="RGBA")
    if scale > 1:
        image = image.resize((width * scale, height * scale), Image.NEAREST)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")

    minx, miny, maxx, maxy = bounds_4326
    return {
        "below": "traces",
        "sourcetype": "image",
        "source": f"data:image/png;base64,{encoded}",
        "coordinates": [
            [float(minx), float(maxy)],
            [float(maxx), float(maxy)],
            [float(maxx), float(miny)],
            [float(minx), float(miny)],
        ],
    }


def boundary_lines(gdf: gpd.GeoDataFrame) -> tuple[list[Any], list[Any]]:
    """Flatten polygon exteriors/interiors into lon/lat arrays for scatter lines."""
    lons: list[Any] = []
    lats: list[Any] = []
    if gdf is None or gdf.empty:
        return lons, lats
    projected = gdf if str(gdf.crs).upper() == "EPSG:4326" else gdf.to_crs("EPSG:4326")
    for geom in projected.geometry:
        if geom is None or geom.is_empty:
            continue
        polygons = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
        for polygon in polygons:
            if polygon.geom_type != "Polygon":
                continue
            for ring in [polygon.exterior, *polygon.interiors]:
                xs, ys = ring.xy
                lons.extend(list(xs) + [None])
                lats.extend(list(ys) + [None])
    return lons, lats


def centroids_4326(gdf: gpd.GeoDataFrame) -> gpd.GeoSeries:
    """Compute per-feature local-UTM centroids reprojected to EPSG:4326."""
    if gdf is None or gdf.empty:
        return gpd.GeoSeries([], crs="EPSG:4326")
    projected = gdf if gdf.crs is not None and str(gdf.crs).upper() == "EPSG:4326" else gdf.to_crs("EPSG:4326")
    metrics = crs_gov.compute_metric_areas(projected)
    return gpd.GeoSeries(
        gpd.points_from_xy(metrics["centroid_lon"], metrics["centroid_lat"]),
        index=projected.index,
        crs="EPSG:4326",
    )


def location_key(gdf: gpd.GeoDataFrame) -> str:
    """Resolve the primary feature identifier column for Plotly maps."""
    for key in ("zone_id", "paddock_id", "unit_id", "field_id", "feature_id"):
        if key in gdf.columns:
            return key
    raise KeyError("GeoDataFrame needs zone_id, paddock_id, unit_id, field_id, or feature_id for mapping.")


def polygon_map(
    gdf: gpd.GeoDataFrame,
    value: str | None,
    title: str,
    colorscale: str = "YlGn",
    color_column: str | None = None,
    color_map: dict[str, str] | None = None,
    hover_data: dict[str, Any] | None = None,
    height: int = 430,
) -> Any:
    """Build a satellite-backed EPSG:4326 choropleth map with gray missing-coverage trace and outlines."""
    if gdf is None or gdf.empty:
        return None
    data = gdf.copy()
    cents = centroids_4326(data)
    data["_lat"] = cents.y.to_numpy()
    data["_lon"] = cents.x.to_numpy()
    key = location_key(data)
    geojson = json.loads(data.to_json(default=str))
    view = fit_map_view(data)
    kwargs: dict[str, Any] = dict(
        data_frame=data,
        geojson=geojson,
        locations=key,
        featureidkey=f"properties.{key}",
        hover_name=key,
        hover_data=hover_data,
        map_style="white-bg",
        center=view["center"],
        zoom=view["zoom"],
        opacity=0.75,
        height=height,
        title=title,
    )
    if color_column and color_map:
        fig = px.choropleth_map(color=color_column, color_discrete_map=color_map, **kwargs)
    elif value:
        fig = px.choropleth_map(color=value, color_continuous_scale=colorscale, **kwargs)
    else:
        fig = px.choropleth_map(color_discrete_sequence=["#2E7D32"], **kwargs)

    if value and value in data.columns and data[value].isna().any():
        missing = data[data[value].isna()].copy()
        m_geo = json.loads(missing.to_json(default=str))
        fig.add_trace(
            go.Choroplethmap(
                geojson=m_geo,
                locations=missing[key],
                featureidkey=f"properties.{key}",
                z=[0] * len(missing),
                colorscale=[[0, "#9aa59c"], [1, "#9aa59c"]],
                showscale=False,
                marker_opacity=0.35,
                marker_line_width=0,
                name="No coverage",
                hovertemplate="%{location}<br>No coverage<extra></extra>",
            )
        )

    lons, lats = boundary_lines(data)
    if lons:
        fig.add_trace(
            go.Scattermap(
                lon=lons,
                lat=lats,
                mode="lines",
                line=dict(color="#FFFFFF", width=1.5),
                name="Field boundary",
                hoverinfo="skip",
                showlegend=False,
            )
        )
    fig.update_layout(map_layers=satellite_layers())
    return fig


def point_map(
    gdf: gpd.GeoDataFrame,
    color: str,
    title: str,
    color_map: dict[str, str] | None = None,
    color_scale: str | None = None,
    hover_data: dict[str, Any] | None = None,
    size_col: str | None = None,
    height: int = 430,
    boundary_gdf: gpd.GeoDataFrame | None = None,
) -> Any:
    """Build a satellite-backed EPSG:4326 point map with optional field boundaries."""
    data = gdf.copy()
    cents = centroids_4326(data)
    data["_lat"] = cents.y.to_numpy()
    data["_lon"] = cents.x.to_numpy()
    key = location_key(data)
    fit_gdf = boundary_gdf if boundary_gdf is not None and not boundary_gdf.empty else data
    view = fit_map_view(fit_gdf)
    kwargs: dict[str, Any] = dict(
        data_frame=data,
        lat="_lat",
        lon="_lon",
        color=color,
        hover_name=key,
        hover_data=hover_data,
        map_style="white-bg",
        center=view["center"],
        zoom=min(view["zoom"], 15),
        height=height,
        size_max=26,
        title=title,
    )
    if size_col:
        kwargs["size"] = size_col
    if color_map:
        fig = px.scatter_map(color_discrete_map=color_map, **kwargs)
    else:
        fig = px.scatter_map(color_continuous_scale=color_scale or "YlGn", **kwargs)
    if boundary_gdf is not None and not boundary_gdf.empty:
        lons, lats = boundary_lines(boundary_gdf)
        if lons:
            fig.add_trace(
                go.Scattermap(
                    lon=lons,
                    lat=lats,
                    mode="lines",
                    line=dict(color="#FFFFFF", width=1.5),
                    name="Field boundary",
                    hoverinfo="skip",
                    showlegend=False,
                )
            )
    fig.update_layout(map_layers=satellite_layers())
    return fig


def field_context_map(
    field_gdf: gpd.GeoDataFrame,
    overlay: dict[str, Any] | None,
    title: str,
) -> Any:
    """Satellite basemap + optional EPSG:4326 raster overlay + field boundary outline."""
    view = fit_map_view(field_gdf, pad=0.18)
    lons, lats = boundary_lines(field_gdf)
    fig = go.Figure()
    fig.add_trace(
        go.Scattermap(
            lon=lons,
            lat=lats,
            mode="lines",
            line=dict(color="#FFFFFF", width=3),
            name="Field boundary",
            hoverinfo="skip",
            showlegend=False,
        )
    )
    layers = [*satellite_layers(), *([overlay] if overlay else [])]
    fig.update_layout(
        title=title,
        map_style="white-bg",
        map_center=view["center"],
        map_zoom=view["zoom"],
        map_layers=layers,
    )
    return fig
