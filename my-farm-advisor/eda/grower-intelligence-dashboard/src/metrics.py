#!/usr/bin/env python3
"""Pure metric functions for the grower intelligence dashboard.

The functions in this module deliberately avoid file I/O so they can be tested
with small synthetic frames. ``grower_data.py`` owns runtime loading and joins.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

SEASON_START_DOY = 91  # April 1
SEASON_END_DOY = 273  # September 30
GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
HEAT_STRESS_C = 32.0
HEAVY_RAIN_MM = 25.0
DRY_DAY_MM = 1.0
NDVI_DIP_THRESHOLD = -0.10
NDVI_DIP_MIN_END = 0.30
NDVI_DIP_MAX_DAYS = 45

CORN = "Corn"
SOYBEANS = "Soybeans"
PERENNIAL_CROPS = {"Grass/Pasture", "Forest", "Open Water", "Fallow/Idle"}


def _num(value: Any, default: float | None = None) -> float | None:
    try:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return default
        result = float(value)
        if math.isnan(result) or math.isinf(result):
            return default
        return result
    except (TypeError, ValueError):
        return default


def _id_column(frame: pd.DataFrame) -> str:
    if "field_key" in frame.columns:
        return "field_key"
    if "field_id" in frame.columns:
        return "field_id"
    raise KeyError("frame must contain 'field_key' or 'field_id'")


def _normalize_field_id(value: Any) -> str:
    return str(value).strip().lower().replace("_", "-")


def add_weather_metrics(weather: pd.DataFrame) -> pd.DataFrame:
    """Add year, day-of-year, and daily GDD columns to a weather frame."""

    frame = weather.copy()
    frame["date"] = pd.to_datetime(frame["date"])
    frame["year"] = frame["date"].dt.year
    frame["doy"] = frame["date"].dt.day_of_year
    tmax = frame["T2M_MAX"].astype(float).clip(upper=GDD_CAP_C)
    tmin = frame["T2M_MIN"].astype(float).clip(lower=GDD_BASE_C)
    frame["gdd"] = (((tmax + tmin) / 2.0) - GDD_BASE_C).clip(lower=0.0)
    id_col = _id_column(frame)
    return frame.sort_values([id_col, "date"]).reset_index(drop=True)


def season_mask(weather: pd.DataFrame) -> pd.Series:
    return (weather["doy"] >= SEASON_START_DOY) & (weather["doy"] <= SEASON_END_DOY)


def dry_spell_max(precip: Iterable[float]) -> int:
    """Longest run of consecutive days below 1 mm."""

    longest = 0
    current = 0
    for value in precip:
        amount = _num(value, 0.0) or 0.0
        if amount < DRY_DAY_MM:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return int(longest)


def seasonal_weather(weather: pd.DataFrame) -> pd.DataFrame:
    """Aggregate daily weather to one row per field-year growing season."""

    frame = add_weather_metrics(weather)
    id_col = _id_column(frame)
    season = frame[season_mask(frame)].copy()
    records: list[dict[str, Any]] = []
    for (field_key, year), group in season.groupby([id_col, "year"], sort=True):
        group = group.sort_values("date")
        precip = group["PRECTOTCORR"].fillna(0.0).astype(float)
        records.append(
            {
                "field_key": field_key,
                "year": int(year),
                "days": int(len(group)),
                "gdd_total": round(float(group["gdd"].sum()), 1),
                "precip_mm": round(float(precip.sum()), 1),
                "tmean_c": round(float(group["T2M"].mean()), 2),
                "heat_days": int((group["T2M_MAX"] >= HEAT_STRESS_C).sum()),
                "heavy_rain_days": int((precip >= HEAVY_RAIN_MM).sum()),
                "dry_spell_max_days": dry_spell_max(precip.tolist()),
                "solar_mj": round(float(group["ALLSKY_SFC_SW_DWN"].fillna(0.0).sum()), 1)
                if "ALLSKY_SFC_SW_DWN" in group
                else None,
            }
        )
    return pd.DataFrame(records)


def crop_composition(cdl: pd.DataFrame) -> pd.DataFrame:
    """Area-weighted crop composition per field-year.

    CDL tables carry both ``pct`` (share of the field) and ``pixel_count``.
    Multiplying the two gives a stable weight even when pixel counts vary by
    field size.
    """

    frame = cdl.copy()
    id_col = _id_column(frame)
    frame[id_col] = frame[id_col].map(_normalize_field_id)
    frame["weight"] = frame["pct"].astype(float) * frame.get(
        "pixel_count", pd.Series(1.0, index=frame.index)
    ).astype(float)
    grouped = (
        frame.groupby([id_col, "year", "crop_name"], as_index=False)["weight"]
        .sum()
        .rename(columns={id_col: "field_key"})
    )
    totals = grouped.groupby(["field_key", "year"])["weight"].transform("sum")
    grouped["share"] = np.where(totals > 0, grouped["weight"] / totals, 0.0)
    return grouped[["field_key", "year", "crop_name", "weight", "share"]].sort_values(
        ["field_key", "year", "share"], ascending=[True, True, False]
    )


def dominant_crop_by_year(cdl: pd.DataFrame) -> pd.DataFrame:
    """One dominant CDL crop label per field-year."""

    frame = cdl.copy()
    id_col = _id_column(frame)
    frame[id_col] = frame[id_col].map(_normalize_field_id)
    frame = frame.rename(columns={id_col: "field_key"})
    idx = frame.groupby(["field_key", "year"])["pct"].idxmax()
    return (
        frame.loc[idx, ["field_key", "year", "crop_name", "pct"]]
        .sort_values(["field_key", "year"])
        .reset_index(drop=True)
    )


def grower_crop_composition(cdl: pd.DataFrame) -> pd.DataFrame:
    """Area-weighted crop composition per grower-year."""

    frame = cdl.copy()
    frame["weight"] = frame["pct"].astype(float) * frame.get(
        "pixel_count", pd.Series(1.0, index=frame.index)
    ).astype(float)
    grouped = frame.groupby(["year", "crop_name"], as_index=False)["weight"].sum()
    totals = grouped.groupby("year")["weight"].transform("sum")
    grouped["share"] = np.where(totals > 0, grouped["weight"] / totals, 0.0)
    return grouped[["year", "crop_name", "weight", "share"]].sort_values(
        ["year", "share"], ascending=[True, False]
    )


def sequence_from_cdl(cdl: pd.DataFrame, field_key: str) -> list[str]:
    labels = dominant_crop_by_year(cdl)
    subset = labels[labels["field_key"] == field_key].sort_values("year")
    return [str(value) for value in subset["crop_name"].tolist()]


def shannon_evenness(crops: Sequence[str]) -> float:
    """Shannon evenness in [0, 1]; a single crop has zero diversity."""

    cleaned = [str(crop) for crop in crops if crop and str(crop).lower() != "nan"]
    if not cleaned:
        return 0.0
    counts = pd.Series(cleaned).value_counts()
    if len(counts) <= 1:
        return 0.0
    shares = counts / counts.sum()
    entropy = -float(sum(p * math.log(p) for p in shares if p > 0))
    return round(min(1.0, entropy / math.log(len(counts))), 4)


def longest_corn_run(crops: Sequence[str]) -> int:
    longest = 0
    current = 0
    for crop in crops:
        if str(crop).strip().lower() == "corn":
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return int(longest)


def cssi_from_sequence(crops: Sequence[str]) -> float | None:
    """Cropping System Sustainability Index, 0-100.

    40% rotation evenness, 30% legume frequency, 30% corn-run penalty.
    Perennial-only fields return ``None`` because the row-crop indicator does
    not apply to them.
    """

    cleaned = [str(crop).strip() for crop in crops if crop and str(crop).lower() != "nan"]
    if not cleaned:
        return None
    if not any(crop in {CORN, SOYBEANS} for crop in cleaned):
        return None
    evenness = shannon_evenness(cleaned)
    legume_frequency = cleaned.count(SOYBEANS) / len(cleaned)
    max_run = longest_corn_run(cleaned)
    score = 100.0 * (
        0.40 * evenness
        + 0.30 * legume_frequency
        + 0.30 * (1.0 - (max_run / len(cleaned)))
    )
    return round(float(np.clip(score, 0.0, 100.0)), 1)


def cssi_class(score: float | None) -> str:
    if score is None or (isinstance(score, float) and math.isnan(score)):
        return "Perennial / not scored"
    if score >= 70:
        return "Strong"
    if score >= 50:
        return "Moderate"
    return "Low"


def soil_health_score(row: Mapping[str, Any]) -> float | None:
    """Transparent 0-100 diagnostic score for fields with SSURGO summaries.

    The score is intentionally simple and is not a laboratory soil-health test.
    Missing optional sub-metrics receive neutral midpoints.
    """

    om = _num(row.get("avg_om_pct"))
    if om is None:
        return None
    awc = _num(row.get("total_aws_inches"))
    ph = _num(row.get("avg_ph"))
    cec = _num(row.get("avg_cec"))

    om_score = float(np.clip((om - 1.0) / 3.0, 0.0, 1.0)) * 25.0
    awc_score = float(np.clip((awc or 0.0) / 3.0, 0.0, 1.0)) * 20.0
    ph_score = (
        float(np.clip(1.0 - abs(ph - 6.5) / 1.5, 0.0, 1.0)) * 20.0
        if ph is not None
        else 10.0
    )
    cec_score = (
        float(np.clip(((cec or 0.0) - 10.0) / 20.0, 0.0, 1.0)) * 15.0
        if cec is not None
        else 7.5
    )
    erosion = str(row.get("erosion_risk") or "").strip().lower()
    erosion_score = {"low": 10.0, "moderate": 5.0, "high": 0.0}.get(erosion, 5.0)
    drainage = str(row.get("drainage_class") or "").strip().lower()
    drainage_score = {
        "well drained": 10.0,
        "moderately well drained": 8.0,
        "somewhat poorly drained": 5.0,
        "poorly drained": 3.0,
        "very poorly drained": 1.0,
    }.get(drainage, 5.0)

    return round(
        float(
            np.clip(
                om_score
                + awc_score
                + ph_score
                + cec_score
                + erosion_score
                + drainage_score,
                0.0,
                100.0,
            )
        ),
        1,
    )


def soil_health_class(score: float | None) -> str:
    if score is None or (isinstance(score, float) and math.isnan(score)):
        return "Not available"
    if score >= 75:
        return "Strong"
    if score >= 50:
        return "Moderate"
    return "Constrained"


def canopy_vigor_class(peak_ndvi: float | None) -> str:
    if peak_ndvi is None or (isinstance(peak_ndvi, float) and math.isnan(peak_ndvi)):
        return "Not available"
    if peak_ndvi >= 0.70:
        return "High"
    if peak_ndvi >= 0.50:
        return "Moderate"
    return "Low"


def summarize_ndvi_scenes(scenes: pd.DataFrame) -> pd.DataFrame:
    """Summarize usable NDVI scenes to one row per field-year."""

    if scenes.empty:
        return pd.DataFrame(
            columns=[
                "field_key",
                "year",
                "ndvi_scene_count",
                "ndvi_usable_scenes",
                "ndvi_low_coverage_scenes",
                "ndvi_peak",
                "ndvi_peak_date",
                "ndvi_season_mean",
                "ndvi_cumulative",
                "ndvi_dip_count",
                "ndvi_coverage_mean",
            ]
        )

    frame = scenes.copy()
    frame["date"] = pd.to_datetime(frame["date"])
    records: list[dict[str, Any]] = []
    for (field_key, year), group in frame.groupby(["field_key", "year"], sort=True):
        group = group.sort_values("date")
        usable = group[
            (~group["low_coverage"].fillna(False))
            & group["mean"].notna()
            & (group["mean"] >= -1.0)
            & (group["mean"] <= 1.0)
        ]
        if usable.empty:
            continue
        peak_idx = usable["mean"].idxmax()
        peak_row = usable.loc[peak_idx]
        doy = usable["date"].dt.day_of_year.astype(float).to_numpy()
        means = usable["mean"].astype(float).to_numpy()
        trapezoid = getattr(np, "trapezoid", None) or getattr(np, "trapz")
        cumulative = float(trapezoid(means, doy)) if len(usable) >= 2 else 0.0
        dips = 0
        rows = usable.reset_index(drop=True)
        for idx in range(1, len(rows)):
            delta = float(rows.loc[idx, "mean"] - rows.loc[idx - 1, "mean"])
            days = (rows.loc[idx, "date"] - rows.loc[idx - 1, "date"]).days
            if (
                delta <= NDVI_DIP_THRESHOLD
                and days <= NDVI_DIP_MAX_DAYS
                and float(rows.loc[idx, "mean"]) >= NDVI_DIP_MIN_END
            ):
                dips += 1
        records.append(
            {
                "field_key": field_key,
                "year": int(year),
                "ndvi_scene_count": int(len(group)),
                "ndvi_usable_scenes": int(len(usable)),
                "ndvi_low_coverage_scenes": int(len(group) - len(usable)),
                "ndvi_peak": round(float(peak_row["mean"]), 3),
                "ndvi_peak_date": peak_row["date"].strftime("%Y-%m-%d"),
                "ndvi_season_mean": round(float(usable["mean"].mean()), 3),
                "ndvi_cumulative": round(cumulative, 1),
                "ndvi_dip_count": int(dips),
                "ndvi_coverage_mean": round(float(usable["coverage"].mean()), 3),
            }
        )
    return pd.DataFrame(records)


def aggregate_ndvi_metrics(year_metrics: pd.DataFrame) -> pd.DataFrame:
    """Collapse field-year NDVI summaries to one row per field."""

    if year_metrics.empty:
        return pd.DataFrame(
            columns=[
                "field_key",
                "ndvi_available",
                "ndvi_years",
                "ndvi_peak_mean",
                "ndvi_season_mean",
                "ndvi_cumulative_mean",
                "ndvi_dip_count",
                "canopy_vigor",
            ]
        )
    records: list[dict[str, Any]] = []
    for field_key, group in year_metrics.groupby("field_key", sort=True):
        peak = float(group["ndvi_peak"].mean())
        records.append(
            {
                "field_key": field_key,
                "ndvi_available": True,
                "ndvi_years": ",".join(str(int(year)) for year in sorted(group["year"].unique())),
                "ndvi_peak_mean": round(peak, 3),
                "ndvi_season_mean": round(float(group["ndvi_season_mean"].mean()), 3),
                "ndvi_cumulative_mean": round(float(group["ndvi_cumulative"].mean()), 1),
                "ndvi_dip_count": int(group["ndvi_dip_count"].sum()),
                "canopy_vigor": canopy_vigor_class(peak),
            }
        )
    return pd.DataFrame(records)


def coverage(covered: int, total: int) -> dict[str, Any]:
    total = int(total)
    covered = int(covered)
    return {
        "covered": covered,
        "total": total,
        "pct": round(100.0 * covered / total, 1) if total else 0.0,
    }
