#!/usr/bin/env python3
"""Runtime loaders and joins for the grower intelligence dashboard.

Reads only existing ``data-pipeline`` artifacts under
``DATA_PIPELINE_DATA_ROOT``. No downloads and no writes to the runtime tree.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.mask import mask as raster_mask

import metrics as m

EPSG_ACRES = "EPSG:5070"
SQ_M_PER_ACRE = 4046.8564224
MIN_NDVI_REL_COVERAGE = 0.35
STATE_BY_FIPS = {
    "17": "IL",
    "19": "IA",
    "31": "NE",
    "20": "KS",
    "27": "MN",
    "29": "MO",
    "38": "ND",
    "46": "SD",
    "55": "WI",
}


@dataclass
class GrowerBundle:
    slug: str
    display_name: str
    state: str
    farms: list[dict[str, Any]]
    fields: gpd.GeoDataFrame
    weather: pd.DataFrame
    seasonal: pd.DataFrame
    cdl: pd.DataFrame
    crop_history: pd.DataFrame
    rotation: pd.DataFrame
    soil: pd.DataFrame
    ndvi_scenes: pd.DataFrame
    ndvi_year_metrics: pd.DataFrame
    ndvi_metrics: pd.DataFrame
    field_metrics: pd.DataFrame
    kpis: dict[str, Any]
    coverage: dict[str, Any]
    data_root: Path
    warnings: list[str] = field(default_factory=list)


def normalize_field_id(value: Any) -> str:
    return str(value).strip().lower().replace("_", "-")


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def resolve_pipeline_root(data_root: str | Path | None = None) -> Path:
    raw = data_root or os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not raw:
        raise SystemExit(
            "DATA_PIPELINE_DATA_ROOT is required (absolute path to the runtime root)"
        )
    root = Path(raw).expanduser().resolve()
    nested = root / "data-pipeline"
    return nested if nested.is_dir() else root


def discover_growers(pipeline_root: Path) -> list[dict[str, Any]]:
    growers_dir = pipeline_root / "growers"
    if not growers_dir.is_dir():
        raise SystemExit(f"no growers directory under {pipeline_root}")
    found: list[dict[str, Any]] = []
    for grower_dir in sorted(path for path in growers_dir.iterdir() if path.is_dir()):
        farms_dir = grower_dir / "farms"
        if not farms_dir.is_dir():
            continue
        farms = [
            farm_dir
            for farm_dir in sorted(path for path in farms_dir.iterdir() if path.is_dir())
            if (farm_dir / "boundary" / "field_boundaries.geojson").exists()
        ]
        if not farms:
            continue
        grower_meta = read_json(grower_dir / "grower.json", {}) or {}
        farm_meta = read_json(farms[0] / "farm.json", {}) or {}
        state = str(farm_meta.get("state") or "").upper()
        display_name = str(
            farm_meta.get("display_name")
            or grower_meta.get("display_name")
            or grower_dir.name
        )
        found.append(
            {
                "slug": grower_dir.name,
                "display_name": display_name,
                "state": state,
                "farms": [farm.name for farm in farms],
                "farm_dirs": farms,
            }
        )
    if not found:
        raise SystemExit(f"no growers with field boundaries under {pipeline_root}")
    return found


def _field_slug_map(farm_dir: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    inventory = farm_dir / "manifests" / "field-inventory.csv"
    if inventory.exists():
        frame = pd.read_csv(inventory)
        if {"field_id", "field_slug"}.issubset(frame.columns):
            for row in frame.itertuples(index=False):
                mapping[normalize_field_id(row.field_id)] = str(row.field_slug)
    fields_dir = farm_dir / "fields"
    if fields_dir.is_dir():
        for child in sorted(path for path in fields_dir.iterdir() if path.is_dir()):
            mapping.setdefault(normalize_field_id(child.name), child.name)
    return mapping


def load_farm_fields(farm_dir: Path, grower_slug: str) -> gpd.GeoDataFrame:
    boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
    if not boundary_path.exists():
        raise FileNotFoundError(boundary_path)
    fields = gpd.read_file(boundary_path)
    if fields.empty:
        raise ValueError(f"empty boundary file: {boundary_path}")
    if fields.crs is None:
        fields = fields.set_crs("EPSG:4326")
    fields = fields.to_crs("EPSG:4326")
    fields["field_key"] = fields["field_id"].map(normalize_field_id)
    fields["field_id"] = fields["field_key"]
    slug_map = _field_slug_map(farm_dir)
    fields["field_slug"] = fields["field_key"].map(
        lambda key: slug_map.get(key, key)
    )

    farm_meta = read_json(farm_dir / "farm.json", {}) or {}
    farm_slug = str(farm_meta.get("farm_slug") or farm_dir.name)
    farm_name = str(farm_meta.get("display_name") or farm_slug)
    state = str(farm_meta.get("state") or "").upper()
    if not state and "state_fips" in fields.columns:
        fips = str(fields["state_fips"].iloc[0]).split(".")[0].zfill(2)
        state = STATE_BY_FIPS.get(fips, "")
    fields["grower_slug"] = grower_slug
    fields["farm_slug"] = farm_slug
    fields["farm_name"] = farm_name
    fields["state"] = state
    if "county_name" not in fields.columns:
        fields["county_name"] = ""

    metric = fields.to_crs(EPSG_ACRES)
    fields["area_acres"] = metric.geometry.area / SQ_M_PER_ACRE
    fields["perimeter_km"] = metric.geometry.length / 1000.0
    fields["compactness"] = np.where(
        fields["perimeter_km"] > 0,
        4.0 * math.pi * (fields["area_acres"] * SQ_M_PER_ACRE)
        / ((fields["perimeter_km"] * 1000.0) ** 2),
        np.nan,
    )
    centroids = metric.geometry.centroid.to_crs("EPSG:4326")
    fields["centroid_lat"] = centroids.y
    fields["centroid_lon"] = centroids.x

    display_names: list[str] = []
    for ordinal, row in enumerate(fields.itertuples(index=False), start=1):
        meta = read_json(farm_dir / "fields" / row.field_slug / "field.json", {}) or {}
        candidate = str(meta.get("display_name") or "").strip()
        if candidate and normalize_field_id(candidate) not in {
            normalize_field_id(row.field_key),
            normalize_field_id(row.field_slug),
        }:
            display_names.append(candidate)
        else:
            display_names.append(f"Field {ordinal}")
    fields["display_name"] = display_names
    return fields


def _weather_table(farm_dir: Path) -> pd.DataFrame:
    tables = sorted((farm_dir / "derived" / "tables").glob("*_weather_*.csv"))
    if tables:
        return pd.read_csv(tables[-1])
    frames: list[pd.DataFrame] = []
    fields_dir = farm_dir / "fields"
    if fields_dir.is_dir():
        for field_dir in sorted(path for path in fields_dir.iterdir() if path.is_dir()):
            path = field_dir / "weather" / "daily_weather.csv"
            if path.exists():
                frame = pd.read_csv(path)
                frame["field_id"] = field_dir.name
                frames.append(frame)
    if not frames:
        raise FileNotFoundError(f"no weather tables under {farm_dir}")
    return pd.concat(frames, ignore_index=True)


def load_weather(farm_dir: Path) -> pd.DataFrame:
    frame = _weather_table(farm_dir)
    required = {"field_id", "date", "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"weather table missing columns: {sorted(missing)}")
    frame["field_key"] = frame["field_id"].map(normalize_field_id)
    frame["date"] = pd.to_datetime(frame["date"])
    frame["year"] = frame["date"].dt.year
    frame["farm_slug"] = str(
        (read_json(farm_dir / "farm.json", {}) or {}).get("farm_slug") or farm_dir.name
    )
    return frame.sort_values(["field_key", "date"]).reset_index(drop=True)


def load_cdl(farm_dir: Path) -> pd.DataFrame:
    tables = sorted((farm_dir / "derived" / "tables").glob("*_cdl_2019_2023_full_composition.csv"))
    frames: list[pd.DataFrame] = []
    if tables:
        frames.append(pd.read_csv(tables[-1]))
    else:
        for path in sorted((farm_dir / "derived" / "tables").glob("*_20??_cdl.csv")):
            frame = pd.read_csv(path)
            year = int(path.stem.split("_")[-2])
            frame["year"] = year
            frames.append(frame)
    if not frames:
        raise FileNotFoundError(f"no CDL tables under {farm_dir}")
    frame = pd.concat(frames, ignore_index=True)
    required = {"field_id", "year", "crop_name", "pct"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"CDL table missing columns: {sorted(missing)}")
    if "pixel_count" not in frame.columns:
        frame["pixel_count"] = 1
    frame["field_key"] = frame["field_id"].map(normalize_field_id)
    frame["farm_slug"] = str(
        (read_json(farm_dir / "farm.json", {}) or {}).get("farm_slug") or farm_dir.name
    )
    return frame.sort_values(["field_key", "year", "pct"], ascending=[True, True, False]).reset_index(
        drop=True
    )


def load_rotation(farm_dir: Path) -> pd.DataFrame:
    tables = sorted((farm_dir / "derived" / "tables").glob("*_crop_rotation.csv"))
    if not tables:
        return pd.DataFrame()
    frame = pd.read_csv(tables[-1])
    if "field_id" not in frame.columns:
        return pd.DataFrame()
    frame["field_key"] = frame["field_id"].map(normalize_field_id)
    frame["farm_slug"] = str(
        (read_json(farm_dir / "farm.json", {}) or {}).get("farm_slug") or farm_dir.name
    )
    return frame


def load_soil(farm_dir: Path) -> pd.DataFrame:
    tables = sorted((farm_dir / "derived" / "tables").glob("*_ssurgo_summary.csv"))
    if not tables:
        return pd.DataFrame()
    frame = pd.read_csv(tables[-1])
    if "field_id" not in frame.columns:
        return pd.DataFrame()
    frame["field_key"] = frame["field_id"].map(normalize_field_id)
    frame["farm_slug"] = str(
        (read_json(farm_dir / "farm.json", {}) or {}).get("farm_slug") or farm_dir.name
    )
    return frame


def ndvi_scene_paths(field_dir: Path, year: int) -> list[Path]:
    root = field_dir / "satellite" / "sentinel" / str(year)
    if not root.is_dir():
        return []
    paths: list[Path] = []
    for scene_dir in sorted(root.glob("sentinel_*")):
        candidates = sorted(scene_dir.glob("*_ndvi.tif"))
        if candidates:
            paths.append(candidates[0])
    return paths


def scene_date(path: Path) -> pd.Timestamp:
    for token in path.stem.split("_"):
        if len(token) == 8 and token.isdigit():
            return pd.Timestamp(datetime.strptime(token, "%Y%m%d"))
    raise ValueError(f"could not parse scene date from {path.name}")


def _boundary_for_crs(boundary: gpd.GeoDataFrame, crs: Any) -> gpd.GeoDataFrame:
    if boundary.crs is not None and crs is not None and boundary.crs != crs:
        return boundary.to_crs(crs)
    return boundary


def compute_scene_stats(path: Path, boundary: gpd.GeoDataFrame) -> dict[str, Any] | None:
    with rasterio.open(path) as src:
        local = _boundary_for_crs(boundary, src.crs)
        try:
            clipped, _ = raster_mask(
                src, list(local.geometry), crop=True, all_touched=True, filled=False
            )
        except ValueError:
            return None
        array = np.asarray(clipped[0].filled(np.nan), dtype="float64")
    values = array[np.isfinite(array) & (array >= -1.0) & (array <= 1.0)]
    total_pixels = int(array.size)
    if values.size == 0:
        return None
    return {
        "date": scene_date(path),
        "mean": float(np.mean(values)),
        "median": float(np.median(values)),
        "p25": float(np.percentile(values, 25)),
        "p75": float(np.percentile(values, 75)),
        "n_valid": int(values.size),
        "total_pixels": total_pixels,
        "coverage": float(values.size / total_pixels) if total_pixels else 0.0,
        "path": str(path),
    }


def collect_ndvi_scenes(
    fields: gpd.GeoDataFrame, farm_dir: Path, years: Iterable[int]
) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    for row in fields.itertuples(index=False):
        field_dir = farm_dir / "fields" / row.field_slug
        if not (field_dir / "derived" / "summaries" / "ndvi_yearly_summary.json").exists():
            continue
        boundary = fields[fields["field_key"] == row.field_key]
        if boundary.empty:
            continue
        for year in years:
            for path in ndvi_scene_paths(field_dir, int(year)):
                stats = compute_scene_stats(path, boundary)
                if stats is None:
                    continue
                stats.update(
                    {
                        "field_key": row.field_key,
                        "field_slug": row.field_slug,
                        "farm_slug": row.farm_slug,
                        "year": int(year),
                    }
                )
                records.append(stats)
    frame = pd.DataFrame(records)
    if frame.empty:
        return frame
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.sort_values(["field_key", "year", "date"]).reset_index(drop=True)
    for (field_key, year), group in frame.groupby(["field_key", "year"], sort=False):
        best = int(group["n_valid"].max())
        frame.loc[group.index, "rel_coverage"] = (
            group["n_valid"] / best if best else 0.0
        )
    frame["low_coverage"] = frame["rel_coverage"].fillna(0.0) < MIN_NDVI_REL_COVERAGE
    return frame


def build_field_metrics(
    fields: gpd.GeoDataFrame,
    seasonal: pd.DataFrame,
    cdl: pd.DataFrame,
    rotation: pd.DataFrame,
    soil: pd.DataFrame,
    ndvi_metrics: pd.DataFrame,
) -> pd.DataFrame:
    base_columns = [
        "field_key",
        "field_slug",
        "display_name",
        "farm_slug",
        "farm_name",
        "grower_slug",
        "state",
        "county_name",
        "area_acres",
        "perimeter_km",
        "compactness",
        "centroid_lat",
        "centroid_lon",
    ]
    frame = pd.DataFrame(fields[[column for column in base_columns if column in fields.columns]])

    latest_year = int(cdl["year"].max()) if not cdl.empty else None
    composition = m.crop_composition(cdl) if not cdl.empty else pd.DataFrame()
    if latest_year is not None and not composition.empty:
        latest = composition[composition["year"] == latest_year]
        for crop, column in (("Corn", "corn_share_latest"), ("Soybeans", "soy_share_latest")):
            values = (
                latest[latest["crop_name"] == crop]
                .set_index("field_key")["share"]
                .rename(column)
            )
            frame = frame.merge(values, left_on="field_key", right_index=True, how="left")
        frame["corn_share_latest"] = frame.get("corn_share_latest", 0.0).fillna(0.0)
        frame["soy_share_latest"] = frame.get("soy_share_latest", 0.0).fillna(0.0)
        frame["other_share_latest"] = (
            1.0 - frame["corn_share_latest"] - frame["soy_share_latest"]
        ).clip(lower=0.0)
        dominant = (
            latest.sort_values(["field_key", "share"], ascending=[True, False])
            .drop_duplicates("field_key")
            .set_index("field_key")["crop_name"]
            .rename("dominant_crop_latest")
        )
        frame = frame.merge(dominant, left_on="field_key", right_index=True, how="left")
    else:
        frame["corn_share_latest"] = 0.0
        frame["soy_share_latest"] = 0.0
        frame["other_share_latest"] = 0.0
        frame["dominant_crop_latest"] = "Unclassified / CDL not available"

    labels = m.dominant_crop_by_year(cdl) if not cdl.empty else pd.DataFrame()
    rotation_rows: list[dict[str, Any]] = []
    for field_key in frame["field_key"]:
        subset = labels[labels["field_key"] == field_key].sort_values("year") if not labels.empty else pd.DataFrame()
        sequence = [str(value) for value in subset.get("crop_name", pd.Series(dtype=str)).tolist()]
        rotation_rows.append(
            {
                "field_key": field_key,
                "rotation_sequence": " -> ".join(sequence),
                "crop_diversity": len(set(sequence)),
                "shannon_evenness": m.shannon_evenness(sequence),
                "corn_years": sequence.count("Corn"),
                "soybean_years": sequence.count("Soybeans"),
                "max_corn_run": m.longest_corn_run(sequence),
                "legume_frequency": (
                    sequence.count("Soybeans") / len(sequence) if sequence else 0.0
                ),
                "cssi": m.cssi_from_sequence(sequence),
            }
        )
    rotation_metrics = pd.DataFrame(rotation_rows)
    rotation_metrics["cssi_class"] = rotation_metrics["cssi"].map(m.cssi_class)
    frame = frame.merge(rotation_metrics, on="field_key", how="left")
    if not rotation.empty and "predicted_next_crop" in rotation.columns:
        prediction = rotation.set_index("field_key")["predicted_next_crop"].rename(
            "predicted_next_crop"
        )
        frame = frame.merge(prediction, left_on="field_key", right_index=True, how="left")
    else:
        frame["predicted_next_crop"] = None

    if not seasonal.empty:
        climate = (
            seasonal.groupby("field_key")
            .agg(
                mean_gdd=("gdd_total", "mean"),
                mean_precip=("precip_mm", "mean"),
                mean_heat_days=("heat_days", "mean"),
                mean_heavy_rain_days=("heavy_rain_days", "mean"),
                mean_dry_spell=("dry_spell_max_days", "mean"),
                climate_years=("year", lambda values: ",".join(str(int(v)) for v in sorted(values.unique()))),
            )
            .reset_index()
        )
        frame = frame.merge(climate, on="field_key", how="left")
    for column in (
        "mean_gdd",
        "mean_precip",
        "mean_heat_days",
        "mean_heavy_rain_days",
        "mean_dry_spell",
    ):
        if column not in frame.columns:
            frame[column] = np.nan
    if "climate_years" not in frame.columns:
        frame["climate_years"] = ""

    if not soil.empty:
        soil_columns = [
            column
            for column in (
                "field_key",
                "avg_om_pct",
                "avg_ph",
                "total_aws_inches",
                "avg_cec",
                "avg_clay_pct",
                "avg_sand_pct",
                "dominant_soil",
                "drainage_class",
                "erosion_risk",
            )
            if column in soil.columns
        ]
        frame = frame.merge(soil[soil_columns], on="field_key", how="left")
    frame["soil_available"] = frame.get("avg_om_pct", pd.Series(index=frame.index)).notna()
    frame["soil_health_score"] = frame.apply(m.soil_health_score, axis=1)
    frame["soil_health_class"] = frame["soil_health_score"].map(m.soil_health_class)

    if not ndvi_metrics.empty:
        frame = frame.merge(ndvi_metrics, on="field_key", how="left")
    if "ndvi_available" not in frame.columns:
        frame["ndvi_available"] = False
    frame["ndvi_available"] = frame["ndvi_available"].fillna(False).astype(bool)
    if "canopy_vigor" not in frame.columns:
        frame["canopy_vigor"] = "Not available"
    frame["canopy_vigor"] = frame["canopy_vigor"].fillna("Not available")
    for column in (
        "ndvi_years",
        "ndvi_peak_mean",
        "ndvi_season_mean",
        "ndvi_cumulative_mean",
        "ndvi_dip_count",
    ):
        if column not in frame.columns:
            frame[column] = np.nan

    frame["row_crop_field"] = (frame["corn_years"].fillna(0) + frame["soybean_years"].fillna(0)) > 0
    frame["perennial_field"] = ~frame["row_crop_field"]
    frame["latest_cdl_year"] = latest_year
    return frame.reset_index(drop=True)


def build_kpis(
    fields: gpd.GeoDataFrame,
    field_metrics: pd.DataFrame,
    cdl: pd.DataFrame,
    seasonal: pd.DataFrame,
    ndvi_year_metrics: pd.DataFrame,
    soil: pd.DataFrame,
) -> dict[str, Any]:
    latest_year = int(cdl["year"].max()) if not cdl.empty else None
    composition = m.grower_crop_composition(cdl) if not cdl.empty else pd.DataFrame()
    if latest_year is not None and not composition.empty:
        latest = composition[composition["year"] == latest_year].sort_values(
            "share", ascending=False
        )
        dominant_crop = str(latest.iloc[0]["crop_name"])
        corn_share = float(
            latest.loc[latest["crop_name"] == "Corn", "share"].sum()
        )
        soy_share = float(
            latest.loc[latest["crop_name"] == "Soybeans", "share"].sum()
        )
    else:
        dominant_crop = "Unclassified / CDL not available"
        corn_share = 0.0
        soy_share = 0.0

    cssi_values = field_metrics["cssi"].dropna()
    total_fields = int(len(field_metrics))
    soil_fields = int(field_metrics["soil_available"].sum())
    ndvi_fields = int(field_metrics["ndvi_available"].sum())
    continuous_corn = int((field_metrics["max_corn_run"].fillna(0) >= 5).sum())
    row_crop_fields = int(field_metrics["row_crop_field"].sum())
    perennial_fields = int(field_metrics["perennial_field"].sum())

    return {
        "grower_slug": str(field_metrics["grower_slug"].iloc[0]) if total_fields else "",
        "display_name": str(field_metrics["farm_name"].iloc[0]) if total_fields else "",
        "state": str(field_metrics["state"].iloc[0]) if total_fields else "",
        "county": str(field_metrics["county_name"].iloc[0]) if total_fields else "",
        "farms": int(field_metrics["farm_slug"].nunique()) if total_fields else 0,
        "fields": total_fields,
        "total_acres": round(float(field_metrics["area_acres"].sum()), 1),
        "latest_cdl_year": latest_year,
        "dominant_crop": dominant_crop,
        "corn_share": round(corn_share * 100, 1),
        "soy_share": round(soy_share * 100, 1),
        "mean_gdd": round(float(seasonal["gdd_total"].mean()), 1) if not seasonal.empty else None,
        "mean_precip": round(float(seasonal["precip_mm"].mean()), 1) if not seasonal.empty else None,
        "mean_heat_days": round(float(seasonal["heat_days"].mean()), 1) if not seasonal.empty else None,
        "continuous_corn_fields": continuous_corn,
        "row_crop_fields": row_crop_fields,
        "perennial_fields": perennial_fields,
        "mean_cssi": round(float(cssi_values.mean()), 1) if len(cssi_values) else None,
        "median_cssi": round(float(cssi_values.median()), 1) if len(cssi_values) else None,
        "soil_fields": soil_fields,
        "ndvi_fields": ndvi_fields,
        "soil_coverage_pct": round(100.0 * soil_fields / total_fields, 1) if total_fields else 0.0,
        "ndvi_coverage_pct": round(100.0 * ndvi_fields / total_fields, 1) if total_fields else 0.0,
        "weather_years": (
            [int(year) for year in sorted(seasonal["year"].unique())] if not seasonal.empty else []
        ),
        "cdl_years": [int(year) for year in sorted(cdl["year"].unique())] if not cdl.empty else [],
        "ndvi_years": (
            [int(year) for year in sorted(ndvi_year_metrics["year"].unique())]
            if not ndvi_year_metrics.empty
            else []
        ),
    }


def build_coverage(
    fields: gpd.GeoDataFrame,
    weather: pd.DataFrame,
    cdl: pd.DataFrame,
    rotation: pd.DataFrame,
    soil: pd.DataFrame,
    ndvi_year_metrics: pd.DataFrame,
) -> dict[str, Any]:
    total = int(len(fields))
    weather_fields = int(weather["field_key"].nunique()) if not weather.empty else 0
    cdl_fields = int(cdl["field_key"].nunique()) if not cdl.empty else 0
    rotation_fields = int(rotation["field_key"].nunique()) if not rotation.empty else 0
    soil_fields = int(soil["field_key"].nunique()) if not soil.empty else 0
    ndvi_fields = (
        int(ndvi_year_metrics["field_key"].nunique())
        if not ndvi_year_metrics.empty
        else 0
    )
    return {
        "boundaries": m.coverage(total, total),
        "weather": m.coverage(weather_fields, total),
        "cdl": m.coverage(cdl_fields, total),
        "rotation": m.coverage(rotation_fields, total),
        "soil": m.coverage(soil_fields, total),
        "ndvi": m.coverage(ndvi_fields, total),
        "years": {
            "weather": [int(year) for year in sorted(weather["year"].unique())] if not weather.empty else [],
            "cdl": [int(year) for year in sorted(cdl["year"].unique())] if not cdl.empty else [],
            "ndvi": [int(year) for year in sorted(ndvi_year_metrics["year"].unique())] if not ndvi_year_metrics.empty else [],
        },
    }


def load_grower(
    slug: str,
    pipeline_root: Path,
    start_year: int = 2021,
    end_year: int = 2025,
    include_ndvi: bool = True,
) -> GrowerBundle:
    grower_dir = pipeline_root / "growers" / slug
    if not grower_dir.is_dir():
        raise FileNotFoundError(grower_dir)
    grower_meta = read_json(grower_dir / "grower.json", {}) or {}
    farms_dir = grower_dir / "farms"
    farm_dirs = [
        farm_dir
        for farm_dir in sorted(path for path in farms_dir.iterdir() if path.is_dir())
        if (farm_dir / "boundary" / "field_boundaries.geojson").exists()
    ]
    if not farm_dirs:
        raise FileNotFoundError(f"no farms with boundaries under {grower_dir}")

    field_frames: list[gpd.GeoDataFrame] = []
    weather_frames: list[pd.DataFrame] = []
    cdl_frames: list[pd.DataFrame] = []
    rotation_frames: list[pd.DataFrame] = []
    soil_frames: list[pd.DataFrame] = []
    ndvi_frames: list[pd.DataFrame] = []
    farms: list[dict[str, Any]] = []
    warnings: list[str] = []

    for farm_dir in farm_dirs:
        farm_meta = read_json(farm_dir / "farm.json", {}) or {}
        farms.append(
            {
                "farm_slug": str(farm_meta.get("farm_slug") or farm_dir.name),
                "display_name": str(farm_meta.get("display_name") or farm_dir.name),
                "state": str(farm_meta.get("state") or "").upper(),
            }
        )
        fields = load_farm_fields(farm_dir, slug)
        field_frames.append(fields)
        weather_frames.append(load_weather(farm_dir))
        cdl_frames.append(load_cdl(farm_dir))
        rotation = load_rotation(farm_dir)
        if not rotation.empty:
            rotation_frames.append(rotation)
        soil = load_soil(farm_dir)
        if not soil.empty:
            soil_frames.append(soil)
        if include_ndvi:
            ndvi = collect_ndvi_scenes(fields, farm_dir, range(start_year, end_year + 1))
            if not ndvi.empty:
                ndvi_frames.append(ndvi)

    fields = gpd.GeoDataFrame(
        pd.concat(field_frames, ignore_index=True), crs=field_frames[0].crs
    )
    weather = pd.concat(weather_frames, ignore_index=True)
    cdl = pd.concat(cdl_frames, ignore_index=True)
    rotation = pd.concat(rotation_frames, ignore_index=True) if rotation_frames else pd.DataFrame()
    soil = pd.concat(soil_frames, ignore_index=True) if soil_frames else pd.DataFrame()
    ndvi_scenes = pd.concat(ndvi_frames, ignore_index=True) if ndvi_frames else pd.DataFrame()

    seasonal = m.seasonal_weather(weather)
    ndvi_year_metrics = m.summarize_ndvi_scenes(ndvi_scenes) if not ndvi_scenes.empty else pd.DataFrame()
    ndvi_metrics = m.aggregate_ndvi_metrics(ndvi_year_metrics) if not ndvi_year_metrics.empty else pd.DataFrame()
    field_metrics = build_field_metrics(fields, seasonal, cdl, rotation, soil, ndvi_metrics)
    kpis = build_kpis(fields, field_metrics, cdl, seasonal, ndvi_year_metrics, soil)
    coverage = build_coverage(fields, weather, cdl, rotation, soil, ndvi_year_metrics)

    if kpis["soil_fields"] < kpis["fields"]:
        warnings.append(
            f"Soil summaries cover {kpis['soil_fields']} of {kpis['fields']} fields; "
            "soil findings are diagnostic, not grower-wide."
        )
    if kpis["ndvi_fields"] < kpis["fields"]:
        warnings.append(
            f"Sentinel NDVI covers {kpis['ndvi_fields']} of {kpis['fields']} fields; "
            "canopy findings are diagnostic, not grower-wide."
        )

    return GrowerBundle(
        slug=slug,
        display_name=str(
            farms[0]["display_name"] if farms else grower_meta.get("display_name") or slug
        ),
        state=str(farms[0]["state"] if farms else ""),
        farms=farms,
        fields=fields,
        weather=weather,
        seasonal=seasonal,
        cdl=cdl,
        crop_history=m.crop_composition(cdl) if not cdl.empty else pd.DataFrame(),
        rotation=rotation,
        soil=soil,
        ndvi_scenes=ndvi_scenes,
        ndvi_year_metrics=ndvi_year_metrics,
        ndvi_metrics=ndvi_metrics,
        field_metrics=field_metrics,
        kpis=kpis,
        coverage=coverage,
        data_root=pipeline_root,
        warnings=warnings,
    )
