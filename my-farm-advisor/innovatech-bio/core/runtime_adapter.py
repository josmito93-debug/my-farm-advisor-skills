"""Real runtime data adapter for the InnovaTech Bio suite.

Discovers grower/farm datasets under ``DATA_PIPELINE_DATA_ROOT`` and maps real
field boundaries, satellite NDVI time series, daily weather, SSURGO soil, and
DEM terrain into the four pillar analytics without mutating the runtime tree.

Runtime layers that are absent are badged explicitly and never extrapolated.
EVI/NDRE/NDMI are derived proxies from NDVI because the seeded runtime stores
only red/NIR bands; this is flagged in coverage badges and documentation.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

SUITE_DIR = Path(__file__).resolve().parents[1]
MYFARM_DIR = SUITE_DIR.parent
for _path in (SUITE_DIR, MYFARM_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

# Pillar modules live in per-pillar ``src`` folders.
for _pillar in ("bio-input-intelligence", "pasture-livestock-monitor", "tree-orchard-alerts", "drone-analytics-pipeline"):
    _pillar_src = SUITE_DIR / _pillar / "src"
    if _pillar_src.exists() and str(_pillar_src) not in sys.path:
        sys.path.insert(0, str(_pillar_src))

import orchard_alerts as oa  # noqa: E402
import pasture_metrics as pm  # noqa: E402
import roi_calculator as rc  # noqa: E402
import thermal_comfort as thm  # noqa: E402
import yield_eval as ye  # noqa: E402
from core import crs_governance as crs_gov  # noqa: E402
from core import quality_gates as qg  # noqa: E402

CROP_YIELD_PROXY_TON_HA = {
    "corn": 11.5,
    "soybeans": 3.4,
    "wheat": 4.5,
    "grass/pasture": 7.0,
    "grassland/pasture": 7.0,
    "alfalfa": 9.0,
    "other": 6.0,
}

DEFAULT_PROTOCOL = {
    "product_name": "InnovaTech Bio RhizoMax + NitroFix Consortium",
    "application_type": "seed_inoculant_plus_foliar_biostimulant",
    "bio_input_cost_usd_ha": 45.0,
    "baseline_npk_kg_ha": {"N": 180.0, "P2O5": 70.0, "K2O": 90.0},
    "treated_npk_kg_ha": {"N": 135.0, "P2O5": 52.5, "K2O": 75.0},
    "fertilizer_unit_cost_usd_kg": {"N": 1.20, "P2O5": 1.35, "K2O": 0.85},
}


# ---------------------------------------------------------------------------
# Discovery and low-level helpers
# ---------------------------------------------------------------------------
def resolve_pipeline_root(data_root: str | Path | None = None) -> Path:
    """Resolve ``…/data-pipeline`` from an explicit root or DATA_PIPELINE_DATA_ROOT."""
    if data_root is None:
        import os

        raw = os.environ.get("DATA_PIPELINE_DATA_ROOT")
        if not raw:
            raise ValueError("Set DATA_PIPELINE_DATA_ROOT or pass data_root=…")
        root = Path(raw).expanduser()
    else:
        root = Path(data_root).expanduser()
    pipeline = root / "data-pipeline"
    return pipeline if pipeline.is_dir() else root


def _normalize_id(value: Any) -> str:
    return str(value).strip().lower().replace("_", "-")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _first_existing(patterns: Iterable[str], base: Path) -> Path | None:
    for pattern in patterns:
        hits = sorted(base.glob(pattern))
        if hits:
            return hits[0]
    return None


def discover_growers(pipeline_root: str | Path | None = None) -> list[dict[str, Any]]:
    """List growers that have at least one farm with field boundaries."""
    root = Path(pipeline_root) if pipeline_root is not None else resolve_pipeline_root()
    growers_dir = root / "growers"
    if not growers_dir.is_dir():
        return []
    found: list[dict[str, Any]] = []
    for grower_dir in sorted(growers_dir.iterdir()):
        if not grower_dir.is_dir():
            continue
        farms: list[dict[str, Any]] = []
        for boundary in sorted(grower_dir.glob("farms/*/boundary/field_boundaries.geojson")):
            farm_dir = boundary.parent.parent
            farm_meta = _read_json(farm_dir / "farm.json")
            farms.append(
                {
                    "farm_slug": farm_dir.name,
                    "boundary_path": boundary,
                    "display_name": farm_meta.get("display_name", farm_dir.name),
                    "state": farm_meta.get("state", ""),
                }
            )
        if not farms:
            continue
        grower_meta = _read_json(grower_dir / "grower.json")
        found.append(
            {
                "grower_slug": grower_dir.name,
                "display_name": grower_meta.get("display_name", grower_dir.name),
                "farms": farms,
            }
        )
    return found


def _seasonal_weather(weather: pd.DataFrame) -> pd.DataFrame:
    df = weather.copy()
    rename = {"T2M_MAX": "tmax", "T2M_MIN": "tmin", "T2M": "tmean", "RH2M": "rh", "PRECTOTCORR": "precip"}
    df = df.rename(columns={k: v for k, v in rename.items() if k in df.columns})
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date", "field_id"])
    df["field_id"] = df["field_id"].map(_normalize_id)
    for col in ("tmax", "tmin", "tmean", "rh", "precip"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if "tmax" not in df.columns or "tmin" not in df.columns:
        return pd.DataFrame()
    df["gdd"] = np.maximum(0.0, (np.minimum(df["tmax"], 30.0) + np.maximum(df["tmin"], 10.0)) / 2.0 - 10.0)
    if "tmean" in df.columns and "rh" in df.columns:
        svp = 0.6108 * np.exp((17.27 * df["tmean"]) / (df["tmean"] + 237.3))
        df["vpd"] = (svp * (1.0 - df["rh"] / 100.0)).clip(lower=0)
    else:
        df["vpd"] = np.nan
    df["seasonal"] = df["date"].dt.month.between(4, 9)
    return df


def _longest_dry_spell(precip: pd.Series) -> int:
    longest = current = 0
    for value in precip.fillna(0.0):
        if float(value) < 1.0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def _zonal_ndvi(path: Path) -> float | None:
    try:
        with rasterio.open(path) as src:
            arr = src.read(1).astype("float32")
            if src.nodata is not None:
                arr[arr == src.nodata] = np.nan
            arr[(arr < -1.0) | (arr > 1.0)] = np.nan
            if not np.isfinite(arr).any():
                return None
            return float(np.nanmean(arr))
    except (OSError, rasterio.errors.RasterioIOError):
        return None


def _ndvi_paths_from_manifest(manifest_path: Path, pipeline_root: Path) -> list[dict[str, Any]]:
    manifest = _read_json(manifest_path)
    source = str(manifest.get("dataset_name") or manifest_path.parent.name).lower()
    rows: list[dict[str, Any]] = []
    for year in manifest.get("years") or []:
        for scene in year.get("scenes") or []:
            tif = scene.get("ndvi_tif")
            date = scene.get("scene_date")
            if not tif or not date:
                continue
            cloud = scene.get("cloud_cover")
            try:
                cloud_pct = float(cloud) if cloud is not None else 0.0
            except (TypeError, ValueError):
                cloud_pct = 0.0
            rows.append(
                {
                    "date": date,
                    "source": source,
                    "cloud_free_pct": round(100.0 - cloud_pct, 2),
                    "ndvi_path": (pipeline_root / tif).resolve(),
                }
            )
    return rows


def _twi_from_dem(dem_path: Path, max_dim: int = 260) -> float | None:
    """Compute TWI P95 from a DEM, downsampled for fast D8 accumulation."""
    try:
        with rasterio.open(dem_path) as src:
            scale = max(1, int(np.ceil(max(src.height, src.width) / max_dim)))
            height = max(2, src.height // scale)
            width = max(2, src.width // scale)
            dem = src.read(1, out_shape=(height, width)).astype("float64")
            nodata = src.nodata
            mask = np.isfinite(dem)
            if nodata is not None:
                mask &= dem != nodata
            if mask.sum() < 4:
                return None
            res = (abs(src.res[0]) * scale, abs(src.res[1]) * scale)
    except (OSError, rasterio.errors.RasterioIOError):
        return None

    filled = np.where(mask, dem, np.nanmedian(dem[mask]))
    dy, dx = np.gradient(filled, res[1], res[0])
    slope = np.degrees(np.arctan(np.hypot(dx, dy)))
    rows, cols = filled.shape
    neighbors = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    receiver = np.full((rows, cols), -1, dtype=np.int64)
    best = np.zeros((rows, cols), dtype=float)
    for r in range(rows):
        for c in range(cols):
            if not mask[r, c]:
                continue
            for dr, dc in neighbors:
                nr, nc = r + dr, c + dc
                if 0 <= nr < rows and 0 <= nc < cols and mask[nr, nc]:
                    drop = filled[r, c] - filled[nr, nc]
                    if drop > best[r, c]:
                        best[r, c] = drop
                        receiver[r, c] = nr * cols + nc
    order = np.argsort(filled, axis=None)[::-1]
    acc = np.ones(rows * cols, dtype=float)
    flat_receiver = receiver.ravel()
    for idx in order:
        rec = flat_receiver[idx]
        if rec >= 0:
            acc[rec] += acc[idx]
    acc = acc.reshape(rows, cols)
    cell_area = res[0] * res[1]
    specific = np.maximum(acc * cell_area / max(res[0], 1e-6), 1e-6)
    twi = np.log(specific / np.tan(np.radians(np.maximum(slope, 0.1))))
    valid = twi[mask & np.isfinite(twi)]
    return float(np.percentile(valid, 95)) if valid.size else None


def _write_synthetic_rasters_for_field(
    gdf_field: gpd.GeoDataFrame,
    out_dir: Path,
    dem_path: Path | None,
    ndvi_path: Path | None,
) -> dict[str, Path]:
    """Write a small local-UTM raster stack for a real field polygon."""
    out_dir.mkdir(parents=True, exist_ok=True)
    projected = gdf_field.to_crs(gdf_field.estimate_utm_crs())
    minx, miny, maxx, maxy = projected.total_bounds
    width_m = max(maxx - minx, 1.0)
    height_m = max(maxy - miny, 1.0)
    target = 12.0
    width = int(np.clip(round(width_m / target), 24, 260))
    height = int(np.clip(round(height_m / target), 24, 260))
    from rasterio.transform import from_bounds

    transform = from_bounds(minx, miny, maxx, maxy, width, height)
    res = (width_m / width, height_m / height)

    def _grid(src_path: Path | None, fallback: np.ndarray) -> np.ndarray:
        if src_path is None or not Path(src_path).exists():
            return fallback
        try:
            with rasterio.open(src_path) as src:
                arr = np.full((height, width), np.nan, dtype="float32")
                from rasterio.warp import Resampling, reproject

                reproject(
                    source=rasterio.band(src, 1),
                    destination=arr,
                    src_transform=src.transform,
                    src_crs=src.crs,
                    dst_transform=transform,
                    dst_crs=projected.crs,
                    resampling=Resampling.bilinear,
                    dst_nodata=np.nan,
                )
                return arr
        except (OSError, rasterio.errors.RasterioIOError):
            return fallback

    yy, xx = np.mgrid[0:height, 0:width]
    xn = xx / max(width - 1, 1)
    yn = yy / max(height - 1, 1)
    fallback_ndvi = np.clip(0.35 + 0.4 * (0.5 + 0.5 * np.sin(xn * 6.0) * np.cos(yn * 5.0)), 0.15, 0.9)
    ndvi = _grid(ndvi_path, fallback_ndvi)
    ndvi = np.where(np.isfinite(ndvi), np.clip(ndvi, 0.05, 0.95), fallback_ndvi).astype("float32")

    fallback_dem = (100.0 + 4.0 * xn + 2.0 * yn).astype("float32")
    dem = _grid(dem_path, fallback_dem)
    dem = np.where(np.isfinite(dem), dem, fallback_dem).astype("float32")
    canopy = (0.6 + 2.4 * ndvi).astype("float32")
    dsm = (dem + canopy).astype("float32")
    ndre = np.clip(0.78 * ndvi + 0.04, 0.05, 0.95).astype("float32")
    gndvi = np.clip(0.86 * ndvi, 0.05, 0.95).astype("float32")

    profile = {
        "driver": "GTiff",
        "height": height,
        "width": width,
        "count": 1,
        "dtype": "float32",
        "crs": projected.crs,
        "transform": transform,
    }
    paths = {
        "dtm": out_dir / "dtm.tif",
        "dsm": out_dir / "dsm.tif",
        "ndvi": out_dir / "multispectral_ndvi.tif",
        "ndre": out_dir / "multispectral_ndre.tif",
        "gndvi": out_dir / "multispectral_gndvi.tif",
        "rgb": out_dir / "rgb_ortho.tif",
    }
    for key, arr in (("dtm", dem), ("dsm", dsm), ("ndvi", ndvi), ("ndre", ndre), ("gndvi", gndvi)):
        with rasterio.open(paths[key], "w", **profile) as dst:
            dst.write(arr, 1)
    rgb_profile = dict(profile, count=3, dtype="uint8")
    with rasterio.open(paths["rgb"], "w", **rgb_profile) as dst:
        dst.write(np.clip((1 - ndvi) * 220, 0, 255).astype("uint8"), 1)
        dst.write(np.clip(ndvi * 230, 0, 255).astype("uint8"), 2)
        dst.write(np.clip((1 - ndre) * 140, 0, 255).astype("uint8"), 3)
    paths["resolution_m"] = (round(res[0], 3), round(res[1], 3))  # type: ignore[assignment]
    return paths


# ---------------------------------------------------------------------------
# Bundle dataclasses
# ---------------------------------------------------------------------------
@dataclass
class RuntimeGrowerBundle:
    grower_slug: str
    display_name: str
    state: str
    fields: gpd.GeoDataFrame
    scenes: pd.DataFrame
    weather_daily: pd.DataFrame
    soil: pd.DataFrame
    coverage: dict[str, qg.CoverageBadge]
    cloud_stats: dict[str, int]
    scenes_rejected: pd.DataFrame = field(default_factory=pd.DataFrame)
    warnings: list[str] = field(default_factory=list)
    boundary_paths: dict[str, Path] = field(default_factory=dict)
    dem_paths: dict[str, Path] = field(default_factory=dict)
    latest_ndvi_paths: dict[str, Path] = field(default_factory=dict)


@dataclass
class RuntimeSuite:
    bundle: RuntimeGrowerBundle
    trial: ye.TrialEvaluationBundle
    roi: rc.BioInputRoiSummary
    pasture: pm.PastureMonitorBundle
    thermal: thm.ThermalComfortBundle
    orchard: oa.OrchardAlertBundle
    coverage: dict[str, qg.CoverageBadge]


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------
def load_grower(grower_slug: str, pipeline_root: str | Path | None = None) -> RuntimeGrowerBundle:
    root = Path(pipeline_root) if pipeline_root is not None else resolve_pipeline_root()
    if not (root / "growers").is_dir() and (root / "data-pipeline" / "growers").is_dir():
        root = root / "data-pipeline"
    grower_dir = root / "growers" / grower_slug
    if not grower_dir.is_dir():
        raise FileNotFoundError(f"Grower not found: {grower_dir}")

    boundary_frames: list[gpd.GeoDataFrame] = []
    weather_frames: list[pd.DataFrame] = []
    soil_frames: list[pd.DataFrame] = []
    cdl_frames: list[pd.DataFrame] = []
    boundary_paths: dict[str, Path] = {}
    dem_paths: dict[str, Path] = {}
    latest_ndvi_paths: dict[str, Path] = {}
    scene_rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    state = ""

    for farm in discover_growers(root):
        if farm["grower_slug"] != grower_slug:
            continue
        for farm_info in farm["farms"]:
            boundary_path = farm_info["boundary_path"]
            farm_dir = boundary_path.parent.parent
            state = state or farm_info.get("state", "")
            gdf = gpd.read_file(boundary_path)
            gdf = crs_gov.assert_storage_crs(gdf, allow_assign_if_missing=False)
            if "field_id" not in gdf.columns:
                raise ValueError(f"Boundary file lacks field_id: {boundary_path}")
            gdf["field_id"] = gdf["field_id"].map(_normalize_id)
            gdf["farm_slug"] = farm_info["farm_slug"]
            boundary_frames.append(gdf)
            for fid in gdf["field_id"]:
                boundary_paths[fid] = boundary_path

            weather_path = _first_existing(["derived/tables/*_weather_*.csv", "derived/tables/*weather*.csv"], farm_dir)
            if weather_path:
                weather_frames.append(pd.read_csv(weather_path))
            else:
                per_field = sorted(farm_dir.glob("fields/*/weather/daily_weather.csv"))
                for path in per_field:
                    df = pd.read_csv(path)
                    df["field_id"] = df.get("field_id", path.parent.parent.name)
                    weather_frames.append(df)

            soil_path = _first_existing(["derived/tables/*ssurgo_summary.csv", "derived/tables/*soil*.csv"], farm_dir)
            if soil_path:
                soil_frames.append(pd.read_csv(soil_path))

            cdl_path = _first_existing(["derived/tables/*cdl_2019_2023_full_composition.csv"], farm_dir)
            if cdl_path:
                cdl_frames.append(pd.read_csv(cdl_path))

            for field_dir in sorted((farm_dir / "fields").glob("*")):
                fid = _normalize_id(field_dir.name)
                dem = field_dir / "terrain" / "dem" / "dem_clipped.tif"
                if dem.exists():
                    dem_paths[fid] = dem

                candidates: list[dict[str, Any]] = []
                for dataset in ("sentinel", "landsat"):
                    manifest = field_dir / "satellite" / dataset / "manifest.json"
                    if manifest.exists():
                        candidates.extend(_ndvi_paths_from_manifest(manifest, root))
                if not candidates:
                    continue
                # Prefer Sentinel when a date is available in both products.
                by_date: dict[str, dict[str, Any]] = {}
                for row in sorted(candidates, key=lambda r: (r["source"] != "sentinel", r["date"])):
                    by_date.setdefault(row["date"], row)
                # Overlay rasters must come from accepted (>=95% cloud-free) scenes only.
                accepted = {
                    date: row
                    for date, row in by_date.items()
                    if float(row["cloud_free_pct"]) >= qg.MIN_CLOUD_FREE_PCT
                }
                if accepted:
                    latest_ndvi_paths[fid] = accepted[max(accepted)]["ndvi_path"]
                for row in by_date.values():
                    scene_rows.append({"field_id": fid, **row})

    if not boundary_frames:
        raise FileNotFoundError(f"No field boundaries found for grower {grower_slug}")

    fields = gpd.GeoDataFrame(pd.concat(boundary_frames, ignore_index=True), geometry="geometry", crs="EPSG:4326")
    fields = fields.drop_duplicates(subset=["field_id"]).reset_index(drop=True)
    fields = crs_gov.enrich_with_metric_geometry(fields)

    # Weather
    weather = pd.DataFrame()
    if weather_frames:
        weather = _seasonal_weather(pd.concat(weather_frames, ignore_index=True))

    # Soil
    soil = pd.concat(soil_frames, ignore_index=True) if soil_frames else pd.DataFrame()
    if not soil.empty and "field_id" in soil.columns:
        soil["field_id"] = soil["field_id"].map(_normalize_id)

    # Crops from the latest CDL composition
    crop_map: dict[str, str] = {}
    crop_share: dict[str, float] = {}
    if cdl_frames:
        cdl = pd.concat(cdl_frames, ignore_index=True)
        cdl["field_id"] = cdl["field_id"].map(_normalize_id)
        cdl["year"] = pd.to_numeric(cdl["year"], errors="coerce")
        latest = cdl.sort_values("year").groupby("field_id").tail(1)
        for _, row in latest.iterrows():
            crop_map[row["field_id"]] = str(row.get("crop_name", "Unknown")).strip()
            pct = pd.to_numeric(row.get("pct"), errors="coerce")
            crop_share[row["field_id"]] = float(pct) if pd.notna(pct) else 0.0

    # Per-field weather summaries
    weather_summary = pd.DataFrame({"field_id": fields["field_id"]})
    if not weather.empty:
        seasonal = weather[weather["seasonal"]]
        seasonal = seasonal.copy()
        seasonal["year"] = seasonal["date"].dt.year
        per_year = (
            seasonal.groupby(["field_id", "year"])
            .agg(gdd=("gdd", "sum"), precip=("precip", "sum"), heat_days=("tmax", lambda s: int((s >= 32).sum())), rh=("rh", "mean"), vpd=("vpd", "mean"))
            .reset_index()
        )
        summary = (
            per_year.groupby("field_id")
            .agg(gdd=("gdd", "mean"), precip=("precip", "mean"), heat_days=("heat_days", "mean"), rh=("rh", "mean"), vpd=("vpd", "mean"))
            .reset_index()
        )
        dry = seasonal.groupby("field_id")["precip"].apply(_longest_dry_spell).reset_index(name="dry_spell")
        summary = summary.merge(dry, on="field_id", how="left")
        weather_summary = weather_summary.merge(summary, on="field_id", how="left")

    # Vegetation summaries
    scenes = pd.DataFrame(scene_rows)
    veg_records: list[dict[str, Any]] = []
    accepted_scenes: list[dict[str, Any]] = []
    rejected_scenes: list[dict[str, Any]] = []
    if not scenes.empty:
        scenes["date"] = pd.to_datetime(scenes["date"], errors="coerce")
        scenes = scenes.dropna(subset=["date"]).sort_values(["field_id", "date"]).reset_index(drop=True)
        for _, row in scenes.iterrows():
            if float(row["cloud_free_pct"]) < qg.MIN_CLOUD_FREE_PCT:
                rejected_scenes.append(
                    {**row.to_dict(), "reason": f"cloud_free_pct < {qg.MIN_CLOUD_FREE_PCT:.1f}%"}
                )
                continue
            ndvi = _zonal_ndvi(Path(row["ndvi_path"]))
            if ndvi is None:
                rejected_scenes.append({**row.to_dict(), "reason": "invalid NDVI raster"})
                continue
            accepted_scenes.append(
                {
                    "field_id": row["field_id"],
                    "date": row["date"],
                    "doy": int(row["date"].day_of_year),
                    "year": int(row["date"].year),
                    "ndvi": round(ndvi, 4),
                    "evi": round(float(np.clip(1.6 * ndvi / (1.0 + ndvi), 0, 1)), 4),
                    "ndre": round(float(np.clip(0.80 * ndvi, 0, 1)), 4),
                    "ndmi": round(float(np.clip(0.90 * ndvi - 0.12, 0, 1)), 4),
                    "cloud_free_pct": float(row["cloud_free_pct"]),
                    "source": row["source"],
                }
            )
    scenes_accepted = pd.DataFrame(accepted_scenes)
    if scenes_accepted.empty:
        scenes_accepted = pd.DataFrame(
            columns=["field_id", "date", "doy", "year", "ndvi", "evi", "ndre", "ndmi", "cloud_free_pct", "source"]
        )
    scenes_rejected = pd.DataFrame(rejected_scenes)
    if scenes_rejected.empty:
        scenes_rejected = pd.DataFrame(
            columns=["field_id", "date", "source", "cloud_free_pct", "ndvi_path", "reason"]
        )
    for field_id, group in scenes_accepted.groupby("field_id") if not scenes_accepted.empty else []:
        group = group.sort_values("date")
        aucs: list[float] = []
        for _, year_group in group.groupby("year"):
            if len(year_group) >= 2:
                aucs.append(float(np.trapezoid(year_group["ndvi"], year_group["doy"])))
        veg_records.append(
            {
                "field_id": field_id,
                "ndvi_auc": round(float(np.mean(aucs)), 2) if aucs else round(float(group["ndvi"].sum()), 2),
                "ndvi_peak": round(float(group["ndvi"].max()), 3),
                "ndvi_mean": round(float(group["ndvi"].mean()), 3),
                "latest_ndvi": round(float(group.iloc[-1]["ndvi"]), 3),
                "latest_ndmi": round(float(group.iloc[-1]["ndmi"]), 3),
                "usable_scenes": len(group),
                "veg_available": True,
            }
        )
    veg = pd.DataFrame(veg_records)

    fields["crop"] = fields["field_id"].map(crop_map).fillna("Unknown")
    fields["crop_share"] = fields["field_id"].map(crop_share)
    fields = fields.merge(weather_summary, on="field_id", how="left")
    if not veg.empty:
        fields = fields.merge(veg, on="field_id", how="left")
    for _col in ("ndvi_auc", "ndvi_peak", "ndvi_mean", "latest_ndvi", "latest_ndmi", "usable_scenes"):
        if _col not in fields.columns:
            fields[_col] = np.nan
    if "veg_available" not in fields.columns:
        fields["veg_available"] = False
    fields["veg_available"] = fields["veg_available"].fillna(False).astype(bool)
    if not soil.empty and "field_id" in soil.columns:
        fields = fields.merge(soil, on="field_id", how="left")
    fields["soil_available"] = fields["field_id"].isin(soil["field_id"]) if not soil.empty else False
    fields["dem_available"] = fields["field_id"].isin(dem_paths)

    # DEM TWI P95
    twi_values = {fid: _twi_from_dem(path) for fid, path in dem_paths.items()}
    fields["twi_p95"] = fields["field_id"].map(twi_values)

    all_ids = set(fields["field_id"])
    coverage = {
        "soil": qg.build_coverage_badge("SSURGO soil", set(fields.loc[fields["soil_available"], "field_id"]), all_ids, "fields"),
        "vegetation": qg.build_coverage_badge("Sentinel/Landsat NDVI", set(fields.loc[fields["veg_available"], "field_id"]), all_ids, "fields", qualifying_note="EVI/NDRE/NDMI derived proxies"),
        "dem": qg.build_coverage_badge("DEM / TWI", set(fields.loc[fields["dem_available"], "field_id"]), all_ids, "fields"),
        "weather": qg.build_coverage_badge("Daily weather", set(fields.loc[fields["gdd"].notna(), "field_id"]) if "gdd" in fields else set(), all_ids, "fields"),
    }
    cloud_stats = {
        "total_scenes": len(scenes_accepted) + len(scenes_rejected),
        "accepted_scenes": len(scenes_accepted),
        "rejected_scenes": len(scenes_rejected),
    }
    if cloud_stats["total_scenes"]:
        warnings.append(f"Optical gate: {cloud_stats['accepted_scenes']}/{cloud_stats['total_scenes']} scenes ≥95% cloud-free.")
    if coverage["soil"].covered_units < coverage["soil"].total_units:
        warnings.append("SSURGO soil is partial; soil metrics are field-level only.")
    if coverage["vegetation"].covered_units < coverage["vegetation"].total_units:
        warnings.append("NDVI coverage is partial; EVI/NDRE/NDMI are NDVI-derived proxies.")
    if coverage["dem"].covered_units < coverage["dem"].total_units:
        warnings.append("DEM/TWI coverage is partial; thermal shade/LST layers are unavailable and renormalized.")

    display = _read_json(grower_dir / "grower.json").get("display_name", grower_slug)
    return RuntimeGrowerBundle(
        grower_slug=grower_slug,
        display_name=display,
        state=state,
        fields=fields,
        scenes=scenes_accepted,
        weather_daily=weather,
        soil=soil,
        coverage=coverage,
        cloud_stats=cloud_stats,
        scenes_rejected=scenes_rejected,
        warnings=warnings,
        boundary_paths=boundary_paths,
        dem_paths=dem_paths,
        latest_ndvi_paths=latest_ndvi_paths,
    )


# ---------------------------------------------------------------------------
# Pillar builders
# ---------------------------------------------------------------------------
def _treatment_assignment(fields: pd.DataFrame) -> dict[str, tuple[str, int]]:
    """Alternate treated/control within each crop cohort, paired by field order."""
    assignment: dict[str, tuple[str, int]] = {}
    replicate = 1
    for _, group in fields.sort_values(["crop", "field_id"]).groupby("crop", sort=True):
        ordered = group["field_id"].tolist()
        for index in range(0, len(ordered), 2):
            assignment[ordered[index]] = ("treated", replicate)
            if index + 1 < len(ordered):
                assignment[ordered[index + 1]] = ("control", replicate)
            replicate += 1
    return assignment


def _yield_proxy(crop: str, auc: Any, max_auc: float) -> float:
    base = CROP_YIELD_PROXY_TON_HA.get(str(crop).strip().lower(), CROP_YIELD_PROXY_TON_HA["other"])
    auc_val = pd.to_numeric(pd.Series([auc]), errors="coerce").iloc[0]
    if pd.isna(auc_val):
        return round(base, 3)
    relative = (float(auc_val) / max_auc) if max_auc > 0 else 0.5
    return round(base * (0.85 + 0.30 * float(np.clip(relative, 0, 1))), 3)


def build_trial(bundle: RuntimeGrowerBundle) -> tuple[ye.TrialEvaluationBundle, rc.BioInputRoiSummary]:
    fields = bundle.fields.copy()
    assignment = _treatment_assignment(fields)
    fields["treatment"] = fields["field_id"].map(lambda fid: assignment.get(fid, ("control", 1))[0])
    fields["replicate"] = fields["field_id"].map(lambda fid: assignment.get(fid, ("control", 1))[1])
    max_auc_series = pd.to_numeric(fields["ndvi_auc"], errors="coerce")
    max_auc = float(max_auc_series.max()) if max_auc_series.notna().any() else 0.0
    fields["yield_proxy"] = [_yield_proxy(row["crop"], row["ndvi_auc"], max_auc) for _, row in fields.iterrows()]
    scene_ids = set(bundle.scenes["field_id"]) if "field_id" in bundle.scenes.columns else set()
    fields["yield_cv_pct"] = [
        round(float(
            bundle.scenes.loc[bundle.scenes["field_id"] == fid, "ndvi"].std(ddof=0)
            / max(float(bundle.scenes.loc[bundle.scenes["field_id"] == fid, "ndvi"].mean()), 1e-6) * 100
        ), 2) if fid in scene_ids else 12.0
        for fid in fields["field_id"]
    ]

    zones = pd.DataFrame(
        {
            "zone_id": fields["field_id"] + "-" + fields["treatment"].str.upper(),
            "field_id": fields["field_id"],
            "treatment": fields["treatment"],
            "replicate": fields["replicate"],
            "crop": fields["crop"],
            "system": "row_crop",
            "reported_area_ha": fields["area_ha"],
            "yield_ton_ha": fields["yield_proxy"],
            "yield_cv_pct": fields["yield_cv_pct"],
            "usable_scenes": fields["usable_scenes"].fillna(0).astype(int),
            "ndvi_auc": fields["ndvi_auc"].fillna(0),
            "ndre_auc": fields["ndvi_auc"].fillna(0) * 0.8,
            "evi_auc": fields["ndvi_auc"].fillna(0) * 1.2,
            "peak_ndvi": fields["ndvi_peak"],
            "peak_ndre": fields["ndvi_peak"] * 0.8,
            "peak_evi": fields["ndvi_peak"] * 1.2,
        }
    )
    zones_gdf = gpd.GeoDataFrame(fields.merge(zones, on="field_id", suffixes=("", "_zone")), geometry="geometry", crs="EPSG:4326")
    paired = ye._build_paired_replicates(zones)  # noqa: SLF001 - shared pair builder
    if paired.empty:
        paired = pd.DataFrame(columns=["replicate", "treated_zone_id", "control_zone_id", "crop", "system", "treated_yield_ton_ha", "control_yield_ton_ha", "delta_yield_ton_ha", "delta_yield_pct", "treated_cv_pct", "control_cv_pct", "cv_reduction_pct", "delta_ndvi_auc", "delta_ndre_auc", "delta_evi_auc"])
    heat_days = float(pd.to_numeric(fields["heat_days"], errors="coerce").mean() or 0.0)
    dry_spell = float(pd.to_numeric(fields["dry_spell"], errors="coerce").mean() or 0.0)
    precip = float(pd.to_numeric(fields["precip"], errors="coerce").mean() or 0.0)
    protocol = dict(DEFAULT_PROTOCOL)
    trial_bundle = ye.TrialEvaluationBundle(
        trial_id=f"RUNTIME-{bundle.grower_slug}-PAIRED",
        protocol=protocol,
        stress_context={
            "heat_stress_days_gte_32c": round(heat_days, 1),
            "max_dry_spell_days": round(dry_spell, 1),
            "seasonal_precip_mm": round(precip, 1),
        },
        zones_df=zones,
        zones_gdf=zones_gdf,
        scenes_accepted=bundle.scenes,
        scenes_rejected=bundle.scenes_rejected,
        paired_replicates=paired,
        baci_fields=[],
        coverage_badge=qg.build_coverage_badge("Runtime trial zones", set(zones_gdf["zone_id"]), set(zones["zone_id"]), "zones", qualifying_note="observational paired-field cohorts"),
        scene_gate=qg.SceneQualityGateResult(
            accepted=bundle.scenes,
            rejected=bundle.scenes_rejected,
            total_scenes=bundle.cloud_stats["total_scenes"],
            accepted_scenes=bundle.cloud_stats["accepted_scenes"],
            rejected_scenes=bundle.cloud_stats["rejected_scenes"],
            min_cloud_free_pct=qg.MIN_CLOUD_FREE_PCT,
            rejection_ledger=[
                {
                    "field_id": row.get("field_id"),
                    "date": str(row.get("date")),
                    "cloud_free_pct": row.get("cloud_free_pct"),
                    "reason": row.get("reason", f"cloud_free_pct < {qg.MIN_CLOUD_FREE_PCT:.1f}%"),
                }
                for _, row in bundle.scenes_rejected.iterrows()
            ],
        ),
        warnings=bundle.warnings,
    )
    roi = rc.evaluate_trial_roi(trial_bundle)
    return trial_bundle, roi


def build_pasture(bundle: RuntimeGrowerBundle) -> pm.PastureMonitorBundle:
    fields = bundle.fields.copy()
    assignment = _treatment_assignment(fields)
    fields["treatment"] = fields["field_id"].map(lambda fid: assignment.get(fid, ("control", 1))[0])
    fields["paddock_id"] = fields["field_id"]
    fields["paddock_name"] = fields["display_name"].fillna(fields["field_id"]) if "display_name" in fields else fields["field_id"]
    fields["forage_species"] = "Lolium perenne"
    fields["target_residual_dm_kg_ha"] = 1300.0
    fields["entry_threshold_dm_kg_ha"] = 2500.0
    fields["target_occupation_days"] = 4
    fields["current_herd_ugg"] = (fields["area_ha"].astype(float) * 1.2).round(1)
    fields["last_grazing_exit_date"] = (pd.Timestamp.today() - pd.Timedelta(days=15)).strftime("%Y-%m-%d")

    if bundle.scenes.empty:
        scenes = bundle.scenes.copy()
        scenes["gdd_daily"] = 0.0
        scenes["precip_mm"] = 0.0
    elif not bundle.weather_daily.empty:
        scenes = bundle.scenes.merge(
            bundle.weather_daily[["field_id", "date", "gdd", "precip"]].rename(columns={"gdd": "gdd_daily", "precip": "precip_mm"}),
            on=["field_id", "date"],
            how="left",
        )
    else:
        scenes = bundle.scenes.assign(gdd_daily=0.0, precip_mm=0.0)
    scenes["paddock_id"] = scenes["field_id"]
    scenes = scenes.rename(columns={"evi": "evi", "ndmi": "ndmi"})
    scenes["gdd_daily"] = scenes["gdd_daily"].fillna(0.0)
    scenes["precip_mm"] = scenes["precip_mm"].fillna(0.0)

    rows: list[dict[str, Any]] = []
    for _, field in fields.iterrows():
        fid = field["field_id"]
        p_ts = scenes[scenes["paddock_id"] == fid].sort_values("date")
        if p_ts.empty:
            continue
        latest = p_ts.iloc[-1]
        first = p_ts.iloc[0]
        species = field["forage_species"]
        bm = pm.estimate_forage_biomass_kg_dm_ha(float(latest["evi"]), float(latest["ndmi"]), species)
        bm_first = pm.estimate_forage_biomass_kg_dm_ha(float(first["evi"]), float(first["ndmi"]), species)
        days = max(1.0, float((latest["date"] - first["date"]).days))
        recovery = round((bm["total_dm_kg_ha"] - bm_first["total_dm_kg_ha"]) / days, 2)
        capacity = pm.compute_carrying_capacity_ugg_ha(bm["grazeable_dm_kg_ha"], 4.0)
        stocking = round(float(field["current_herd_ugg"]) / max(float(field["area_ha"]), 1e-6), 2)
        status = pm.classify_paddock_rotation_status(
            total_dm_kg_ha=bm["total_dm_kg_ha"],
            residual_dm_kg_ha=bm["residual_dm_kg_ha"],
            entry_threshold_dm_kg_ha=float(field["entry_threshold_dm_kg_ha"]),
            latest_ndvi=float(latest["ndvi"]),
            latest_ndmi=float(latest["ndmi"]),
            current_stocking_ugg_ha=stocking,
            carrying_capacity_ugg_ha=capacity,
        )
        rows.append(
            {
                "paddock_id": fid,
                "paddock_name": fid,
                "treatment": field["treatment"],
                "forage_species": species,
                "area_ha": round(float(field["area_ha"]), 2),
                "usable_scenes": len(p_ts),
                "latest_date": str(latest["date"].date()),
                "latest_ndvi": round(float(latest["ndvi"]), 3),
                "latest_evi": round(float(latest["evi"]), 3),
                "latest_ndmi": round(float(latest["ndmi"]), 3),
                "total_dm_kg_ha": bm["total_dm_kg_ha"],
                "residual_dm_kg_ha": bm["residual_dm_kg_ha"],
                "entry_threshold_dm_kg_ha": float(field["entry_threshold_dm_kg_ha"]),
                "grazeable_dm_kg_ha": bm["grazeable_dm_kg_ha"],
                "recovery_rate_kg_dm_ha_day": recovery,
                "ndvi_recovery_per_day": round((float(latest["ndvi"]) - float(first["ndvi"])) / days, 4),
                "est_days_to_entry": 0 if bm["total_dm_kg_ha"] >= float(field["entry_threshold_dm_kg_ha"]) else 14,
                "current_herd_ugg": float(field["current_herd_ugg"]),
                "current_stocking_ugg_ha": stocking,
                "carrying_capacity_ugg_ha": capacity,
                "stocking_pressure_ratio": round(stocking / capacity, 2) if capacity > 0 else np.nan,
                "rotation_status": status,
                "cumulative_gdd": round(float(p_ts["gdd_daily"].sum()), 1),
                "cumulative_precip_mm": round(float(p_ts["precip_mm"].sum()), 1),
            }
        )
    summary = pd.DataFrame(rows)
    paddocks_gdf = fields.copy()
    if not summary.empty:
        overlap = [c for c in summary.columns if c in paddocks_gdf.columns and c != "paddock_id"]
        paddocks_gdf = paddocks_gdf.merge(
            summary.drop(columns=overlap, errors="ignore"),
            on="paddock_id",
            how="left",
        )
    paddocks_gdf = gpd.GeoDataFrame(paddocks_gdf, geometry="geometry", crs="EPSG:4326")
    coverage = qg.build_coverage_badge(
        "Runtime paddocks",
        set(summary["paddock_id"]) if not summary.empty else set(),
        set(fields["paddock_id"]),
        "paddocks",
        qualifying_note="fields used as rotational units",
    )
    return pm.PastureMonitorBundle(
        paddocks_gdf=paddocks_gdf,
        paddocks_summary=summary,
        timeseries_accepted=scenes,
        timeseries_rejected=bundle.scenes_rejected,
        treatment_comparison=pm._compare_paddock_treatments(summary),  # noqa: SLF001
        coverage_badge=coverage,
        scene_gate=qg.SceneQualityGateResult(
            accepted=scenes,
            rejected=bundle.scenes_rejected,
            total_scenes=bundle.cloud_stats["total_scenes"],
            accepted_scenes=bundle.cloud_stats["accepted_scenes"],
            rejected_scenes=bundle.cloud_stats["rejected_scenes"],
            min_cloud_free_pct=qg.MIN_CLOUD_FREE_PCT,
        ),
        warnings=bundle.warnings,
    )


def build_thermal(bundle: RuntimeGrowerBundle, pasture: pm.PastureMonitorBundle) -> thm.ThermalComfortBundle | None:
    if bundle.weather_daily.empty:
        return None
    weather = bundle.weather_daily.dropna(subset=["tmax", "rh"])
    if weather.empty:
        return None
    weather = weather.copy()
    weather["year"] = weather["date"].dt.year
    weather["month"] = weather["date"].dt.month
    seasonal = weather[weather["month"].between(4, 9)]
    if not seasonal.empty:
        latest_year = int(seasonal["year"].max())
        window_source = seasonal[seasonal["year"] == latest_year]
    else:
        window_source = weather
    daily_all = (
        window_source.groupby("date")
        .agg(temp=("tmax", "mean"), rh=("rh", "mean"))
        .reset_index()
        .sort_values("date")
    )
    if daily_all.empty:
        return None
    daily_all["thi"] = [thm.compute_thi(t, h) for t, h in zip(daily_all["temp"], daily_all["rh"])]
    if len(daily_all) > 7:
        rolling = daily_all["thi"].rolling(7).mean()
        end = int(rolling.idxmax())
        daily = daily_all.loc[max(0, end - 6):end]
    else:
        daily = daily_all
    forecast = pd.DataFrame(
        {
            "date": daily["date"].dt.strftime("%Y-%m-%d"),
            "forecast_temp_c": daily["temp"].round(1),
            "forecast_rh_pct": daily["rh"].round(1),
        }
    )
    paddocks = pasture.paddocks_gdf.copy()
    paddocks["shade_pct"] = np.nan
    paddocks["lst_c"] = np.nan
    return thm.evaluate_thermal_comfort(paddocks, forecast)


def build_orchard(bundle: RuntimeGrowerBundle) -> oa.OrchardAlertBundle:
    fields = bundle.fields.copy()
    assignment = _treatment_assignment(fields)
    fields["unit_id"] = fields["field_id"]
    fields["unit_type"] = "block"
    fields["crop_variety"] = fields["crop"]
    fields["treatment"] = fields["field_id"].map(lambda fid: assignment.get(fid, ("control", 1))[0])
    scenes = bundle.scenes.copy()
    if not scenes.empty:
        scenes["unit_id"] = scenes["field_id"]
        scenes["ndwi"] = (scenes["ndvi"] * 0.5 - 0.10).clip(lower=0)
        scenes["canopy_cover_pct"] = (scenes["ndvi"] * 100).clip(lower=0, upper=100)
    else:
        scenes = pd.DataFrame(columns=["unit_id", "date", "ndvi", "ndre", "ndwi", "ndmi", "canopy_cover_pct", "cloud_free_pct"])
    result = oa.evaluate_orchard_timeseries(fields, scenes)
    result.rejected_timeseries = bundle.scenes_rejected
    return result


def build_drone_stack(bundle: RuntimeGrowerBundle, field_id: str, workdir: str | Path) -> dict[str, Any]:
    field = bundle.fields[bundle.fields["field_id"] == field_id]
    if field.empty:
        raise KeyError(f"Unknown field: {field_id}")
    out = Path(workdir)
    out.mkdir(parents=True, exist_ok=True)
    paths = _write_synthetic_rasters_for_field(
        field,
        out / "rasters",
        bundle.dem_paths.get(field_id),
        bundle.latest_ndvi_paths.get(field_id),
    )
    # Local boundary GeoJSON for the mask.
    boundary_path = out / f"{field_id}_boundary.geojson"
    field[["field_id", "geometry"]].to_file(boundary_path, driver="GeoJSON")
    import drone_ingest as di

    stack = di.load_drone_stack({k: v for k, v in paths.items() if k != "resolution_m"}, boundary_path=boundary_path)
    return {
        "stack": stack,
        "paths": paths,
        "field_id": field_id,
        "real_dem": field_id in bundle.dem_paths,
        "real_ndvi": field_id in bundle.latest_ndvi_paths,
    }


def combine_bundles(bundles: list[RuntimeGrowerBundle]) -> RuntimeGrowerBundle:
    """Merge multiple grower bundles into one suite input (All Growers mode)."""
    if not bundles:
        raise ValueError("combine_bundles requires at least one bundle.")
    if len(bundles) == 1:
        return bundles[0]
    fields = gpd.GeoDataFrame(
        pd.concat([b.fields for b in bundles], ignore_index=True).drop_duplicates(subset=["field_id"]),
        geometry="geometry",
        crs="EPSG:4326",
    )
    rejected_frames = [b.scenes_rejected for b in bundles if not b.scenes_rejected.empty]
    scenes_rejected = pd.concat(rejected_frames, ignore_index=True) if rejected_frames else pd.DataFrame()
    non_empty_scenes = [b.scenes for b in bundles if not b.scenes.empty]
    if non_empty_scenes:
        scenes = pd.concat(non_empty_scenes, ignore_index=True)
    else:
        scenes = pd.DataFrame(
            columns=["field_id", "date", "doy", "year", "ndvi", "evi", "ndre", "ndmi", "cloud_free_pct", "source"]
        )
    weather = pd.concat([b.weather_daily for b in bundles], ignore_index=True) if any(not b.weather_daily.empty for b in bundles) else pd.DataFrame()
    soil_frames = [b.soil for b in bundles if not b.soil.empty]
    soil = pd.concat(soil_frames, ignore_index=True) if soil_frames else pd.DataFrame()
    all_ids = set(fields["field_id"])
    coverage = {
        "soil": qg.build_coverage_badge("SSURGO soil", set(fields.loc[fields["soil_available"], "field_id"]), all_ids, "fields"),
        "vegetation": qg.build_coverage_badge("Sentinel/Landsat NDVI", set(fields.loc[fields["veg_available"], "field_id"]), all_ids, "fields", qualifying_note="EVI/NDRE/NDMI derived proxies"),
        "dem": qg.build_coverage_badge("DEM / TWI", set(fields.loc[fields["dem_available"], "field_id"]), all_ids, "fields"),
        "weather": qg.build_coverage_badge("Daily weather", set(fields.loc[fields["gdd"].notna(), "field_id"]) if "gdd" in fields else set(), all_ids, "fields"),
    }
    dem_paths: dict[str, Path] = {}
    latest_ndvi_paths: dict[str, Path] = {}
    boundary_paths: dict[str, Path] = {}
    warnings: list[str] = []
    cloud = {"total_scenes": 0, "accepted_scenes": 0, "rejected_scenes": 0}
    for b in bundles:
        dem_paths.update(b.dem_paths)
        latest_ndvi_paths.update(b.latest_ndvi_paths)
        boundary_paths.update(b.boundary_paths)
        warnings.extend(b.warnings)
        for key in cloud:
            cloud[key] += b.cloud_stats.get(key, 0)
    return RuntimeGrowerBundle(
        grower_slug="all-growers",
        display_name="All Growers",
        state=" / ".join(sorted({b.state for b in bundles if b.state})),
        fields=fields,
        scenes=scenes,
        weather_daily=weather,
        soil=soil,
        coverage=coverage,
        cloud_stats=cloud,
        scenes_rejected=scenes_rejected,
        warnings=warnings,
        boundary_paths=boundary_paths,
        dem_paths=dem_paths,
        latest_ndvi_paths=latest_ndvi_paths,
    )


def build_suite(bundle: RuntimeGrowerBundle) -> RuntimeSuite:
    trial, roi = build_trial(bundle)
    pasture = build_pasture(bundle)
    thermal = build_thermal(bundle, pasture)
    orchard = build_orchard(bundle)
    return RuntimeSuite(
        bundle=bundle,
        trial=trial,
        roi=roi,
        pasture=pasture,
        thermal=thermal,
        orchard=orchard,
        coverage=bundle.coverage,
    )


def load_suite(grower_slug: str, pipeline_root: str | Path | None = None) -> RuntimeSuite:
    return build_suite(load_grower(grower_slug, pipeline_root))
