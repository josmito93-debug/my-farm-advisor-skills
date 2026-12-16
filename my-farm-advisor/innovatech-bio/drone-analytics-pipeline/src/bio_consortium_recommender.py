"""Deterministic Biological Consortium Recommender per VRT Zone.

Assigns ``consortium_profile``, ``priority`` (HIGH | MEDIUM | LOW),
``recommended_rate_l_ha`` (respecting base prescription rate and explicit bounds),
and an explainable ``rationale`` to each VRT prescription zone (k = 3..5) using
available agronomic and microclimate indicators (vigor/NDVI, NDRE, TWI, CSSI,
and heat/moisture stress flags) without guessing when layers are missing.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

PRIORITY_ORDER: dict[str, int] = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


def _opt_float(row: Any, *keys: str) -> float | None:
    for key in keys:
        if key in row and row[key] is not None and not pd.isna(row[key]):
            return float(row[key])
    return None


def _opt_bool(row: Any, key: str, default: bool) -> bool:
    if key in row and row[key] is not None and not pd.isna(row[key]):
        return bool(row[key])
    return bool(default)


def recommend_consortium_for_zones(
    zones_df: pd.DataFrame,
    cssi: float | None = None,
    heat_stress: bool = False,
    moisture_stress: bool = False,
    min_rate_l_ha: float = 5.0,
    max_rate_l_ha: float = 60.0,
) -> pd.DataFrame:
    """Attach biological consortium recommendations to each VRT zone."""
    if zones_df is None or zones_df.empty:
        return zones_df

    if min_rate_l_ha > max_rate_l_ha:
        raise ValueError("min_rate_l_ha must be <= max_rate_l_ha.")

    out = zones_df.copy()
    profiles: list[str] = []
    priorities: list[str] = []
    rec_rates: list[float] = []
    rationales: list[str] = []

    for _, row in out.iterrows():
        base_rate = float(row.get("rate_l_ha", 20.0))
        vigor_val = _opt_float(row, "vigor_idx", "vigor", "ndvi", "mean_ndvi")
        ndre_val = _opt_float(row, "ndre", "mean_ndre")
        twi_val = _opt_float(row, "twi", "mean_twi")
        row_cssi = _opt_float(row, "cssi")
        cssi_val = row_cssi if row_cssi is not None else (float(cssi) if cssi is not None and not pd.isna(cssi) else None)
        zone_heat = _opt_bool(row, "heat_stress", heat_stress)
        zone_moisture = _opt_bool(row, "moisture_stress", moisture_stress)

        missing_notes: list[str] = []
        if vigor_val is None:
            missing_notes.append("vigor/NDVI unavailable")
        if ndre_val is None:
            missing_notes.append("NDRE unavailable")
        if twi_val is None:
            missing_notes.append("TWI unavailable")
        if cssi_val is None:
            missing_notes.append("CSSI unavailable")

        reasons_parts: list[str] = []
        if (vigor_val is not None and vigor_val < 0.45) or zone_heat or zone_moisture:
            profile = "stress-resilience"
            priority = "HIGH"
            rate = base_rate * 1.10
            if vigor_val is not None and vigor_val < 0.45:
                reasons_parts.append(f"low vigor ({vigor_val:.2f})")
            if zone_heat:
                reasons_parts.append("heat stress active")
            if zone_moisture:
                reasons_parts.append("moisture deficit active")
            reason = "Abiotic stress mitigation: " + ", ".join(reasons_parts)
        elif twi_val is not None and twi_val > 8.5:
            profile = "root-protection"
            priority = "HIGH"
            rate = base_rate * 1.05
            reason = f"High wetness/saturation risk (TWI {twi_val:.1f} > 8.5)"
        elif (
            (vigor_val is not None and vigor_val < 0.65)
            or (ndre_val is not None and ndre_val < 0.32)
            or (cssi_val is not None and cssi_val < 60.0)
        ):
            profile = "nutrient-mobilizing"
            priority = "MEDIUM"
            rate = base_rate
            if ndre_val is not None and ndre_val < 0.32:
                reasons_parts.append(f"low NDRE ({ndre_val:.2f})")
            if vigor_val is not None and vigor_val < 0.65:
                reasons_parts.append(f"moderate vigor ({vigor_val:.2f})")
            if cssi_val is not None and cssi_val < 60.0:
                reasons_parts.append(f"rotation-constrained CSSI ({cssi_val:.1f})")
            reason = "Nutrient mobilization: " + ", ".join(reasons_parts)
        elif vigor_val is None and ndre_val is None and twi_val is None:
            profile = "nutrient-mobilizing"
            priority = "MEDIUM"
            rate = base_rate
            reason = "Baseline VRT rate preserved (insufficient canopy/terrain layers)"
        else:
            profile = "maintenance"
            priority = "LOW"
            rate = base_rate * 0.90
            reason = f"High vigor ({vigor_val:.2f}); maintenance bio-consortium" if vigor_val is not None else "Healthy canopy; maintenance bio-consortium"

        bounded_rate = round(max(min_rate_l_ha, min(max_rate_l_ha, rate)), 1)
        if missing_notes:
            reason = f"{reason} (missing: {', '.join(missing_notes)})"

        profiles.append(profile)
        priorities.append(priority)
        rec_rates.append(bounded_rate)
        rationales.append(reason)

    out["consortium_profile"] = profiles
    out["priority"] = priorities
    out["recommended_rate_l_ha"] = rec_rates
    out["rationale"] = rationales
    return out


def sort_zones_by_priority(zones_df: pd.DataFrame) -> pd.DataFrame:
    """Return zones ordered deterministically by priority (HIGH -> MEDIUM -> LOW), then recommended rate."""
    if zones_df is None or zones_df.empty or "priority" not in zones_df.columns:
        return zones_df
    ranked = zones_df.copy()
    ranked["_prio_rank"] = ranked["priority"].map(lambda p: PRIORITY_ORDER.get(str(p).upper(), 99))
    sort_cols = ["_prio_rank"]
    ascending = [True]
    if "recommended_rate_l_ha" in ranked.columns:
        sort_cols.append("recommended_rate_l_ha")
        ascending.append(False)
    return ranked.sort_values(sort_cols, ascending=ascending).drop(columns=["_prio_rank"]).reset_index(drop=True)
