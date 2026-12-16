"""Deterministic Biological Consortium Recommender per VRT Zone.

Assigns ``consortium_profile``, ``priority`` (HIGH | MEDIUM | LOW),
``recommended_rate_l_ha`` (bounded), and an explainable ``rationale`` to each
VRT prescription zone without extrapolating missing layers.
"""

from __future__ import annotations

from typing import Any

import pandas as pd


def recommend_consortium_for_zones(
    zones_df: pd.DataFrame,
    cssi: float | None = None,
    heat_stress: bool = False,
    min_rate_l_ha: float = 5.0,
    max_rate_l_ha: float = 60.0,
) -> pd.DataFrame:
    """Attach biological consortium recommendations to each VRT zone."""
    if zones_df is None or zones_df.empty:
        return zones_df

    out = zones_df.copy()
    profiles: list[str] = []
    priorities: list[str] = []
    rec_rates: list[float] = []
    rationales: list[str] = []

    for _, row in out.iterrows():
        base_rate = float(row.get("rate_l_ha", 20.0))
        vigor = row.get("vigor_idx", row.get("ndvi", row.get("mean_ndvi")))
        twi = row.get("twi", row.get("mean_twi"))

        missing_notes: list[str] = []
        if vigor is None or pd.isna(vigor):
            missing_notes.append("vigor/NDVI unavailable")
            vigor_val: float | None = None
        else:
            vigor_val = float(vigor)

        if twi is None or pd.isna(twi):
            missing_notes.append("TWI unavailable")
            twi_val: float | None = None
        else:
            twi_val = float(twi)

        if cssi is None or pd.isna(cssi):
            missing_notes.append("CSSI unavailable")
            cssi_val: float | None = None
        else:
            cssi_val = float(cssi)

        if vigor_val is not None and (vigor_val < 0.45 or heat_stress):
            profile = "stress-resilience"
            priority = "HIGH"
            rate = base_rate * 1.10
            reason = f"Low vigor ({vigor_val:.2f})" + (" + heat stress" if heat_stress else "")
        elif twi_val is not None and twi_val > 8.5:
            profile = "root-protection"
            priority = "HIGH"
            rate = base_rate * 1.05
            reason = f"High wetness index (TWI {twi_val:.1f} > 8.5)"
        elif (vigor_val is not None and vigor_val < 0.65) or (cssi_val is not None and cssi_val < 60.0):
            profile = "nutrient-mobilizing"
            priority = "MEDIUM"
            rate = base_rate
            reason = "Moderate vigor / rotation-constrained zone"
        else:
            profile = "maintenance"
            priority = "LOW"
            rate = base_rate * 0.90
            reason = "High vigor zone; maintenance bio-consortium"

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
