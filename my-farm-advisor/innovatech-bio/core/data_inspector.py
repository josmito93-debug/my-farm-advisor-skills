"""Consolidated multi-pillar data inspector and export helpers for InnovaTech Bio.

Builds a non-extrapolating Master Field & Paddock Data Table, per-column
coverage counts, and structured JSON/Markdown KPI summaries across both
Runtime Data and Sample Fixtures modes.
"""

from __future__ import annotations

import json
from typing import Any

import pandas as pd


def build_master_table(
    trial_bundle: Any,
    roi: Any,
    pasture: Any,
    thermal: Any | None,
    orchard: Any,
    runtime_bundle: Any | None = None,
) -> pd.DataFrame:
    """Consolidate per-field / per-unit metrics across all pillars without hiding NaNs."""
    if runtime_bundle is not None and hasattr(runtime_bundle, "fields"):
        base = runtime_bundle.fields.drop(columns=["geometry"], errors="ignore").copy()
        base = base.rename(columns={"field_id": "unit_id"})
        if "area_acres" not in base.columns and "area_ha" in base.columns:
            base["area_acres"] = (base["area_ha"].astype(float) * 2.47105381).round(2)
        keep_cols = [
            c
            for c in (
                "unit_id",
                "county_name",
                "crop_name",
                "area_acres",
                "area_ha",
                "gdd",
                "precip_mm",
                "heat_stress_days",
                "soil_available",
                "veg_available",
                "dem_available",
                "latest_ndvi",
                "twi_p95",
            )
            if c in base.columns
        ]
        master = base[keep_cols].copy()
    else:
        # Sample Fixtures mode: union of trial zones, pasture paddocks, and orchard units.
        frames = []
        if hasattr(trial_bundle, "zones_df") and not trial_bundle.zones_df.empty:
            cols = [c for c in ("zone_id", "crop", "treatment", "area_ha", "yield_ton_ha") if c in trial_bundle.zones_df.columns]
            tdf = trial_bundle.zones_df[cols].copy()
            tdf = tdf.rename(columns={"zone_id": "unit_id", "crop": "crop_name"})
            frames.append(tdf)
        if hasattr(pasture, "paddocks_summary") and not pasture.paddocks_summary.empty:
            cols = [c for c in ("paddock_id", "forage_species", "treatment", "area_ha") if c in pasture.paddocks_summary.columns]
            pdf = pasture.paddocks_summary[cols].copy()
            pdf = pdf.rename(columns={"paddock_id": "unit_id", "forage_species": "crop_name"})
            frames.append(pdf)
        if hasattr(orchard, "unit_diagnostics") and not orchard.unit_diagnostics.empty:
            odf = orchard.unit_diagnostics[["unit_id", "crop_variety"]].copy()
            odf = odf.rename(columns={"crop_variety": "crop_name"})
            frames.append(odf)
        if not frames:
            return pd.DataFrame(columns=["unit_id"])
        master = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["unit_id"], keep="first")
        if "area_ha" in master.columns:
            master["area_acres"] = (master["area_ha"].astype(float) * 2.47105381).round(2)

    # Merge Trial zone metrics
    if hasattr(trial_bundle, "zones_df") and not trial_bundle.zones_df.empty:
        tcols = [c for c in ("zone_id", "treatment", "yield_ton_ha", "ndvi_auc") if c in trial_bundle.zones_df.columns]
        tdf = trial_bundle.zones_df[tcols].rename(columns={"zone_id": "unit_id"})
        for col in tdf.columns:
            if col != "unit_id" and col in master.columns:
                tdf = tdf.drop(columns=[col])
        if len(tdf.columns) > 1:
            master = master.merge(tdf, on="unit_id", how="left")

    # Merge Pasture summary metrics
    if hasattr(pasture, "paddocks_summary") and not pasture.paddocks_summary.empty:
        pcols = [
            c
            for c in ("paddock_id", "grazeable_dm_kg_ha", "carrying_capacity_ugg_ha", "rotation_status")
            if c in pasture.paddocks_summary.columns
        ]
        pdf = pasture.paddocks_summary[pcols].rename(columns={"paddock_id": "unit_id"})
        master = master.merge(pdf, on="unit_id", how="left")

    # Merge Thermal comfort metrics
    if thermal is not None and hasattr(thermal, "paddocks") and not thermal.paddocks.empty:
        th_cols = [
            c
            for c in (
                "paddock_id",
                "thermal_comfort_score",
                "shade_pct",
                "latest_ndmi",
                "twi_p95",
                "lst_c",
                "cooling_advantage_c",
            )
            if c in thermal.paddocks.columns
        ]
        th_df = thermal.paddocks[th_cols].rename(columns={"paddock_id": "unit_id"})
        for col in th_df.columns:
            if col != "unit_id" and col in master.columns:
                th_df = th_df.drop(columns=[col])
        if len(th_df.columns) > 1:
            master = master.merge(th_df, on="unit_id", how="left")

    # Merge Orchard diagnostics & alert severity
    if hasattr(orchard, "unit_diagnostics") and not orchard.unit_diagnostics.empty:
        odf = orchard.unit_diagnostics[["unit_id", "z_ndre"]].copy()
        if hasattr(orchard, "alerts_df") and not orchard.alerts_df.empty:
            adf = orchard.alerts_df[["unit_id", "severity"]].rename(columns={"severity": "alert_severity"})
            odf = odf.merge(adf, on="unit_id", how="left")
        else:
            odf["alert_severity"] = "NONE"
        master = master.merge(odf, on="unit_id", how="left")

    return master.reset_index(drop=True)


def compute_column_coverage(master: pd.DataFrame) -> pd.DataFrame:
    """Return explicit non-null coverage counts for every key metric column."""
    total = len(master)
    if total == 0:
        return pd.DataFrame(columns=["Metric", "Covered", "Total", "Coverage %"])
    rows = []
    for col in master.columns:
        if col == "unit_id":
            continue
        covered = int(master[col].notna().sum())
        rows.append(
            {
                "Metric": col,
                "Covered": covered,
                "Total": total,
                "Coverage %": round(100.0 * covered / total, 1),
            }
        )
    return pd.DataFrame(rows)


def build_kpi_summary_json(
    trial_bundle: Any,
    roi: Any,
    pasture: Any,
    thermal: Any | None,
    orchard: Any,
    master: pd.DataFrame,
    runtime_bundle: Any | None = None,
) -> str:
    """Serialize a structured JSON summary of KPIs, coverage, and caveats."""
    payload: dict[str, Any] = {
        "mode": "runtime" if runtime_bundle is not None else "sample_fixtures",
        "grower": getattr(runtime_bundle, "display_name", "Sample Fixtures"),
        "total_units": len(master),
        "bio_input_roi": {
            "product_name": roi.product_name,
            "matched_replicates": roi.matched_replicates,
            "synthetic_npk_offset_pct": round(float(roi.synthetic_npk_offset_pct), 2),
            "net_margin_delta_usd_ha": round(float(roi.net_margin_delta_usd_ha), 2),
            "bio_input_roi_pct": round(float(roi.bio_input_roi_pct), 2),
        },
        "pasture_thermal": {
            "paddocks_with_forage": len(pasture.paddocks_summary),
            "peak_thi": round(float(thermal.peak_thi), 1) if thermal is not None else None,
            "peak_level": thermal.peak_level if thermal is not None else None,
        },
        "orchard_alerts": {
            "total_alerts": len(orchard.alerts_df),
            "critical": int((orchard.alerts_df["severity"] == "CRITICAL").sum()) if not orchard.alerts_df.empty else 0,
            "watch": int((orchard.alerts_df["severity"] == "WATCH").sum()) if not orchard.alerts_df.empty else 0,
        },
        "coverage_badges": {
            "trial": trial_bundle.coverage_badge.to_dict(),
            "pasture": pasture.coverage_badge.to_dict(),
            "orchard": orchard.coverage_badge.to_dict(),
        },
    }
    return json.dumps(payload, indent=2)
