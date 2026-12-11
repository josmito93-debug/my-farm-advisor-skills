"""Drone raster ingestion and UTM alignment for InnovaTech Bio Pillar 4.

Loads RGB/multispectral orthomosaics and DSM/DTM elevation models, validates
storage CRS, reprojects every layer to the local UTM zone, resamples to a common
grid, and optionally masks to a field boundary.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import rasterio
from rasterio import features
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.warp import calculate_default_transform, reproject

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import crs_governance as crs_gov


RATE_BANDS = {
    "rgb_ortho": "rgb",
    "multispectral_ndvi": "ndvi",
    "multispectral_ndre": "ndre",
    "multispectral_gndvi": "gndvi",
    "dsm": "dsm",
    "dtm": "dtm",
}


@dataclass
class DroneRasterStack:
    """Aligned local-UTM drone raster stack ready for terrain and zone analytics."""

    crs: str
    transform: Affine
    arrays: dict[str, np.ndarray]
    mask: np.ndarray
    resolution_m: tuple[float, float]
    bounds_utm: tuple[float, float, float, float]
    boundary_utm: gpd.GeoDataFrame | None = None
    source_paths: dict[str, Path] = field(default_factory=dict)

    @property
    def shape(self) -> tuple[int, int]:
        first = next(iter(self.arrays.values()))
        return first.shape  # type: ignore[return-value]


def _target_utm_epsg(paths: list[Path]) -> int:
    """Derive the target UTM EPSG code from the centroid of the first raster with a CRS."""
    for path in paths:
        with rasterio.open(path) as src:
            if src.crs is None:
                continue
            bounds = src.bounds
            center = src.crs.to_dict()
            if src.crs.to_epsg() == 4326:
                lon = (bounds.left + bounds.right) / 2.0
                lat = (bounds.bottom + bounds.top) / 2.0
                return crs_gov.utm_epsg_for(lon, lat)
            # Project raster center to EPSG:4326 to infer the UTM zone.
            cx = (bounds.left + bounds.right) / 2.0
            cy = (bounds.bottom + bounds.top) / 2.0
            xs, ys = rasterio.warp.transform(src.crs, "EPSG:4326", [cx], [cy])
            return crs_gov.utm_epsg_for(float(xs[0]), float(ys[0]))
    raise ValueError(
        f"No raster with a valid CRS found in {center if 'center' in dir() else paths}."
    )


def _reference_grid(path: Path, dst_crs: str) -> tuple[Affine, int, int, tuple[float, float, float, float]]:
    with rasterio.open(path) as src:
        transform, width, height = calculate_default_transform(
            src.crs, dst_crs, src.width, src.height, *src.bounds
        )
        left, top = transform.c, transform.f
        right = left + transform.a * width
        bottom = top + transform.e * height
        return transform, width, height, (left, bottom, right, top)


def _warp_to_grid(src_path: Path, dst_crs: str, transform: Affine, width: int, height: int) -> np.ndarray:
    with rasterio.open(src_path) as src:
        if src.count == 1:
            dst = np.full((height, width), np.nan, dtype="float32")
            reproject(
                source=rasterio.band(src, 1),
                destination=dst,
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=transform,
                dst_crs=dst_crs,
                resampling=Resampling.bilinear,
                dst_nodata=np.nan,
            )
            return dst
        bands = []
        for band in range(1, src.count + 1):
            arr = np.full((height, width), np.nan, dtype="float32")
            reproject(
                source=rasterio.band(src, band),
                destination=arr,
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=transform,
                dst_crs=dst_crs,
                resampling=Resampling.bilinear,
                dst_nodata=np.nan,
            )
            bands.append(arr)
        return np.stack(bands, axis=0)


def load_drone_stack(
    raster_paths: dict[str, str | Path],
    boundary_path: str | Path | None = None,
    target_epsg: int | None = None,
    resampling_resolution_m: float | None = None,
) -> DroneRasterStack:
    """Load, reproject, resample, and mask drone rasters to a common local-UTM grid.

    Parameters
    ----------
    raster_paths:
        Mapping of logical layer name (``dsm``, ``dtm``, ``ndvi``, ``ndre``,
        ``gndvi``, ``rgb_ortho``) to GeoTIFF paths.
    boundary_path:
        Optional EPSG:4326 field boundary (GeoJSON/GeoPackage). If supplied, the
        output mask is restricted to the boundary interior.
    target_epsg:
        Optional explicit UTM EPSG override. Otherwise inferred from the raster.
    resampling_resolution_m:
        Optional target pixel size in metres. Otherwise the DSM/native resolution.
    """
    paths = {name: Path(p) for name, p in raster_paths.items()}
    missing = [name for name, p in paths.items() if not p.exists()]
    if missing:
        raise FileNotFoundError(f"Missing drone raster(s): {', '.join(missing)}")

    utm_epsg = target_epsg or _target_utm_epsg(list(paths.values()))
    dst_crs = f"EPSG:{utm_epsg}"

    ref_name = "dsm" if "dsm" in paths else next(iter(paths))
    transform, width, height, bounds = _reference_grid(paths[ref_name], dst_crs)

    if resampling_resolution_m is not None:
        resolution = float(resampling_resolution_m)
        left, bottom, right, top = bounds
        width = max(1, int(round((right - left) / resolution)))
        height = max(1, int(round((top - bottom) / resolution)))
        transform = Affine(resolution, 0.0, left, 0.0, -resolution, top)

    arrays = {
        name: _warp_to_grid(path, dst_crs, transform, width, height) for name, path in paths.items()
    }

    mask = np.ones((height, width), dtype=bool)
    boundary_utm: gpd.GeoDataFrame | None = None
    if boundary_path is not None and Path(boundary_path).exists():
        raw_boundary = gpd.read_file(boundary_path)
        boundary_4326 = crs_gov.assert_storage_crs(raw_boundary)
        boundary_utm = boundary_4326.to_crs(epsg=utm_epsg)
        mask = np.zeros((height, width), dtype=bool)
        shapes = [geom for geom in boundary_utm.geometry if geom is not None and not geom.is_empty]
        if shapes:
            burned = features.rasterize(
                ((geom, 1) for geom in shapes),
                out_shape=(height, width),
                transform=transform,
                fill=0,
                dtype="uint8",
            )
            mask = burned.astype(bool)

    # Mask out nodata in the primary layers.
    for name in ("dsm", "dtm", "ndvi"):
        if name in arrays:
            mask &= np.isfinite(arrays[name])

    return DroneRasterStack(
        crs=dst_crs,
        transform=transform,
        arrays=arrays,
        mask=mask,
        resolution_m=(abs(transform.a), abs(transform.e)),
        bounds_utm=bounds,
        boundary_utm=boundary_utm,
        source_paths=paths,
    )
