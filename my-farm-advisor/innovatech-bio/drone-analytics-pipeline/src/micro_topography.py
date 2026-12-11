"""Canopy height, stand/gap, and micro-topography analytics for InnovaTech Bio Pillar 4."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy import ndimage


@dataclass
class TopographyResult:
    """Canopy height, stand, gap, slope, flow accumulation, and TWI surfaces."""

    chm: np.ndarray
    slope_deg: np.ndarray
    flow_accumulation: np.ndarray
    twi: np.ndarray
    canopy_mask: np.ndarray
    stand_labels: np.ndarray
    metrics: dict[str, Any]


def compute_canopy_height_model(
    dsm: np.ndarray, dtm: np.ndarray, mask: np.ndarray | None = None
) -> np.ndarray:
    """CHM = max(0, DSM - DTM), with optional field mask applied."""
    chm = np.clip(np.asarray(dsm, dtype=float) - np.asarray(dtm, dtype=float), 0.0, None)
    chm[~np.isfinite(chm)] = 0.0
    if mask is not None:
        chm = np.where(mask, chm, 0.0)
    return chm.astype("float32")


def compute_slope_deg(
    dtm: np.ndarray,
    resolution_m: tuple[float, float],
    mask: np.ndarray | None = None,
) -> np.ndarray:
    """Slope in degrees from DTM gradients at the given pixel resolution."""
    arr = np.asarray(dtm, dtype=float)
    arr = np.where(np.isfinite(arr), arr, np.nanmedian(arr[np.isfinite(arr)]) if np.isfinite(arr).any() else 0.0)
    dy, dx = np.gradient(arr, abs(float(resolution_m[1])), abs(float(resolution_m[0])))
    slope_rad = np.arctan(np.hypot(dx, dy))
    slope = np.degrees(slope_rad)
    if mask is not None:
        slope = np.where(mask, slope, 0.0)
    return slope.astype("float32")


def compute_flow_accumulation(dtm: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    """D8 flow accumulation (cell count) via steepest-descent receivers on the DTM."""
    arr = np.asarray(dtm, dtype=float).copy()
    arr[~np.isfinite(arr)] = np.nanmax(arr[np.isfinite(arr)]) if np.isfinite(arr).any() else 0.0
    rows, cols = arr.shape
    neighbors = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]

    receiver = np.full((rows, cols), -1, dtype=np.int64)
    best_drop = np.zeros((rows, cols), dtype=float)
    for r in range(rows):
        for c in range(cols):
            if mask is not None and not mask[r, c]:
                continue
            current = arr[r, c]
            for dr, dc in neighbors:
                nr, nc = r + dr, c + dc
                if 0 <= nr < rows and 0 <= nc < cols:
                    if mask is not None and not mask[nr, nc]:
                        continue
                    drop = current - arr[nr, nc]
                    if drop > best_drop[r, c]:
                        best_drop[r, c] = drop
                        receiver[r, c] = nr * cols + nc

    order = np.argsort(arr, axis=None)[::-1]
    accumulation = np.ones(rows * cols, dtype=float)
    flat_receiver = receiver.ravel()
    for idx in order:
        rec = flat_receiver[idx]
        if rec >= 0:
            accumulation[rec] += accumulation[idx]
    accumulation = accumulation.reshape(rows, cols)
    if mask is not None:
        accumulation = np.where(mask, accumulation, 0.0)
    return accumulation.astype("float32")


def compute_twi(
    flow_accumulation: np.ndarray,
    slope_deg: np.ndarray,
    resolution_m: tuple[float, float],
    mask: np.ndarray | None = None,
) -> np.ndarray:
    """Topographic Wetness Index: TWI = ln(As / tan(slope))."""
    cell = abs(float(resolution_m[0]) * float(resolution_m[1]))
    width = max(abs(float(resolution_m[0])), 1e-6)
    specific_area = np.maximum(np.asarray(flow_accumulation, dtype=float) * cell / width, 1e-6)
    slope_rad = np.radians(np.maximum(np.asarray(slope_deg, dtype=float), 0.1))
    twi = np.log(specific_area / np.tan(slope_rad))
    twi = np.where(np.isfinite(twi), twi, 0.0)
    if mask is not None:
        twi = np.where(mask, twi, 0.0)
    return twi.astype("float32")


def detect_stands_and_gaps(
    chm: np.ndarray,
    ndvi: np.ndarray | None,
    mask: np.ndarray,
    min_height_m: float = 1.5,
    min_ndvi: float = 0.35,
    min_stand_pixels: int = 3,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Segment canopy stands/tree crowns and quantify canopy gap fraction."""
    canopy = mask & (chm >= float(min_height_m))
    if ndvi is not None:
        canopy &= np.isfinite(ndvi) & (ndvi >= float(min_ndvi))

    labels, raw_count = ndimage.label(canopy)
    sizes = np.bincount(labels.ravel())
    keep = np.zeros_like(labels)
    stand_count = 0
    for label_id in range(1, raw_count + 1):
        if sizes[label_id] >= int(min_stand_pixels):
            stand_count += 1
            keep[labels == label_id] = stand_count

    field_pixels = int(mask.sum())
    gap_fraction = float(1.0 - (keep > 0).sum() / field_pixels) if field_pixels > 0 else 0.0
    metrics = {
        "field_pixels": field_pixels,
        "canopy_pixels": int((keep > 0).sum()),
        "stand_count": int(stand_count),
        "gap_fraction_pct": round(100.0 * gap_fraction, 2),
        "mean_canopy_height_m": round(float(np.mean(chm[keep > 0])) if stand_count else 0.0, 2),
        "max_canopy_height_m": round(float(np.max(chm[mask])) if field_pixels else 0.0, 2),
    }
    return canopy, keep, metrics


def analyze_micro_topography(
    dsm: np.ndarray,
    dtm: np.ndarray,
    ndvi: np.ndarray | None,
    mask: np.ndarray,
    resolution_m: tuple[float, float],
    min_height_m: float = 1.5,
    min_ndvi: float = 0.35,
) -> TopographyResult:
    """Run CHM, slope, flow accumulation, TWI, and stand/gap detection in one pass."""
    chm = compute_canopy_height_model(dsm, dtm, mask)
    slope = compute_slope_deg(dtm, resolution_m, mask)
    flow = compute_flow_accumulation(dtm, mask)
    twi = compute_twi(flow, slope, resolution_m, mask)
    canopy, stands, stand_metrics = detect_stands_and_gaps(
        chm, ndvi, mask, min_height_m=min_height_m, min_ndvi=min_ndvi
    )

    valid_slope = slope[mask] if mask.any() else slope
    valid_twi = twi[mask] if mask.any() else twi
    metrics = {
        **stand_metrics,
        "mean_slope_deg": round(float(np.mean(valid_slope)), 2) if valid_slope.size else 0.0,
        "max_slope_deg": round(float(np.max(valid_slope)), 2) if valid_slope.size else 0.0,
        "mean_twi": round(float(np.mean(valid_twi)), 3) if valid_twi.size else 0.0,
        "max_twi": round(float(np.max(valid_twi)), 3) if valid_twi.size else 0.0,
        "pixel_size_m": round(float(resolution_m[0]), 3),
    }
    return TopographyResult(
        chm=chm,
        slope_deg=slope,
        flow_accumulation=flow,
        twi=twi,
        canopy_mask=canopy,
        stand_labels=stands,
        metrics=metrics,
    )
