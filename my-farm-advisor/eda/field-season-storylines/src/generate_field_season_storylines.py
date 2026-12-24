#!/usr/bin/env python3
"""Render field-season weather and Sentinel NDVI storylines.

One PNG per growing season with four vertically stacked, time-aligned panels:

    1. Sentinel NDVI (zonal mean inside the field boundary + p25-p75 band)
    2. Daily precipitation
    3. Tmax / Tmin with heat and frost thresholds
    4. Cumulative GDD (base 10 C, Tmax capped at 30 C)

Deterministic event detection annotates heavy rain, heat stress, frost/cool
snaps, dry/wet spells, rapid NDVI green-up, and NDVI dips. Short callouts are
generated from the same numbers as the plot.

All inputs are read-only artifacts from the data-pipeline runtime. Outputs go
only to ``--output-dir``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

import geopandas as gpd  # noqa: E402
import rasterio  # noqa: E402
from rasterio.mask import mask as raster_mask  # noqa: E402

SCRIPT_VERSION = "1.0.0"

GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
SEASON_START = (4, 1)
SEASON_END = (10, 31)

NDVI_COLOR = "#1b7f3b"
LOW_COVERAGE_COLOR = "#d95f02"
PRECIP_COLOR = "#2c7fb8"
TMAX_COLOR = "#d7301f"
TMIN_COLOR = "#2166ac"
GDD_COLOR = "#4d9221"
SEASON_SHADE = "#8fbf6a"

plt.rcParams.update(
    {
        "font.size": 9,
        "axes.titlesize": 11,
        "axes.labelsize": 9.5,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.fontsize": 8,
        "figure.dpi": 150,
        "savefig.dpi": 150,
        "axes.edgecolor": "#555555",
        "axes.linewidth": 0.8,
    }
)


# ---------------------------------------------------------------------------
# Paths and metadata
# ---------------------------------------------------------------------------


def resolve_pipeline_root() -> Path:
    raw = os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not raw:
        raise SystemExit(
            "DATA_PIPELINE_DATA_ROOT is required and must be an absolute path; "
            "export it before running this workflow."
        )
    root = Path(raw).expanduser()
    if not root.is_absolute():
        raise SystemExit(f"DATA_PIPELINE_DATA_ROOT must be absolute, got: {raw}")
    root = root.resolve()
    candidate = root / "data-pipeline"
    return candidate if candidate.is_dir() else root


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rel_to(path: Path | str, root: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(root))
    except ValueError:
        return str(path)


def load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


# ---------------------------------------------------------------------------
# Weather, CDL, NDVI
# ---------------------------------------------------------------------------


def load_weather(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    required = {"date", "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"}
    missing = required.difference(frame.columns)
    if missing:
        raise SystemExit(f"daily_weather.csv missing columns: {sorted(missing)}")
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.sort_values("date").reset_index(drop=True)
    return frame


def add_gdd(frame: pd.DataFrame, base: float, cap: float) -> pd.DataFrame:
    tmax = frame["T2M_MAX"].astype(float).clip(upper=cap)
    tmin = frame["T2M_MIN"].astype(float).clip(lower=base)
    frame["gdd"] = (((tmax + tmin) / 2.0) - base).clip(lower=0.0)
    frame["gdd_cum"] = frame["gdd"].cumsum()
    return frame


def season_mask(frame: pd.DataFrame) -> pd.Series:
    month = frame["date"].dt.month
    day = frame["date"].dt.day
    start_month, start_day = SEASON_START
    end_month, end_day = SEASON_END
    after_start = (month > start_month) | ((month == start_month) & (day >= start_day))
    before_end = (month < end_month) | ((month == end_month) & (day <= end_day))
    return after_start & before_end


def load_crop(farm_dir: Path, farm_slug: str, field_slug: str, year: int) -> tuple[str, float | None]:
    table = farm_dir / "derived" / "tables" / f"{farm_slug.replace('-', '_')}_{year}_cdl.csv"
    if not table.exists():
        return "Unclassified / CDL not available", None
    frame = pd.read_csv(table)
    if not {"field_id", "crop_name", "pct"}.issubset(frame.columns):
        return "Unclassified / CDL not available", None
    subset = frame[frame["field_id"].astype(str) == field_slug]
    if subset.empty:
        return "Unclassified / CDL not available", None
    row = subset.sort_values("pct", ascending=False).iloc[0]
    name = str(row["crop_name"]).strip()
    try:
        pct = float(row["pct"])
    except (TypeError, ValueError):
        pct = None
    return (name if name else "Unclassified / CDL not available"), pct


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
    stem = path.stem  # sentinel_20230719_ndvi
    parts = stem.split("_")
    for token in parts:
        if len(token) == 8 and token.isdigit():
            return pd.Timestamp(datetime.strptime(token, "%Y%m%d"))
    raise ValueError(f"Could not parse scene date from {path.name}")


def _boundary_for_crs(boundary: gpd.GeoDataFrame, crs: Any) -> gpd.GeoDataFrame:
    if boundary.crs is not None and crs is not None and boundary.crs != crs:
        return boundary.to_crs(crs)
    return boundary


def compute_scene_stats(path: Path, boundary: gpd.GeoDataFrame) -> dict[str, Any] | None:
    with rasterio.open(path) as src:
        local = _boundary_for_crs(boundary, src.crs)
        geoms = list(local.geometry)
        try:
            clipped, _ = raster_mask(src, geoms, crop=True, all_touched=True, filled=False)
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
        "path": path,
    }


def collect_scenes(field_dir: Path, boundary: gpd.GeoDataFrame, year: int, min_rel_coverage: float) -> list[dict[str, Any]]:
    stats = []
    for path in ndvi_scene_paths(field_dir, year):
        item = compute_scene_stats(path, boundary)
        if item is not None:
            stats.append(item)
    if not stats:
        return []
    best = max(item["n_valid"] for item in stats)
    for item in stats:
        rel = item["n_valid"] / best if best else 0.0
        item["rel_coverage"] = rel
        item["low_coverage"] = rel < min_rel_coverage
    return sorted(stats, key=lambda item: item["date"])


# ---------------------------------------------------------------------------
# Event detection
# ---------------------------------------------------------------------------


def find_runs(mask_values: Iterable[bool]) -> list[tuple[int, int]]:
    flags = np.asarray(list(mask_values), dtype=bool)
    if flags.size == 0:
        return []
    padded = np.concatenate(([False], flags, [False]))
    edges = np.flatnonzero(padded[1:] != padded[:-1])
    return [(int(edges[i]), int(edges[i + 1])) for i in range(0, len(edges), 2)]


def detect_ndvi_events(scenes: list[dict[str, Any]], args: argparse.Namespace) -> list[dict[str, Any]]:
    usable = [s for s in scenes if not s["low_coverage"]]
    events: list[dict[str, Any]] = []
    peak: dict[str, Any] | None = None
    if usable:
        peak = max(usable, key=lambda item: item["mean"])
    for first, second in zip(usable, usable[1:]):
        days = (second["date"] - first["date"]).days
        delta = second["mean"] - first["mean"]
        if days <= 0:
            continue
        if args.greenup_delta is not None and delta >= args.greenup_delta and days <= args.greenup_max_gap:
            events.append(
                {
                    "panel": "NDVI",
                    "event_type": "rapid_greenup",
                    "start": first["date"],
                    "end": second["date"],
                    "duration_days": days,
                    "magnitude": delta,
                    "unit": "NDVI",
                    "detail": f"{delta / days:.4f} NDVI/day",
                }
            )
        if (
            args.dip_delta is not None
            and delta <= -abs(args.dip_delta)
            and second["date"].dayofyear < args.dip_end_doy
            and second["mean"] >= args.dip_min_end_ndvi
            and days <= args.dip_max_gap
        ):
            events.append(
                {
                    "panel": "NDVI",
                    "event_type": "ndvi_dip",
                    "start": first["date"],
                    "end": second["date"],
                    "duration_days": days,
                    "magnitude": delta,
                    "unit": "NDVI",
                    "detail": f"{delta / days:.4f} NDVI/day",
                }
            )
    return events


def detect_weather_events(frame: pd.DataFrame, args: argparse.Namespace) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    dates = frame["date"].to_numpy()
    precip = frame["PRECTOTCORR"].astype(float).fillna(0.0).to_numpy()
    tmax = frame["T2M_MAX"].astype(float).to_numpy()
    tmin = frame["T2M_MIN"].astype(float).to_numpy()

    heavy = precip >= args.heavy_rain_mm
    for idx in np.flatnonzero(heavy):
        events.append(
            {
                "panel": "Precip",
                "event_type": "heavy_rain",
                "start": pd.Timestamp(dates[idx]),
                "end": pd.Timestamp(dates[idx]),
                "duration_days": 1,
                "magnitude": float(precip[idx]),
                "unit": "mm",
                "detail": f">= {args.heavy_rain_mm:.0f} mm/day",
            }
        )

    wet = precip >= 1.0
    for start, end in find_runs(wet):
        length = end - start
        if length >= args.wet_spell_days:
            events.append(
                {
                    "panel": "Precip",
                    "event_type": "wet_spell",
                    "start": pd.Timestamp(dates[start]),
                    "end": pd.Timestamp(dates[end - 1]),
                    "duration_days": int(length),
                    "magnitude": float(precip[start:end].sum()),
                    "unit": "mm",
                    "detail": f">= {args.wet_spell_days} consecutive wet days",
                }
            )

    dry = precip < 1.0
    dry[~season_mask(frame).to_numpy()] = False
    for start, end in find_runs(dry):
        length = end - start
        if length >= args.dry_spell_days:
            events.append(
                {
                    "panel": "Precip",
                    "event_type": "dry_spell",
                    "start": pd.Timestamp(dates[start]),
                    "end": pd.Timestamp(dates[end - 1]),
                    "duration_days": int(length),
                    "magnitude": float(length),
                    "unit": "days",
                    "detail": f">= {args.dry_spell_days} consecutive days < 1 mm",
                }
            )

    heat = tmax >= args.heat_threshold
    for start, end in find_runs(heat):
        run = tmax[start:end]
        events.append(
            {
                "panel": "Temperature",
                "event_type": "heat_stress",
                "start": pd.Timestamp(dates[start]),
                "end": pd.Timestamp(dates[end - 1]),
                "duration_days": int(end - start),
                "magnitude": float(np.nanmax(run)),
                "unit": "degC",
                "detail": f"{end - start} day(s) Tmax >= {args.heat_threshold:.0f} C",
            }
        )

    extreme = tmax >= args.extreme_heat
    for start, end in find_runs(extreme):
        run = tmax[start:end]
        events.append(
            {
                "panel": "Temperature",
                "event_type": "extreme_heat",
                "start": pd.Timestamp(dates[start]),
                "end": pd.Timestamp(dates[end - 1]),
                "duration_days": int(end - start),
                "magnitude": float(np.nanmax(run)),
                "unit": "degC",
                "detail": f"{end - start} day(s) Tmax >= {args.extreme_heat:.0f} C",
            }
        )

    frost = tmin <= args.frost_threshold
    for start, end in find_runs(frost):
        run = tmin[start:end]
        events.append(
            {
                "panel": "Temperature",
                "event_type": "frost",
                "start": pd.Timestamp(dates[start]),
                "end": pd.Timestamp(dates[end - 1]),
                "duration_days": int(end - start),
                "magnitude": float(np.nanmin(run)),
                "unit": "degC",
                "detail": f"{end - start} day(s) Tmin <= {args.frost_threshold:.0f} C",
            }
        )

    cool = tmin <= args.cool_threshold
    for start, end in find_runs(cool):
        length = end - start
        if length >= args.cool_run_days:
            events.append(
                {
                    "panel": "Temperature",
                    "event_type": "cool_snap",
                    "start": pd.Timestamp(dates[start]),
                    "end": pd.Timestamp(dates[end - 1]),
                    "duration_days": int(length),
                    "magnitude": float(np.nanmin(tmin[start:end])),
                    "unit": "degC",
                    "detail": f">= {args.cool_run_days} nights Tmin <= {args.cool_threshold:.0f} C",
                }
            )
    return events


# ---------------------------------------------------------------------------
# Season assembly
# ---------------------------------------------------------------------------


@dataclass
class Season:
    year: int
    crop_name: str
    crop_pct: float | None
    field_slug: str
    farm_display: str
    state: str
    scenes: list[dict[str, Any]]
    weather: pd.DataFrame
    metrics: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    callouts: list[str] = field(default_factory=list)


def build_season(
    year: int,
    field_dir: Path,
    farm_dir: Path,
    farm_slug: str,
    farm_display: str,
    state: str,
    field_slug: str,
    full_weather: pd.DataFrame,
    boundary: gpd.GeoDataFrame,
    args: argparse.Namespace,
) -> Season:
    crop_name, crop_pct = load_crop(farm_dir, farm_slug, field_slug, year)
    weather = full_weather[full_weather["date"].dt.year == year].copy()
    if weather.empty:
        raise SystemExit(f"No weather rows for {year}")
    weather = add_gdd(weather, args.gdd_base, args.gdd_upper)

    scenes = collect_scenes(field_dir, boundary, year, args.min_rel_coverage)
    if not scenes:
        raise SystemExit(f"No Sentinel NDVI scenes for {year}")

    usable = [s for s in scenes if not s["low_coverage"]]
    mask = season_mask(weather)
    season_weather = weather.loc[mask]

    peak = max(usable, key=lambda item: item["mean"]) if usable else None
    tmax = weather["T2M_MAX"].astype(float)
    tmin = weather["T2M_MIN"].astype(float)
    hottest_idx = tmax.idxmax()
    frost_days = weather[tmin <= args.frost_threshold]

    metrics: dict[str, Any] = {
        "year": year,
        "crop_name": crop_name,
        "crop_pct": crop_pct,
        "ndvi_scene_count": len(scenes),
        "ndvi_usable_scenes": len(usable),
        "ndvi_low_coverage_scenes": len(scenes) - len(usable),
        "ndvi_peak": round(peak["mean"], 4) if peak else None,
        "ndvi_peak_date": peak["date"].strftime("%Y-%m-%d") if peak else None,
        "season_precip_mm": round(float(season_weather["PRECTOTCORR"].sum()), 2),
        "total_precip_mm": round(float(weather["PRECTOTCORR"].sum()), 2),
        "gdd_total": round(float(weather["gdd"].sum()), 1),
        "gdd_season": round(float(season_weather["gdd"].sum()), 1),
        "heat_days": int((tmax >= args.heat_threshold).sum()),
        "extreme_heat_days": int((tmax >= args.extreme_heat).sum()),
        "heat_max_c": round(float(tmax.loc[hottest_idx]), 2),
        "heat_max_date": pd.Timestamp(weather.loc[hottest_idx, "date"]).strftime("%Y-%m-%d"),
        "frost_days": int(len(frost_days)),
        "frost_last_spring": None,
        "frost_first_fall": None,
        "precip_missing_days": int(weather["PRECTOTCORR"].isna().sum()),
        "gdd_base_c": args.gdd_base,
        "gdd_cap_c": args.gdd_upper,
    }
    if not frost_days.empty:
        spring = frost_days[frost_days["date"].dt.dayofyear <= 182]
        fall = frost_days[frost_days["date"].dt.dayofyear > 182]
        if not spring.empty:
            metrics["frost_last_spring"] = spring["date"].max().strftime("%Y-%m-%d")
        if not fall.empty:
            metrics["frost_first_fall"] = fall["date"].min().strftime("%Y-%m-%d")

    events = detect_ndvi_events(scenes, args) + detect_weather_events(weather, args)
    season = Season(
        year=year,
        crop_name=crop_name,
        crop_pct=crop_pct,
        field_slug=field_slug,
        farm_display=farm_display,
        state=state,
        scenes=scenes,
        weather=weather,
        metrics=metrics,
        events=events,
    )
    season.callouts = build_callouts(season, args)
    return season


def build_callouts(season: Season, args: argparse.Namespace) -> list[str]:
    m = season.metrics
    events = season.events
    callouts: list[str] = []
    if m["ndvi_peak"] is not None:
        callouts.append(
            f"NDVI peaked at {m['ndvi_peak']:.2f} on {pd.Timestamp(m['ndvi_peak_date']):%b %d}"
        )
    greenups = sorted(
        [e for e in events if e["event_type"] == "rapid_greenup"],
        key=lambda e: e["magnitude"],
        reverse=True,
    )
    if greenups:
        e = greenups[0]
        callouts.append(
            f"Rapid green-up {e['magnitude']:+.2f} between {e['start']:%b %d} and {e['end']:%b %d}"
        )
    dips = sorted([e for e in events if e["event_type"] == "ndvi_dip"], key=lambda e: e["magnitude"])
    if dips:
        e = dips[0]
        callouts.append(
            f"NDVI dip {e['magnitude']:+.2f} around {e['end']:%b %d} (possible stress)"
        )

    heavy = [e for e in events if e["event_type"] == "heavy_rain"]
    if heavy:
        e = max(heavy, key=lambda item: item["magnitude"])
        callouts.append(f"Heaviest rain {e['magnitude']:.0f} mm on {e['start']:%b %d}")

    if m["heat_days"]:
        callouts.append(
            f"{m['heat_days']} heat-stress day(s) >= {args.heat_threshold:.0f} C "
            f"(max {m['heat_max_c']:.1f} C on {pd.Timestamp(m['heat_max_date']):%b %d})"
        )
    else:
        callouts.append(f"No days >= {args.heat_threshold:.0f} C")

    if m["frost_last_spring"] or m["frost_first_fall"]:
        parts = []
        if m["frost_last_spring"]:
            parts.append(f"last spring frost {pd.Timestamp(m['frost_last_spring']):%b %d}")
        if m["frost_first_fall"]:
            parts.append(f"first fall frost {pd.Timestamp(m['frost_first_fall']):%b %d}")
        callouts.append("; ".join(parts))

    season_start, season_end = season_window(season.year)
    cool = [
        e
        for e in events
        if e["event_type"] == "cool_snap" and season_start <= e["start"] <= season_end
    ]
    if cool:
        e = max(cool, key=lambda item: item["duration_days"])
        callouts.append(
            f"Cool period: {e['duration_days']} nights <= {args.cool_threshold:.0f} C "
            f"({e['start']:%b %d}-{e['end']:%b %d})"
        )

    dry = sorted([e for e in events if e["event_type"] == "dry_spell"], key=lambda e: e["duration_days"], reverse=True)
    if dry:
        e = dry[0]
        callouts.append(
            f"{e['duration_days']}-day dry spell {e['start']:%b %d}-{e['end']:%b %d}"
        )

    if m["ndvi_low_coverage_scenes"]:
        callouts.append(
            f"{m['ndvi_low_coverage_scenes']} scene(s) excluded for low valid coverage"
        )
    return callouts[:6]


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------


def season_bounds(year: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    return pd.Timestamp(date(year, 1, 1)), pd.Timestamp(date(year, 12, 31))


def season_window(year: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    return pd.Timestamp(date(year, *SEASON_START)), pd.Timestamp(date(year, *SEASON_END))


def style_axis(ax: plt.Axes, year: int) -> None:
    ax.set_xlim(*season_bounds(year))
    ax.grid(True, axis="y", color="#dddddd", linewidth=0.6, alpha=0.8)
    ax.set_axisbelow(True)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    start, end = season_window(year)
    ax.axvspan(start, end, color=SEASON_SHADE, alpha=0.07, linewidth=0, zorder=0)


def annotate(ax: plt.Axes, x: pd.Timestamp, y: float, text: str, color: str, dy: float = 16, dx: float = 0) -> None:
    ax.annotate(
        text,
        xy=(x, y),
        xytext=(dx, dy),
        textcoords="offset points",
        fontsize=7.0,
        color=color,
        ha="left",
        va="bottom",
        bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor=color, linewidth=0.6, alpha=0.88),
        arrowprops=dict(arrowstyle="-", color=color, linewidth=0.7, alpha=0.8),
        zorder=7,
    )


def plot_ndvi(ax: plt.Axes, season: Season, args: argparse.Namespace) -> None:
    usable = [s for s in season.scenes if not s["low_coverage"]]
    low = [s for s in season.scenes if s["low_coverage"]]
    if usable:
        dates = [s["date"] for s in usable]
        means = [s["mean"] for s in usable]
        p25 = [s["p25"] for s in usable]
        p75 = [s["p75"] for s in usable]
        ax.fill_between(dates, p25, p75, color=NDVI_COLOR, alpha=0.16, linewidth=0)
        ax.plot(dates, means, color=NDVI_COLOR, linewidth=1.9, marker="o", markersize=5.2, zorder=4)
    if low:
        ax.scatter(
            [s["date"] for s in low],
            [s["mean"] for s in low],
            facecolors="none",
            edgecolors=LOW_COVERAGE_COLOR,
            s=48,
            linewidths=1.4,
            zorder=5,
        )
    peak = max(usable, key=lambda s: s["mean"]) if usable else None
    if peak is not None:
        annotate(ax, peak["date"], peak["mean"], f"peak {peak['mean']:.2f}", NDVI_COLOR, dy=12)
    greenups = sorted(
        [e for e in season.events if e["event_type"] == "rapid_greenup"],
        key=lambda e: e["magnitude"],
        reverse=True,
    )
    if greenups:
        e = greenups[0]
        end_scene = next((s for s in usable if s["date"] == e["end"]), None)
        if end_scene is not None:
            annotate(
                ax,
                end_scene["date"],
                end_scene["mean"],
                f"green-up {e['magnitude']:+.2f}",
                "#2f7d32",
                dy=-26,
            )
    dips = sorted([e for e in season.events if e["event_type"] == "ndvi_dip"], key=lambda e: e["magnitude"])
    if dips:
        e = dips[0]
        end_scene = next((s for s in usable if s["date"] == e["end"]), None)
        if end_scene is not None:
            annotate(
                ax,
                end_scene["date"],
                end_scene["mean"],
                f"dip {e['magnitude']:+.2f}",
                TMAX_COLOR,
                dy=-26,
            )
    values = [s["p25"] for s in usable] + [s["p75"] for s in usable]
    if values:
        lo = max(-0.05, min(values) - 0.08)
        hi = min(1.0, max(values) + 0.10)
        ax.set_ylim(lo, hi)
    ax.set_ylabel("NDVI")
    handles = [
        Line2D([0], [0], color=NDVI_COLOR, marker="o", linewidth=1.6, markersize=4.5, label="Zonal mean"),
        Patch(facecolor=NDVI_COLOR, alpha=0.20, label="p25-p75"),
    ]
    if low:
        handles.append(
            Line2D([0], [0], marker="o", linestyle="none", markerfacecolor="none", markeredgecolor=LOW_COVERAGE_COLOR, markersize=6, label="Low coverage")
        )
    ax.legend(handles=handles, loc="upper left", frameon=False, ncol=len(handles))
    ax.set_title("Sentinel NDVI", loc="left", fontweight="bold")


def plot_precip(ax: plt.Axes, season: Season, args: argparse.Namespace) -> None:
    frame = season.weather
    ax.bar(frame["date"], frame["PRECTOTCORR"].fillna(0.0), width=1.0, color=PRECIP_COLOR, linewidth=0)
    heavy = sorted(
        [e for e in season.events if e["event_type"] == "heavy_rain"],
        key=lambda e: e["magnitude"],
        reverse=True,
    )[: args.max_event_labels]
    for idx, event in enumerate(heavy):
        offsets = [(0, 12), (20, 28), (-20, 20)]
        dx, dy = offsets[idx % len(offsets)]
        annotate(
            ax,
            event["start"],
            event["magnitude"],
            f"{event['magnitude']:.0f} mm",
            PRECIP_COLOR,
            dy=dy,
            dx=dx,
        )
    dry = sorted([e for e in season.events if e["event_type"] == "dry_spell"], key=lambda e: e["duration_days"], reverse=True)
    if dry and dry[0]["duration_days"] >= 21:
        e = dry[0]
        ax.axvspan(e["start"], e["end"], color="#f0ad4e", alpha=0.12, linewidth=0)
    ymax = float(frame["PRECTOTCORR"].fillna(0.0).max())
    ax.set_ylim(0, max(ymax * 1.35, args.heavy_rain_mm * 1.8, 10))
    ax.set_ylabel("Precip (mm/day)")
    ax.set_title("Daily precipitation", loc="left", fontweight="bold")


def plot_temperature(ax: plt.Axes, season: Season, args: argparse.Namespace) -> None:
    frame = season.weather
    ax.fill_between(frame["date"], frame["T2M_MIN"], frame["T2M_MAX"], color="#f4a582", alpha=0.28, linewidth=0)
    ax.plot(frame["date"], frame["T2M_MAX"], color=TMAX_COLOR, linewidth=1.1, label="Tmax")
    ax.plot(frame["date"], frame["T2M_MIN"], color=TMIN_COLOR, linewidth=1.1, label="Tmin")
    ax.axhline(args.heat_threshold, color=TMAX_COLOR, linestyle="--", linewidth=0.9, alpha=0.8)
    ax.axhline(args.frost_threshold, color=TMIN_COLOR, linestyle=":", linewidth=0.9, alpha=0.8)

    heat_runs = [e for e in season.events if e["event_type"] == "heat_stress"]
    if heat_runs:
        longest = max(heat_runs, key=lambda e: e["duration_days"])
        if longest["duration_days"] >= 2:
            ax.axvspan(longest["start"], longest["end"], color=TMAX_COLOR, alpha=0.10, linewidth=0)
        hottest = max(heat_runs, key=lambda e: e["magnitude"])
        hot_scene_date = pd.Timestamp(season.metrics["heat_max_date"])
        annotate(ax, hot_scene_date, season.metrics["heat_max_c"], f"{season.metrics['heat_max_c']:.1f} C", TMAX_COLOR, dy=10)

    frost_dates: list[tuple[pd.Timestamp, str]] = []
    if season.metrics.get("frost_last_spring"):
        frost_dates.append((pd.Timestamp(season.metrics["frost_last_spring"]), "last spring frost"))
    if season.metrics.get("frost_first_fall"):
        frost_dates.append((pd.Timestamp(season.metrics["frost_first_fall"]), "first fall frost"))
    for frost_date, label in frost_dates:
        row = frame[frame["date"] == frost_date]
        if not row.empty:
            annotate(ax, frost_date, float(row["T2M_MIN"].iloc[0]), label, TMIN_COLOR, dy=-22)

    lo = min(float(frame["T2M_MIN"].min()), args.frost_threshold) - 4
    hi = max(float(frame["T2M_MAX"].max()), args.heat_threshold) + 5
    ax.set_ylim(lo, hi)
    ax.set_ylabel("Temperature (C)")
    ax.set_title("Temperature and extremes", loc="left", fontweight="bold")
    handles = [
        Line2D([0], [0], color=TMAX_COLOR, linewidth=1.4, label="Tmax"),
        Line2D([0], [0], color=TMIN_COLOR, linewidth=1.4, label="Tmin"),
        Line2D([0], [0], color=TMAX_COLOR, linestyle="--", linewidth=0.9, label=f"Heat >= {args.heat_threshold:.0f} C"),
        Line2D([0], [0], color=TMIN_COLOR, linestyle=":", linewidth=0.9, label="Frost 0 C"),
    ]
    ax.legend(handles=handles, loc="upper left", frameon=False, ncol=4)


def plot_gdd(ax: plt.Axes, season: Season, args: argparse.Namespace) -> None:
    frame = season.weather
    ax.fill_between(frame["date"], 0, frame["gdd_cum"], color=GDD_COLOR, alpha=0.12, linewidth=0)
    ax.plot(frame["date"], frame["gdd_cum"], color=GDD_COLOR, linewidth=2.0)
    mask = season_mask(frame)
    season_frame = frame.loc[mask]
    if not season_frame.empty:
        start, end = season_window(season.year)
        baseline_row = frame[frame["date"] < start]
        baseline = float(baseline_row["gdd"].sum()) if not baseline_row.empty else 0.0
        subtotal = float(season_frame["gdd"].sum())
        for frac in (0.25, 0.5, 0.75):
            target = baseline + frac * subtotal
            reached = frame[frame["gdd_cum"] >= target]
            if reached.empty:
                continue
            point = reached.iloc[0]
            ax.scatter([point["date"]], [point["gdd_cum"]], color=GDD_COLOR, s=14, zorder=5)
            annotate(ax, point["date"], point["gdd_cum"], f"{int(frac * 100)}%", GDD_COLOR, dy=8)
        ax.axvline(end, color=GDD_COLOR, linestyle="--", linewidth=0.8, alpha=0.5)
        ax.text(
            0.99,
            0.06,
            f"Season subtotal: {subtotal:,.0f} C-day",
            transform=ax.transAxes,
            ha="right",
            va="bottom",
            fontsize=8,
            color=GDD_COLOR,
            bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor=GDD_COLOR, linewidth=0.6, alpha=0.9),
        )
    ax.set_ylabel("Cumulative GDD")
    ax.set_title(f"Cumulative GDD (base {args.gdd_base:.0f} C, cap {args.gdd_upper:.0f} C)", loc="left", fontweight="bold")


def render_season(season: Season, args: argparse.Namespace, out_path: Path) -> Path:
    year = season.year
    fig = plt.figure(figsize=(13, 16))
    grid = fig.add_gridspec(
        4,
        1,
        height_ratios=[1.2, 0.8, 0.9, 0.9],
        hspace=0.10,
        top=0.835,
        bottom=0.055,
        left=0.075,
        right=0.975,
    )
    axes = [fig.add_subplot(grid[i, 0]) for i in range(4)]
    for ax in axes:
        style_axis(ax, year)

    plot_ndvi(axes[0], season, args)
    plot_precip(axes[1], season, args)
    plot_temperature(axes[2], season, args)
    plot_gdd(axes[3], season, args)

    for ax in axes[:-1]:
        ax.tick_params(labelbottom=False)
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator())
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    axes[-1].set_xlabel(f"Month ({year})")

    crop = season.crop_name
    if season.crop_pct is not None:
        crop_label = f"{crop} ({season.crop_pct:.0f}% CDL)"
    else:
        crop_label = crop
    title = f"{season.state} - {season.farm_display} - {season.field_slug}"
    fig.text(0.075, 0.975, title, fontsize=15, fontweight="bold", ha="left", va="top")
    fig.text(
        0.075,
        0.948,
        f"{year}  |  {crop_label}  |  {season.metrics['ndvi_scene_count']} Sentinel scenes  "
        f"|  {season.metrics['gdd_season']:,.0f} GDD  |  {season.metrics['season_precip_mm']:,.0f} mm",
        fontsize=10,
        color="#444444",
        ha="left",
        va="top",
    )
    callout_text = "\n".join(f"- {line}" for line in season.callouts)
    fig.text(
        0.075,
        0.925,
        callout_text,
        fontsize=8.2,
        color="#222222",
        ha="left",
        va="top",
        linespacing=1.45,
        bbox=dict(boxstyle="round,pad=0.45", facecolor="#f8f8f2", edgecolor="#cccccc", linewidth=0.7),
    )
    footer = (
        f"Inputs: Sentinel NDVI + daily_weather.csv + "
        f"{'CDL ' + str(year) if season.crop_pct is not None else 'no CDL (unclassified)'}  |  "
        f"GDD base {args.gdd_base:.0f} C, Tmax cap {args.gdd_upper:.0f} C, Jan 1 accumulation  |  "
        f"generated {datetime.now(timezone.utc):%Y-%m-%d}"
    )
    fig.text(0.075, 0.012, footer, fontsize=6.8, color="#777777", ha="left", va="bottom")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=args.dpi, facecolor="white")
    plt.close(fig)
    return out_path


def common_calendar(dates: pd.Series, reference_year: int = 2001) -> pd.Series:
    """Map dates from different years onto one shared (non-leap) calendar."""
    frame = pd.DataFrame({"date": pd.to_datetime(dates)})
    month = frame["date"].dt.month
    day = frame["date"].dt.day
    # The reference year is non-leap; fold Feb 29 onto Feb 28.
    day = day.where(~((month == 2) & (day == 29)), 28)
    return pd.to_datetime({"year": reference_year, "month": month, "day": day})


def render_contact_sheet(seasons: list[Season], args: argparse.Namespace, out_path: Path) -> Path:
    years = [s.year for s in seasons]
    reference_year = 2001
    fig, axes = plt.subplots(2, 2, figsize=(13, 9))
    ax_ndvi, ax_gdd, ax_precip, ax_table = axes.ravel()

    colors = plt.cm.tab10(np.linspace(0, 0.9, len(seasons)))
    for season, color in zip(seasons, colors):
        usable = [s for s in season.scenes if not s["low_coverage"]]
        if usable:
            ndvi_dates = common_calendar(pd.Series([s["date"] for s in usable]), reference_year)
            ax_ndvi.plot(
                ndvi_dates,
                [s["mean"] for s in usable],
                color=color,
                marker="o",
                markersize=3.5,
                linewidth=1.4,
                label=str(season.year),
            )
        gdd_dates = common_calendar(season.weather["date"], reference_year)
        ax_gdd.plot(gdd_dates, season.weather["gdd_cum"], color=color, linewidth=1.6, label=str(season.year))
    ax_ndvi.set_ylabel("NDVI (zonal mean)")
    ax_ndvi.set_title("NDVI by year", loc="left", fontweight="bold")
    ax_ndvi.legend(ncol=2, frameon=False)
    ax_gdd.set_ylabel("Cumulative GDD")
    ax_gdd.set_title(f"Cumulative GDD (base {args.gdd_base:.0f} C, cap {args.gdd_upper:.0f} C)", loc="left", fontweight="bold")
    for ax in (ax_ndvi, ax_gdd):
        ax.set_xlim(pd.Timestamp(reference_year, 1, 1), pd.Timestamp(reference_year, 12, 31))
        ax.xaxis.set_major_locator(mdates.MonthLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        ax.grid(True, axis="y", color="#dddddd", linewidth=0.6, alpha=0.8)
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)

    precip = [s.metrics["season_precip_mm"] for s in seasons]
    bars = ax_precip.bar([str(y) for y in years], precip, color=PRECIP_COLOR, alpha=0.85)
    for bar, value in zip(bars, precip):
        ax_precip.text(bar.get_x() + bar.get_width() / 2, value + 4, f"{value:.0f}", ha="center", va="bottom", fontsize=8)
    ax_precip.set_ylabel("Precipitation (mm)")
    ax_precip.set_title("Growing-season precipitation (Apr-Oct)", loc="left", fontweight="bold")
    ax_precip.set_ylim(0, max(precip) * 1.25 if precip else 1)
    ax_precip.grid(True, axis="y", color="#dddddd", linewidth=0.6, alpha=0.8)
    ax_precip.set_axisbelow(True)
    for spine in ("top", "right"):
        ax_precip.spines[spine].set_visible(False)

    ax_table.axis("off")
    header = ["Year", "Crop", "Precip mm", "GDD", "Heat d", "Peak NDVI"]
    rows = []
    for s in seasons:
        crop = s.crop_name if s.crop_pct is not None else "Unclassified"
        rows.append(
            [
                str(s.year),
                crop,
                f"{s.metrics['season_precip_mm']:.0f}",
                f"{s.metrics['gdd_season']:,.0f}",
                str(s.metrics["heat_days"]),
                f"{s.metrics['ndvi_peak']:.2f}" if s.metrics["ndvi_peak"] is not None else "-",
            ]
        )
    table = ax_table.table(cellText=rows, colLabels=header, loc="center", cellLoc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(8.5)
    table.scale(1.0, 1.35)
    for (row, col), cell in table.get_celld().items():
        if row == 0:
            cell.set_facecolor("#e8f0e4")
            cell.set_text_props(fontweight="bold")
        cell.set_edgecolor("#cccccc")
    ax_table.set_title("Season metrics", loc="left", fontweight="bold")

    for ax in axes.ravel():
        ax.title.set_fontsize(10.5)
    fig.suptitle(
        f"{seasons[0].state} - {seasons[0].farm_display} - {seasons[0].field_slug}  |  cross-year storyline {years[0]}-{years[-1]}",
        fontsize=13,
        fontweight="bold",
    )
    fig.text(
        0.5,
        0.015,
        f"CDL labels available 2021-2023; later years shown as Unclassified.  Generated {datetime.now(timezone.utc):%Y-%m-%d}.",
        fontsize=7.5,
        color="#777777",
        ha="center",
    )
    fig.tight_layout(rect=(0, 0.03, 1, 0.96))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=args.dpi, facecolor="white")
    plt.close(fig)
    return out_path


# ---------------------------------------------------------------------------
# Outputs and CLI
# ---------------------------------------------------------------------------


def write_outputs(
    seasons: list[Season],
    args: argparse.Namespace,
    pipeline_root: Path,
    field_dir: Path,
    out_dir: Path,
    outputs: dict[str, Path],
) -> None:
    events_rows = []
    summary_rows = []
    for season in seasons:
        for event in season.events:
            events_rows.append(
                {
                    "grower_slug": args.grower_slug,
                    "farm_slug": args.farm_slug,
                    "field_slug": args.field_slug,
                    "year": season.year,
                    "crop_name": season.crop_name,
                    "crop_pct": season.crop_pct,
                    "panel": event["panel"],
                    "event_type": event["event_type"],
                    "start_date": event["start"].strftime("%Y-%m-%d"),
                    "end_date": event["end"].strftime("%Y-%m-%d"),
                    "duration_days": event["duration_days"],
                    "magnitude": round(float(event["magnitude"]), 4),
                    "unit": event["unit"],
                    "detail": event["detail"],
                }
            )
        row = dict(season.metrics)
        row["callouts"] = " | ".join(season.callouts)
        summary_rows.append(row)

    events_path = outputs["events_csv"]
    pd.DataFrame(events_rows).to_csv(events_path, index=False)
    summary_path = outputs["summary_csv"]
    pd.DataFrame(summary_rows).to_csv(summary_path, index=False)

    input_paths = sorted(
        {
            str(p)
            for season in seasons
            for p in [s["path"] for s in season.scenes]
        }
    )
    input_paths.append(str(field_dir / "weather" / "daily_weather.csv"))
    input_paths.append(str(field_dir / "boundary" / "field_boundary.geojson"))
    for season in seasons:
        table = field_dir.parent.parent / "derived" / "tables" / f"{args.farm_slug.replace('-', '_')}_{season.year}_cdl.csv"
        if table.exists():
            input_paths.append(str(table))

    summary_json = outputs["summary_json"]
    output_sizes = {
        name: {"path": str(path), "bytes": path.stat().st_size}
        for name, path in outputs.items()
        if path != summary_json and path.exists()
    }
    manifest = {
        "workflow": "field-season-storylines",
        "version": SCRIPT_VERSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "script": Path(__file__).name,
        "script_sha256": sha256(Path(__file__).resolve()),
        "pipeline_root": str(pipeline_root),
        "field_root": rel_to(field_dir, pipeline_root),
        "grower_slug": args.grower_slug,
        "farm_slug": args.farm_slug,
        "field_slug": args.field_slug,
        "years": [s.year for s in seasons],
        "thresholds": {
            "gdd_base_c": args.gdd_base,
            "gdd_cap_c": args.gdd_upper,
            "heat_threshold_c": args.heat_threshold,
            "extreme_heat_c": args.extreme_heat,
            "frost_threshold_c": args.frost_threshold,
            "cool_threshold_c": args.cool_threshold,
            "cool_run_days": args.cool_run_days,
            "heavy_rain_mm": args.heavy_rain_mm,
            "wet_spell_days": args.wet_spell_days,
            "dry_spell_days": args.dry_spell_days,
            "greenup_delta": args.greenup_delta,
            "dip_delta": args.dip_delta,
            "min_rel_coverage": args.min_rel_coverage,
        },
        "inputs": [{"path": rel_to(p, pipeline_root), "sha256": sha256(Path(p))} for p in input_paths if Path(p).exists()],
        "metrics": [dict(s.metrics) for s in seasons],
        "callouts": {str(s.year): s.callouts for s in seasons},
        "outputs": output_sizes,
    }
    summary_json.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def parse_year_tokens(tokens: list[str]) -> list[int]:
    years: set[int] = set()
    for token in tokens:
        if "-" in token:
            start, end = token.split("-", 1)
            years.update(range(int(start), int(end) + 1))
        else:
            years.add(int(token))
    return sorted(years)


def discover_years(field_dir: Path, weather: pd.DataFrame) -> list[int]:
    sentinel_years = set()
    root = field_dir / "satellite" / "sentinel"
    if root.is_dir():
        for item in root.iterdir():
            if item.is_dir() and item.name.isdigit() and any(item.glob("sentinel_*/*_ndvi.tif")):
                sentinel_years.add(int(item.name))
    weather_years = set(int(y) for y in weather["date"].dt.year.unique())
    return sorted(sentinel_years & weather_years)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--grower-slug", required=True)
    parser.add_argument("--farm-slug", required=True)
    parser.add_argument("--field-slug", required=True)
    parser.add_argument("--years", nargs="+", default=None, help="Years or ranges, e.g. 2023 or 2021-2025")
    parser.add_argument("--all-years", action="store_true", help="Render every year with NDVI and weather")
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--contact-sheet", action="store_true")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--overwrite", action="store_true")

    parser.add_argument("--gdd-base", type=float, default=GDD_BASE_C)
    parser.add_argument("--gdd-upper", type=float, default=GDD_CAP_C)
    parser.add_argument("--heat-threshold", type=float, default=32.0)
    parser.add_argument("--extreme-heat", type=float, default=35.0)
    parser.add_argument("--frost-threshold", type=float, default=0.0)
    parser.add_argument("--cool-threshold", type=float, default=5.0)
    parser.add_argument("--cool-run-days", type=int, default=3)
    parser.add_argument("--heavy-rain-mm", type=float, default=25.0)
    parser.add_argument("--wet-spell-days", type=int, default=3)
    parser.add_argument("--dry-spell-days", type=int, default=14)
    parser.add_argument("--greenup-delta", type=float, default=0.15)
    parser.add_argument("--greenup-max-gap", type=int, default=45)
    parser.add_argument("--dip-delta", type=float, default=-0.10)
    parser.add_argument("--dip-max-gap", type=int, default=45)
    parser.add_argument("--dip-end-doy", type=int, default=280)
    parser.add_argument("--dip-min-end-ndvi", type=float, default=0.30)
    parser.add_argument("--min-rel-coverage", type=float, default=0.35)
    parser.add_argument("--max-event-labels", type=int, default=3)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    pipeline_root = resolve_pipeline_root()
    grower_dir = pipeline_root / "growers" / args.grower_slug
    farm_dir = grower_dir / "farms" / args.farm_slug
    field_dir = farm_dir / "fields" / args.field_slug
    if not field_dir.is_dir():
        raise SystemExit(f"Field directory not found: {field_dir}")

    weather_path = field_dir / "weather" / "daily_weather.csv"
    boundary_path = field_dir / "boundary" / "field_boundary.geojson"
    if not weather_path.exists():
        raise SystemExit(f"Missing weather: {weather_path}")
    if not boundary_path.exists():
        raise SystemExit(f"Missing boundary: {boundary_path}")

    full_weather = load_weather(weather_path)
    boundary = gpd.read_file(boundary_path)

    if args.all_years or args.years is None:
        years = discover_years(field_dir, full_weather)
    else:
        years = parse_year_tokens(args.years)
        available = set(discover_years(field_dir, full_weather))
        missing = [y for y in years if y not in available]
        if missing:
            raise SystemExit(f"Requested years without NDVI + weather coverage: {missing}")
    if not years:
        raise SystemExit("No years with both Sentinel NDVI and weather coverage")

    farm_meta = load_json(farm_dir / "farm.json")
    farm_display = farm_meta.get("display_name", args.farm_slug)
    state = farm_meta.get("state", "")

    out_dir = args.output_dir or (Path(__file__).resolve().parents[1] / "examples" / "output")
    out_dir = out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs: dict[str, Path] = {}
    rendered: list[Path] = []
    seasons: list[Season] = []
    for year in years:
        season = build_season(
            year=year,
            field_dir=field_dir,
            farm_dir=farm_dir,
            farm_slug=args.farm_slug,
            farm_display=farm_display,
            state=state,
            field_slug=args.field_slug,
            full_weather=full_weather,
            boundary=boundary,
            args=args,
        )
        seasons.append(season)
        out_path = out_dir / f"field_season_{args.grower_slug}_{args.field_slug}_{year}.png"
        if out_path.exists() and not args.overwrite:
            raise SystemExit(f"Output exists (use --overwrite): {out_path}")
        render_season(season, args, out_path)
        rendered.append(out_path)
        outputs[f"dashboard_{year}"] = out_path

    base = f"field_season_{args.grower_slug}_{args.field_slug}"
    outputs["events_csv"] = out_dir / f"{base}_events.csv"
    outputs["summary_csv"] = out_dir / f"{base}_summary.csv"
    outputs["summary_json"] = out_dir / f"{base}_summary.json"

    if args.contact_sheet and len(seasons) > 1:
        contact = out_dir / f"field_season_contact_sheet_{args.grower_slug}_{args.field_slug}_{years[0]}-{years[-1]}.png"
        render_contact_sheet(seasons, args, contact)
        outputs["contact_sheet"] = contact

    write_outputs(seasons, args, pipeline_root, field_dir, out_dir, outputs)

    summary = {
        "workflow": "field-season-storylines",
        "grower_slug": args.grower_slug,
        "farm_slug": args.farm_slug,
        "field_slug": args.field_slug,
        "years": years,
        "output_dir": str(out_dir),
        "outputs": {name: {"path": str(path), "bytes": path.stat().st_size} for name, path in outputs.items()},
        "metrics": [dict(s.metrics) for s in seasons],
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
