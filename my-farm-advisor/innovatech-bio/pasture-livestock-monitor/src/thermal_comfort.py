"""Herd Thermal Comfort & Microclimate Cooling Predictor for InnovaTech Bio Pillar 2.

Combines four paddock-level layers into a 0-100 Thermal Comfort Score:

1. Tree canopy shade fraction (40%) — CHM > 2.5 m share or tree-cover proxy,
   adjusted by afternoon solar exposure.
2. Evapotranspirative cooling (30%) — Sentinel-2 NDMI and NDVI.
3. Topographic moisture persistence (20%) — TWI mean/P95.
4. Measured surface thermal anomaly (10%) — relative LST delta vs. ranch mean.

Missing layers are dropped and the remaining weights renormalized, with explicit
coverage badges. The module also forecasts THI heat stress and recommends
heat-refuge paddocks for rotation.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import quality_gates as qg


THI_COMFORT = 72.0
THI_MILD = 72.0
THI_MODERATE = 79.0
THI_SEVERE = 89.0

COMPONENT_WEIGHTS: dict[str, float] = {
    "shade": 0.40,
    "evap": 0.30,
    "twi": 0.20,
    "lst": 0.10,
}

SHADE_FULL_MARKS_PCT = 50.0
TWI_FLOOR = 4.0
TWI_CEILING = 12.0
COOLING_SPAN_C = 4.0


def compute_thi(temp_c: Any, rh_pct: Any) -> Any:
    """Temperature-Humidity Index from temperature (°C) and relative humidity (%)."""
    t = np.asarray(temp_c, dtype=float)
    rh = np.asarray(rh_pct, dtype=float)
    thi = (1.8 * t + 32.0) - ((0.55 - 0.0055 * rh) * (1.8 * t - 26.0))
    if np.isscalar(temp_c) and np.isscalar(rh_pct):
        return float(thi)
    return thi


def classify_thi(thi: float) -> str:
    """Classify herd heat stress: COMFORT, MILD_STRESS, MODERATE_STRESS, SEVERE_STRESS."""
    value = float(thi)
    if value < THI_MILD:
        return "COMFORT"
    if value < THI_MODERATE:
        return "MILD_STRESS"
    if value < THI_SEVERE:
        return "MODERATE_STRESS"
    return "SEVERE_STRESS"


def _clip_norm(value: float, low: float, high: float) -> float:
    if value is None or pd.isna(value):
        return np.nan
    span = high - low
    if span <= 0:
        return 0.0
    return float(np.clip((float(value) - low) / span, 0.0, 1.0) * 100.0)


def _component_scores(row: pd.Series, ranch_lst_mean: float | None) -> dict[str, float | None]:
    """Compute the four 0-100 component scores, returning None where the layer is missing."""
    shade_pct = row.get("shade_pct")
    shade = _clip_norm(shade_pct, 0.0, SHADE_FULL_MARKS_PCT) if pd.notna(shade_pct) else None

    ndmi = row.get("latest_ndmi")
    ndvi = row.get("latest_ndvi")
    evap = None
    if pd.notna(ndmi) or pd.notna(ndvi):
        ndmi_score = _clip_norm(ndmi, 0.0, 0.5) if pd.notna(ndmi) else np.nan
        ndvi_score = _clip_norm(ndvi, 0.2, 0.85) if pd.notna(ndvi) else np.nan
        parts: list[tuple[float, float]] = []
        if pd.notna(ndmi_score):
            parts.append((0.6, float(ndmi_score)))
        if pd.notna(ndvi_score):
            parts.append((0.4, float(ndvi_score)))
        if parts:
            total_w = sum(w for w, _ in parts)
            evap = sum(w * s for w, s in parts) / total_w

    twi_p95 = row.get("twi_p95")
    twi = _clip_norm(twi_p95, TWI_FLOOR, TWI_CEILING) if pd.notna(twi_p95) else None

    lst_c = row.get("lst_c")
    lst = None
    if pd.notna(lst_c) and ranch_lst_mean is not None and not pd.isna(ranch_lst_mean):
        delta = float(lst_c) - float(ranch_lst_mean)
        lst = float(np.clip(0.5 - delta / 12.0, 0.0, 1.0) * 100.0)

    return {"shade": shade, "evap": evap, "twi": twi, "lst": lst}


def compute_thermal_comfort_score(
    row: pd.Series,
    ranch_lst_mean: float | None,
) -> dict[str, Any]:
    """Weighted 0-100 Thermal Comfort Score with graceful weight renormalization."""
    components = _component_scores(row, ranch_lst_mean)
    available = {k: v for k, v in components.items() if v is not None and pd.notna(v)}
    total_weight = sum(COMPONENT_WEIGHTS[k] for k in available)
    if total_weight <= 0:
        score = np.nan
    else:
        score = sum(COMPONENT_WEIGHTS[k] * v for k, v in available.items()) / total_weight

    effective_weights = {
        k: round(COMPONENT_WEIGHTS[k] / total_weight, 3) if total_weight > 0 else None
        for k in available
    }
    missing = [k for k in COMPONENT_WEIGHTS if k not in available]
    return {
        "thermal_comfort_score": round(float(score), 1) if pd.notna(score) else np.nan,
        "score_shade": None if components["shade"] is None else round(float(components["shade"]), 1),
        "score_evap": None if components["evap"] is None else round(float(components["evap"]), 1),
        "score_twi": None if components["twi"] is None else round(float(components["twi"]), 1),
        "score_lst": None if components["lst"] is None else round(float(components["lst"]), 1),
        "effective_weights": effective_weights,
        "missing_layers": ", ".join(missing) if missing else "",
        "is_partial": bool(missing),
    }


def summarize_forecast(forecast_df: pd.DataFrame) -> pd.DataFrame:
    """Add THI and heat-stress level to a daily temperature/humidity forecast."""
    df = forecast_df.copy()
    temp_col = "forecast_temp_c" if "forecast_temp_c" in df else "temp_c"
    rh_col = "forecast_rh_pct" if "forecast_rh_pct" in df else "rh_pct"
    df["thi"] = [round(compute_thi(t, h), 1) for t, h in zip(df[temp_col], df[rh_col])]
    df["thi_level"] = df["thi"].map(classify_thi)
    df["heat_stress"] = df["thi"] >= THI_COMFORT
    if "date" in df:
        df = df.sort_values("date").reset_index(drop=True)
    return df


def daily_peak_thi(
    hourly_df: pd.DataFrame,
    timestamp_col: str = "timestamp",
    temp_col: str = "temp_c",
    rh_col: str = "rh_pct",
) -> pd.DataFrame:
    """Aggregate hourly temperature/humidity to daily peak THI (herd stress is driven by the daily peak)."""
    df = hourly_df.copy()
    df["_ts"] = pd.to_datetime(df[timestamp_col])
    df["_date"] = df["_ts"].dt.strftime("%Y-%m-%d")
    df["_thi"] = compute_thi(df[temp_col].to_numpy(), df[rh_col].to_numpy())
    grouped = (
        df.groupby("_date", as_index=False)
        .agg(peak_thi=("_thi", "max"), peak_temp_c=(temp_col, "max"), peak_rh_pct=(rh_col, "max"))
        .rename(columns={"_date": "date"})
    )
    grouped["peak_thi"] = grouped["peak_thi"].round(1)
    grouped["thi_level"] = grouped["peak_thi"].map(classify_thi)
    return grouped


@dataclass
class ThermalComfortBundle:
    """Thermal comfort, THI forecast, coverage badges, and heat-refuge guidance."""

    paddocks: gpd.GeoDataFrame
    forecast: pd.DataFrame
    current_thi: float
    current_level: str
    peak_thi: float
    peak_level: str
    heat_wave: bool
    heat_stress_days: int
    badges: dict[str, qg.CoverageBadge]
    refuges: pd.DataFrame
    treatment_comparison: pd.DataFrame
    warnings: list[str] = field(default_factory=list)

    @property
    def banner_text(self) -> str:
        return (
            f"Current THI {self.current_thi:.1f} ({self.current_level.replace('_', ' ').title()}) · "
            f"peak {self.peak_thi:.1f} ({self.peak_level.replace('_', ' ').title()}) over "
            f"{len(self.forecast)} days · {self.heat_stress_days} heat-stress day(s) at THI ≥ 72"
        )


def evaluate_thermal_comfort(
    paddocks_gdf: gpd.GeoDataFrame,
    forecast_df: pd.DataFrame,
    top_n: int = 3,
    min_refuge_score: float = 70.0,
) -> ThermalComfortBundle:
    """Score paddock cooling, forecast herd THI, and rank heat-refuge paddocks."""
    forecast = summarize_forecast(forecast_df)
    if forecast.empty:
        raise ValueError("Thermal comfort evaluation requires a non-empty forecast table.")

    max_row = forecast.loc[forecast["thi"].idxmax()]
    current_row = forecast.iloc[0]
    heat_wave = bool(forecast["thi"].max() >= THI_COMFORT)

    lst_values = pd.to_numeric(paddocks_gdf.get("lst_c"), errors="coerce")
    ranch_lst_mean = float(lst_values.mean()) if lst_values is not None and lst_values.notna().any() else None

    records: list[dict[str, Any]] = []
    for _, row in paddocks_gdf.iterrows():
        score = compute_thermal_comfort_score(row, ranch_lst_mean)
        record = {
            "paddock_id": str(row.get("paddock_id", "")),
            "paddock_name": str(row.get("paddock_name", "")),
            "treatment": str(row.get("treatment", "")),
            "forage_species": str(row.get("forage_species", "")),
            "area_ha": float(row.get("area_ha", 0.0) or 0.0),
            "shade_pct": row.get("shade_pct"),
            "twi_p95": row.get("twi_p95"),
            "lst_c": row.get("lst_c"),
            "latest_ndvi": row.get("latest_ndvi"),
            "latest_ndmi": row.get("latest_ndmi"),
            "grazeable_dm_kg_ha": row.get("grazeable_dm_kg_ha"),
            "rotation_status": row.get("rotation_status"),
            **score,
        }
        records.append(record)

    result = pd.DataFrame(records)

    mean_score = result["thermal_comfort_score"].mean(skipna=True)
    if pd.notna(mean_score):
        result["cooling_advantage_c"] = (
            (result["thermal_comfort_score"] - mean_score) / 100.0 * COOLING_SPAN_C
        ).round(2)
    else:
        result["cooling_advantage_c"] = np.nan

    if ranch_lst_mean is not None:
        result["lst_delta_c"] = (pd.to_numeric(result["lst_c"], errors="coerce") - ranch_lst_mean).round(2)
    else:
        result["lst_delta_c"] = np.nan

    result = result.sort_values("thermal_comfort_score", ascending=False, na_position="last").reset_index(drop=True)

    covered_shade = result[result["shade_pct"].notna()]["paddock_id"].tolist()
    covered_lst = result[result["lst_c"].notna()]["paddock_id"].tolist()
    covered_score = result[result["thermal_comfort_score"].notna()]["paddock_id"].tolist()
    all_ids = result["paddock_id"].tolist()

    badges = {
        "shade_chm": qg.build_coverage_badge(
            "Paddock shade / CHM",
            covered_shade,
            all_ids,
            unit_label="paddocks",
            qualifying_note="CHM or tree-cover proxy",
        ),
        "lst": qg.build_coverage_badge(
            "Measured surface LST",
            covered_lst,
            all_ids,
            unit_label="paddocks",
            qualifying_note="relative LST anomaly vs. ranch mean",
        ),
        "score": qg.build_coverage_badge(
            "Thermal Comfort Score",
            covered_score,
            all_ids,
            unit_label="paddocks",
            qualifying_note="weights renormalized per available layers",
        ),
    }

    warnings = list(result.loc[result["is_partial"], "paddock_id"].map(lambda pid: f"{pid}: partial thermal layers"))
    if not covered_lst:
        warnings.append("LST unavailable for all paddocks; 10% thermal-anomaly weight renormalized.")

    refuges = pd.DataFrame()
    if heat_wave:
        grazeable = pd.to_numeric(result["grazeable_dm_kg_ha"], errors="coerce").fillna(0.0)
        eligible = result[
            (result["thermal_comfort_score"] >= float(min_refuge_score)) & (grazeable > 0)
        ].copy()
        if eligible.empty:
            eligible = result[result["thermal_comfort_score"] >= float(min_refuge_score)].copy()
            if not eligible.empty:
                warnings.append(
                    f"No paddock scores ≥ {min_refuge_score:.0f} with grazeable forage; "
                    "refuge ranking relaxed to thermal score."
                )
        if eligible.empty:
            eligible = result[grazeable > 0].copy()
            warnings.append(
                f"No paddock reaches a Thermal Comfort Score of {min_refuge_score:.0f}; "
                "ranking uses the coolest paddocks with grazeable forage."
            )
        eligible["rotation_priority"] = np.where(
            eligible["rotation_status"] == "READY_FOR_ROTATION", "Ready now", "Recovering / monitor"
        )
        refuges = eligible.head(int(top_n)).reset_index(drop=True)

    if result["thermal_comfort_score"].notna().any():
        treatment = (
            result.groupby("treatment", as_index=False)
            .agg(
                paddocks=("paddock_id", "count"),
                mean_comfort_score=("thermal_comfort_score", "mean"),
                mean_shade_pct=("shade_pct", "mean"),
                mean_ndmi=("latest_ndmi", "mean"),
                mean_twi_p95=("twi_p95", "mean"),
                mean_cooling_advantage_c=("cooling_advantage_c", "mean"),
            )
            .sort_values("mean_comfort_score", ascending=False)
        )
        for col in (
            "mean_comfort_score",
            "mean_shade_pct",
            "mean_ndmi",
            "mean_twi_p95",
            "mean_cooling_advantage_c",
        ):
            treatment[col] = treatment[col].round(2)
    else:
        treatment = pd.DataFrame()

    scored = result.set_index("paddock_id")
    joined = paddocks_gdf.copy()
    for column in (
        "thermal_comfort_score",
        "cooling_advantage_c",
        "lst_delta_c",
        "score_shade",
        "score_evap",
        "score_twi",
        "score_lst",
        "missing_layers",
        "is_partial",
    ):
        joined[column] = joined["paddock_id"].map(scored[column])
    joined = gpd.GeoDataFrame(joined, geometry="geometry", crs="EPSG:4326")

    return ThermalComfortBundle(
        paddocks=joined,
        forecast=forecast,
        current_thi=float(current_row["thi"]),
        current_level=str(current_row["thi_level"]),
        peak_thi=float(max_row["thi"]),
        peak_level=str(max_row["thi_level"]),
        heat_wave=heat_wave,
        heat_stress_days=int(forecast["heat_stress"].sum()),
        badges=badges,
        refuges=refuges,
        treatment_comparison=treatment,
        warnings=warnings,
    )
