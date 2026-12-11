"""Livestock & Pasture Management (Potreros) for InnovaTech Bio Pillar 2.

Calibrates rotational grazing paddocks across tropical and temperate species
(Brachiaria, Panicum, Cynodon, Lolium), screens Sentinel-2 NDVI/EVI/NDMI scenes
at >= 95% cloud-free pixels, estimates available forage dry matter (kg DM/ha),
post-grazing recovery rates, and UGG/ha stocking alerts (OVERGRAZED,
RECOVERING, READY_FOR_ROTATION), and compares InnovaTech Bio inoculated vs.
untreated paddocks.
"""

from __future__ import annotations

import math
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

from core import crs_governance as crs_gov
from core import quality_gates as qg


UGG_LIVEWEIGHT_KG = 450.0
UGG_DAILY_INTAKE_KG_DM = 13.5  # 3.0% of 450 kg live weight


SPECIES_CALIBRATION: dict[str, dict[str, float]] = {
    "brachiaria": {
        "a_evi": 5200.0,
        "b_ndmi": 1800.0,
        "c_intercept": -350.0,
        "residual_dm_kg_ha": 1400.0,
        "entry_dm_kg_ha": 2600.0,
        "utilization_factor": 0.65,
    },
    "panicum": {
        "a_evi": 5600.0,
        "b_ndmi": 2000.0,
        "c_intercept": -400.0,
        "residual_dm_kg_ha": 1500.0,
        "entry_dm_kg_ha": 2800.0,
        "utilization_factor": 0.65,
    },
    "cynodon": {
        "a_evi": 4800.0,
        "b_ndmi": 1600.0,
        "c_intercept": -300.0,
        "residual_dm_kg_ha": 1200.0,
        "entry_dm_kg_ha": 2400.0,
        "utilization_factor": 0.70,
    },
    "lolium": {
        "a_evi": 5000.0,
        "b_ndmi": 1700.0,
        "c_intercept": -320.0,
        "residual_dm_kg_ha": 1300.0,
        "entry_dm_kg_ha": 2500.0,
        "utilization_factor": 0.68,
    },
}


def resolve_species_params(forage_species: str) -> dict[str, float]:
    """Match species string (e.g., 'Brachiaria brizantha') to calibration parameters."""
    lower = str(forage_species or "brachiaria").strip().lower()
    for key, params in SPECIES_CALIBRATION.items():
        if key in lower:
            return dict(params)
    return dict(SPECIES_CALIBRATION["brachiaria"])


def estimate_forage_biomass_kg_dm_ha(
    evi: float,
    ndmi: float,
    forage_species: str = "Brachiaria brizantha",
    residual_override_kg_ha: float | None = None,
) -> dict[str, float]:
    """Estimate total and grazeable forage dry matter (kg DM/ha) from EVI and NDMI."""
    params = resolve_species_params(forage_species)
    total_dm = max(
        0.0,
        params["a_evi"] * float(evi) + params["b_ndmi"] * float(ndmi) + params["c_intercept"],
    )
    residual_dm = (
        float(residual_override_kg_ha)
        if residual_override_kg_ha is not None and not pd.isna(residual_override_kg_ha)
        else params["residual_dm_kg_ha"]
    )
    util = params["utilization_factor"]
    grazeable_dm = max(0.0, total_dm - residual_dm) * util
    return {
        "total_dm_kg_ha": round(total_dm, 1),
        "residual_dm_kg_ha": round(residual_dm, 1),
        "grazeable_dm_kg_ha": round(grazeable_dm, 1),
        "utilization_factor": round(util, 2),
    }


def compute_carrying_capacity_ugg_ha(
    grazeable_dm_kg_ha: float,
    occupation_days: float = 4.0,
    daily_intake_kg_dm_per_ugg: float = UGG_DAILY_INTAKE_KG_DM,
) -> float:
    """Compute instantaneous rotational carrying capacity (UGG/ha) for the target occupation period."""
    days = max(float(occupation_days), 1.0)
    denom = float(daily_intake_kg_dm_per_ugg) * days
    if denom <= 0:
        return 0.0
    return round(max(0.0, float(grazeable_dm_kg_ha)) / denom, 2)


def classify_paddock_rotation_status(
    total_dm_kg_ha: float,
    residual_dm_kg_ha: float,
    entry_threshold_dm_kg_ha: float,
    latest_ndvi: float,
    latest_ndmi: float,
    current_stocking_ugg_ha: float,
    carrying_capacity_ugg_ha: float,
) -> str:
    """Classify paddock status into OVERGRAZED, RECOVERING, or READY_FOR_ROTATION."""
    if (
        total_dm_kg_ha < residual_dm_kg_ha
        or latest_ndmi < 0.05
        or (carrying_capacity_ugg_ha > 0 and current_stocking_ugg_ha > 1.15 * carrying_capacity_ugg_ha and total_dm_kg_ha < entry_threshold_dm_kg_ha)
    ):
        return "OVERGRAZED"
    if total_dm_kg_ha >= entry_threshold_dm_kg_ha and latest_ndvi >= 0.62:
        return "READY_FOR_ROTATION"
    return "RECOVERING"


@dataclass
class PastureMonitorBundle:
    """Complete rotational grazing monitoring package with coverage badges and treatment comparison."""

    paddocks_gdf: gpd.GeoDataFrame
    paddocks_summary: pd.DataFrame
    timeseries_accepted: pd.DataFrame
    timeseries_rejected: pd.DataFrame
    treatment_comparison: pd.DataFrame
    coverage_badge: qg.CoverageBadge
    scene_gate: qg.SceneQualityGateResult
    warnings: list[str] = field(default_factory=list)


def evaluate_pasture_paddocks(
    paddocks_path: str | Path,
    timeseries_path: str | Path,
    min_cloud_free_pct: float = qg.MIN_CLOUD_FREE_PCT,
) -> PastureMonitorBundle:
    """Load paddock boundaries and Sentinel-2 + weather time series, apply cloud gate, and compute UGG/ha metrics."""
    raw_gdf = gpd.read_file(paddocks_path)
    checked_gdf = crs_gov.assert_storage_crs(raw_gdf)
    enriched_gdf = crs_gov.enrich_with_metric_geometry(checked_gdf)

    ts_raw = pd.read_csv(timeseries_path)
    scene_gate = qg.apply_optical_cloud_gate(
        ts_raw, min_cloud_free_pct=min_cloud_free_pct, id_col="paddock_id"
    )
    ts = scene_gate.accepted.copy()
    if not ts.empty:
        ts["date_dt"] = pd.to_datetime(ts["date"])
        ts = ts.sort_values(["paddock_id", "date_dt"]).reset_index(drop=True)

    summary_rows: list[dict[str, Any]] = []
    covered_paddock_ids: set[str] = set()
    warnings: list[str] = []

    for _, pad in enriched_gdf.iterrows():
        pid = str(pad["paddock_id"])
        species = str(pad.get("forage_species", "Brachiaria brizantha"))
        params = resolve_species_params(species)
        res_dm = float(pad.get("target_residual_dm_kg_ha") or params["residual_dm_kg_ha"])
        entry_dm = float(pad.get("entry_threshold_dm_kg_ha") or params["entry_dm_kg_ha"])
        occ_days = float(pad.get("target_occupation_days") or 4.0)
        area_ha = float(pad["area_ha"])
        herd_ugg = float(pad.get("current_herd_ugg") or 0.0)
        current_ugg_ha = round(herd_ugg / area_ha, 2) if area_ha > 0 else 0.0

        p_ts = ts[ts["paddock_id"] == pid].copy() if not ts.empty else pd.DataFrame()
        if p_ts.empty:
            warnings.append(f"{pid}: no cloud-free Sentinel-2 scenes (>= {min_cloud_free_pct:.1f}%).")
            continue

        covered_paddock_ids.add(pid)

        # Attach biomass to each accepted scene
        dm_totals: list[float] = []
        for _, srow in p_ts.iterrows():
            bm = estimate_forage_biomass_kg_dm_ha(
                float(srow["evi"]), float(srow["ndmi"]), species, residual_override_kg_ha=res_dm
            )
            dm_totals.append(bm["total_dm_kg_ha"])
        p_ts["total_dm_kg_ha"] = dm_totals

        first_row = p_ts.iloc[0]
        latest_row = p_ts.iloc[-1]
        latest_bm = estimate_forage_biomass_kg_dm_ha(
            float(latest_row["evi"]), float(latest_row["ndmi"]), species, residual_override_kg_ha=res_dm
        )

        days_elapsed = max(
            1.0,
            float((latest_row["date_dt"] - first_row["date_dt"]).days),
        )
        recovery_rate_dm_day = round(
            (float(latest_bm["total_dm_kg_ha"]) - float(p_ts.iloc[0]["total_dm_kg_ha"])) / days_elapsed,
            2,
        )
        ndvi_slope_day = round(
            (float(latest_row["ndvi"]) - float(first_row["ndvi"])) / days_elapsed,
            4,
        )

        deficit_to_entry = max(0.0, entry_dm - latest_bm["total_dm_kg_ha"])
        if deficit_to_entry <= 0.0:
            est_days_to_ready = 0
        elif recovery_rate_dm_day > 5.0:
            est_days_to_ready = int(math.ceil(deficit_to_entry / recovery_rate_dm_day))
        else:
            est_days_to_ready = 21

        carrying_cap_ugg_ha = compute_carrying_capacity_ugg_ha(
            latest_bm["grazeable_dm_kg_ha"], occupation_days=occ_days
        )
        status = classify_paddock_rotation_status(
            total_dm_kg_ha=latest_bm["total_dm_kg_ha"],
            residual_dm_kg_ha=res_dm,
            entry_threshold_dm_kg_ha=entry_dm,
            latest_ndvi=float(latest_row["ndvi"]),
            latest_ndmi=float(latest_row["ndmi"]),
            current_stocking_ugg_ha=current_ugg_ha,
            carrying_capacity_ugg_ha=carrying_cap_ugg_ha,
        )

        summary_rows.append(
            {
                "paddock_id": pid,
                "paddock_name": str(pad.get("paddock_name", pid)),
                "treatment": str(pad.get("treatment", "untreated")),
                "forage_species": species,
                "area_ha": round(area_ha, 2),
                "usable_scenes": len(p_ts),
                "latest_date": str(latest_row["date"]),
                "latest_ndvi": round(float(latest_row["ndvi"]), 3),
                "latest_evi": round(float(latest_row["evi"]), 3),
                "latest_ndmi": round(float(latest_row["ndmi"]), 3),
                "total_dm_kg_ha": latest_bm["total_dm_kg_ha"],
                "residual_dm_kg_ha": latest_bm["residual_dm_kg_ha"],
                "entry_threshold_dm_kg_ha": round(entry_dm, 1),
                "grazeable_dm_kg_ha": latest_bm["grazeable_dm_kg_ha"],
                "recovery_rate_kg_dm_ha_day": recovery_rate_dm_day,
                "ndvi_recovery_per_day": ndvi_slope_day,
                "est_days_to_entry": est_days_to_ready,
                "current_herd_ugg": round(herd_ugg, 1),
                "current_stocking_ugg_ha": current_ugg_ha,
                "carrying_capacity_ugg_ha": carrying_cap_ugg_ha,
                "stocking_pressure_ratio": round(
                    current_ugg_ha / carrying_cap_ugg_ha, 2
                )
                if carrying_cap_ugg_ha > 0
                else np.nan,
                "rotation_status": status,
                "cumulative_gdd": round(float(p_ts["gdd_daily"].sum()), 1),
                "cumulative_precip_mm": round(float(p_ts["precip_mm"].sum()), 1),
            }
        )

    summary_df = pd.DataFrame(summary_rows)
    joined_gdf = enriched_gdf.merge(
        summary_df.drop(columns=["paddock_name", "treatment", "forage_species", "area_ha"], errors="ignore"),
        on="paddock_id",
        how="left",
    )
    joined_gdf = gpd.GeoDataFrame(joined_gdf, geometry="geometry", crs="EPSG:4326")

    badge = qg.build_coverage_badge(
        domain="Rotational Grazing Paddocks (Potreros)",
        covered_ids=covered_paddock_ids,
        total_ids=set(enriched_gdf["paddock_id"].astype(str)),
        unit_label="paddocks",
        qualifying_note=f"Sentinel-2 scene gate >=95% cloud-free: {scene_gate.accepted_scenes}/{scene_gate.total_scenes} scenes",
    )

    treatment_comparison = _compare_paddock_treatments(summary_df)

    return PastureMonitorBundle(
        paddocks_gdf=joined_gdf,
        paddocks_summary=summary_df,
        timeseries_accepted=scene_gate.accepted,
        timeseries_rejected=scene_gate.rejected,
        treatment_comparison=treatment_comparison,
        coverage_badge=badge,
        scene_gate=scene_gate,
        warnings=warnings,
    )


def _compare_paddock_treatments(summary_df: pd.DataFrame) -> pd.DataFrame:
    """Compare InnovaTech Bio inoculated paddocks against untreated paddocks."""
    if summary_df.empty:
        return pd.DataFrame()
    grouped = (
        summary_df.groupby("treatment", as_index=False)
        .agg(
            paddocks=("paddock_id", "count"),
            total_area_ha=("area_ha", "sum"),
            mean_total_dm_kg_ha=("total_dm_kg_ha", "mean"),
            mean_grazeable_dm_kg_ha=("grazeable_dm_kg_ha", "mean"),
            mean_recovery_rate_kg_dm_ha_day=("recovery_rate_kg_dm_ha_day", "mean"),
            mean_carrying_capacity_ugg_ha=("carrying_capacity_ugg_ha", "mean"),
            ready_paddocks=("rotation_status", lambda s: int((s == "READY_FOR_ROTATION").sum())),
            overgrazed_paddocks=("rotation_status", lambda s: int((s == "OVERGRAZED").sum())),
        )
        .sort_values("treatment")
    )
    for col in (
        "total_area_ha",
        "mean_total_dm_kg_ha",
        "mean_grazeable_dm_kg_ha",
        "mean_recovery_rate_kg_dm_ha_day",
        "mean_carrying_capacity_ugg_ha",
    ):
        grouped[col] = grouped[col].round(2)
    return grouped
