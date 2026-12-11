"""Bio-Input ROI & Synthetic Fertilizer Offset Calculator for InnovaTech Bio Pillar 1.

Supports row crops (corn, soybeans, wheat), Andean/horticultural crops (potato,
garlic, vegetables), and perennial/tropical systems with microbial soil & seed
inoculants.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


DEFAULT_CROP_PRICES_USD_TON: dict[str, float] = {
    "corn": 210.0,
    "soybeans": 430.0,
    "potato": 280.0,
    "garlic": 1450.0,
    "vegetables": 520.0,
    "avocado": 1650.0,
    "coffee": 2400.0,
}


@dataclass
class BioInputRoiSummary:
    """Economic, NPK offset, and stress-resilience summary for an InnovaTech Bio trial."""

    trial_id: str
    product_name: str
    matched_replicates: int
    total_zones: int
    coverage_complete: bool
    baseline_npk_total_kg_ha: float
    treated_npk_total_kg_ha: float
    synthetic_npk_offset_kg_ha: float
    synthetic_npk_offset_pct: float
    fertilizer_cost_savings_usd_ha: float
    bio_input_cost_usd_ha: float
    net_input_cost_delta_usd_ha: float
    mean_yield_delta_ton_ha: float
    mean_yield_delta_pct: float
    gross_revenue_lift_usd_ha: float
    net_margin_delta_usd_ha: float
    bio_input_roi_pct: float
    mean_cv_reduction_pct: float
    stress_resilience_rating: str
    replicate_economics: pd.DataFrame

    def to_dict(self) -> dict[str, Any]:
        return {
            "trial_id": self.trial_id,
            "product_name": self.product_name,
            "matched_replicates": self.matched_replicates,
            "total_zones": self.total_zones,
            "coverage_complete": self.coverage_complete,
            "baseline_npk_total_kg_ha": self.baseline_npk_total_kg_ha,
            "treated_npk_total_kg_ha": self.treated_npk_total_kg_ha,
            "synthetic_npk_offset_kg_ha": self.synthetic_npk_offset_kg_ha,
            "synthetic_npk_offset_pct": self.synthetic_npk_offset_pct,
            "fertilizer_cost_savings_usd_ha": self.fertilizer_cost_savings_usd_ha,
            "bio_input_cost_usd_ha": self.bio_input_cost_usd_ha,
            "net_input_cost_delta_usd_ha": self.net_input_cost_delta_usd_ha,
            "mean_yield_delta_ton_ha": self.mean_yield_delta_ton_ha,
            "mean_yield_delta_pct": self.mean_yield_delta_pct,
            "gross_revenue_lift_usd_ha": self.gross_revenue_lift_usd_ha,
            "net_margin_delta_usd_ha": self.net_margin_delta_usd_ha,
            "bio_input_roi_pct": self.bio_input_roi_pct,
            "mean_cv_reduction_pct": self.mean_cv_reduction_pct,
            "stress_resilience_rating": self.stress_resilience_rating,
        }


def compute_npk_offset_and_savings(protocol: dict[str, Any]) -> dict[str, float]:
    """Compute synthetic NPK reduction (kg/ha and %) and USD/ha fertilizer cost savings."""
    base_npk = dict(protocol.get("baseline_npk_kg_ha") or {"N": 0.0, "P2O5": 0.0, "K2O": 0.0})
    treat_npk = dict(protocol.get("treated_npk_kg_ha") or {"N": 0.0, "P2O5": 0.0, "K2O": 0.0})
    unit_costs = dict(protocol.get("fertilizer_unit_cost_usd_kg") or {"N": 1.15, "P2O5": 1.30, "K2O": 0.85})

    nutrients = sorted(set(base_npk.keys()) | set(treat_npk.keys()))
    base_total = sum(float(base_npk.get(k, 0.0)) for k in nutrients)
    treat_total = sum(float(treat_npk.get(k, 0.0)) for k in nutrients)
    offset_kg = base_total - treat_total
    offset_pct = (100.0 * offset_kg / base_total) if base_total > 0 else 0.0

    savings_usd = 0.0
    for k in nutrients:
        delta_k = float(base_npk.get(k, 0.0)) - float(treat_npk.get(k, 0.0))
        savings_usd += delta_k * float(unit_costs.get(k, 1.0))

    return {
        "baseline_npk_total_kg_ha": round(base_total, 2),
        "treated_npk_total_kg_ha": round(treat_total, 2),
        "synthetic_npk_offset_kg_ha": round(offset_kg, 2),
        "synthetic_npk_offset_pct": round(offset_pct, 2),
        "fertilizer_cost_savings_usd_ha": round(savings_usd, 2),
    }


def classify_stress_resilience(
    mean_cv_reduction_pct: float,
    mean_yield_delta_pct: float,
    stress_context: dict[str, Any],
) -> str:
    """Rate yield stability under drought/heat stress."""
    heat_days = float(stress_context.get("heat_stress_days_gte_32c", 0.0))
    dry_spell = float(stress_context.get("max_dry_spell_days", 0.0))
    under_stress = heat_days >= 15.0 or dry_spell >= 12.0

    if mean_yield_delta_pct > 0.0 and mean_cv_reduction_pct >= 3.0:
        return "HIGH_STRESS_BUFFERING" if under_stress else "HIGH_UNIFORMITY_LIFT"
    if mean_yield_delta_pct > 0.0 and mean_cv_reduction_pct >= 0.0:
        return "MODERATE_STABILITY_GAIN"
    return "NEUTRAL_OR_VARIABLE"


def evaluate_trial_roi(
    bundle: Any,
    override_bio_cost_usd_ha: float | None = None,
    override_crop_price_usd_ton: float | None = None,
) -> BioInputRoiSummary:
    """Compute replicate-level and trial-level ROI, NPK offset %, and net margin (USD/ha)."""
    protocol = bundle.protocol
    npk_info = compute_npk_offset_and_savings(protocol)
    bio_cost = float(
        override_bio_cost_usd_ha
        if override_bio_cost_usd_ha is not None
        else protocol.get("bio_input_cost_usd_ha", 45.0)
    )
    default_price = float(protocol.get("crop_price_usd_ton", 210.0))
    fert_savings = npk_info["fertilizer_cost_savings_usd_ha"]

    pairs = bundle.paired_replicates.copy()
    if pairs.empty:
        raise ValueError("Cannot compute ROI without matched Treated/Control replicate pairs.")

    econ_rows: list[dict[str, Any]] = []
    for _, row in pairs.iterrows():
        crop_key = str(row["crop"]).lower()
        crop_price = (
            float(override_crop_price_usd_ton)
            if override_crop_price_usd_ton is not None
            else float(protocol.get("crop_price_usd_ton") or DEFAULT_CROP_PRICES_USD_TON.get(crop_key, default_price))
        )
        dy_ton = float(row["delta_yield_ton_ha"])
        rev_lift = dy_ton * crop_price
        net_margin = rev_lift + fert_savings - bio_cost
        roi_pct = (100.0 * net_margin / bio_cost) if bio_cost > 0 else 0.0

        rec = dict(row)
        rec["crop_price_usd_ton"] = round(crop_price, 2)
        rec["fertilizer_savings_usd_ha"] = round(fert_savings, 2)
        rec["bio_input_cost_usd_ha"] = round(bio_cost, 2)
        rec["gross_revenue_lift_usd_ha"] = round(rev_lift, 2)
        rec["net_margin_delta_usd_ha"] = round(net_margin, 2)
        rec["bio_input_roi_pct"] = round(roi_pct, 1)
        econ_rows.append(rec)

    econ_df = pd.DataFrame(econ_rows)
    mean_dy_ton = round(float(econ_df["delta_yield_ton_ha"].mean()), 3)
    mean_dy_pct = round(float(econ_df["delta_yield_pct"].mean()), 2)
    mean_rev_lift = round(float(econ_df["gross_revenue_lift_usd_ha"].mean()), 2)
    mean_net_margin = round(float(econ_df["net_margin_delta_usd_ha"].mean()), 2)
    mean_roi_pct = round((100.0 * mean_net_margin / bio_cost) if bio_cost > 0 else 0.0, 1)
    mean_cv_red = round(float(econ_df["cv_reduction_pct"].mean()), 2)

    rating = classify_stress_resilience(mean_cv_red, mean_dy_pct, bundle.stress_context)

    return BioInputRoiSummary(
        trial_id=bundle.trial_id,
        product_name=str(protocol.get("product_name", "InnovaTech Bio Protocol")),
        matched_replicates=len(econ_df),
        total_zones=len(bundle.zones_df),
        coverage_complete=bundle.coverage_badge.is_complete,
        baseline_npk_total_kg_ha=npk_info["baseline_npk_total_kg_ha"],
        treated_npk_total_kg_ha=npk_info["treated_npk_total_kg_ha"],
        synthetic_npk_offset_kg_ha=npk_info["synthetic_npk_offset_kg_ha"],
        synthetic_npk_offset_pct=npk_info["synthetic_npk_offset_pct"],
        fertilizer_cost_savings_usd_ha=fert_savings,
        bio_input_cost_usd_ha=round(bio_cost, 2),
        net_input_cost_delta_usd_ha=round(bio_cost - fert_savings, 2),
        mean_yield_delta_ton_ha=mean_dy_ton,
        mean_yield_delta_pct=mean_dy_pct,
        gross_revenue_lift_usd_ha=mean_rev_lift,
        net_margin_delta_usd_ha=mean_net_margin,
        bio_input_roi_pct=mean_roi_pct,
        mean_cv_reduction_pct=mean_cv_red,
        stress_resilience_rating=rating,
        replicate_economics=econ_df,
    )
