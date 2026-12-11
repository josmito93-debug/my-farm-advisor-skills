"""Optical satellite quality gates and explicit coverage badge governance.

Rules:
- Optical satellite scenes require >= 95.0% cloud-free pixels (or cloud_frac <= 0.05).
- Rejected scenes are never interpolated or silently averaged.
- Missing sensor/drone/trial coverage is explicitly badged and never extrapolated as farm-wide averages.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd


MIN_CLOUD_FREE_PCT = 95.0


@dataclass
class SceneQualityGateResult:
    """Result of screening optical satellite time-series rows at the >= 95% cloud-free threshold."""

    accepted: pd.DataFrame
    rejected: pd.DataFrame
    total_scenes: int
    accepted_scenes: int
    rejected_scenes: int
    min_cloud_free_pct: float = MIN_CLOUD_FREE_PCT
    rejection_ledger: list[dict[str, Any]] = field(default_factory=list)

    @property
    def pass_rate_pct(self) -> float:
        if self.total_scenes <= 0:
            return 0.0
        return round(100.0 * self.accepted_scenes / self.total_scenes, 1)


@dataclass
class CoverageBadge:
    """Explicit coverage indicator that prevents partial data from being misread as farm-wide."""

    domain: str
    covered_units: int
    total_units: int
    unit_label: str = "fields"
    qualifying_note: str = ""

    @property
    def coverage_pct(self) -> float:
        if self.total_units <= 0:
            return 0.0
        return round(100.0 * self.covered_units / self.total_units, 1)

    @property
    def is_complete(self) -> bool:
        return self.total_units > 0 and self.covered_units == self.total_units

    @property
    def is_empty(self) -> bool:
        return self.covered_units <= 0

    @property
    def status_level(self) -> str:
        if self.is_complete:
            return "COMPLETE"
        if self.is_empty:
            return "UNAVAILABLE"
        return "PARTIAL"

    def format_badge(self) -> str:
        base = f"{self.domain}: {self.covered_units}/{self.total_units} {self.unit_label} ({self.coverage_pct:.1f}%)"
        if self.is_complete:
            suffix = "complete coverage"
        elif self.is_empty:
            suffix = "no coverage — metric unavailable"
        else:
            suffix = "partial coverage — do not extrapolate as farm-wide average"
        if self.qualifying_note:
            return f"[{self.status_level}] {base} — {suffix} ({self.qualifying_note})"
        return f"[{self.status_level}] {base} — {suffix}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "covered_units": self.covered_units,
            "total_units": self.total_units,
            "unit_label": self.unit_label,
            "coverage_pct": self.coverage_pct,
            "status_level": self.status_level,
            "is_complete": self.is_complete,
            "badge_text": self.format_badge(),
        }


def resolve_cloud_free_pct(row_or_df: pd.DataFrame) -> pd.Series:
    """Normalize cloud_free_pct from cloud_free_pct, valid_pixel_ratio, or cloud_frac columns."""
    if "cloud_free_pct" in row_or_df.columns:
        return pd.to_numeric(row_or_df["cloud_free_pct"], errors="coerce")
    if "valid_pixel_ratio" in row_or_df.columns:
        return pd.to_numeric(row_or_df["valid_pixel_ratio"], errors="coerce") * 100.0
    if "cloud_frac" in row_or_df.columns:
        return (1.0 - pd.to_numeric(row_or_df["cloud_frac"], errors="coerce")) * 100.0
    if "cloud_pct" in row_or_df.columns:
        return 100.0 - pd.to_numeric(row_or_df["cloud_pct"], errors="coerce")
    raise ValueError(
        "Optical scene table must include one of: 'cloud_free_pct', 'valid_pixel_ratio', 'cloud_frac', or 'cloud_pct'."
    )


def apply_optical_cloud_gate(
    scenes: pd.DataFrame,
    min_cloud_free_pct: float = MIN_CLOUD_FREE_PCT,
    id_col: str | None = None,
    date_col: str = "date",
) -> SceneQualityGateResult:
    """Filter optical scenes to those with >= min_cloud_free_pct and record a rejection ledger."""
    if scenes.empty:
        return SceneQualityGateResult(
            accepted=scenes.copy(),
            rejected=scenes.copy(),
            total_scenes=0,
            accepted_scenes=0,
            rejected_scenes=0,
            min_cloud_free_pct=min_cloud_free_pct,
            rejection_ledger=[],
        )

    df = scenes.copy()
    df["cloud_free_pct"] = resolve_cloud_free_pct(df)
    mask = df["cloud_free_pct"] >= float(min_cloud_free_pct)
    accepted = df.loc[mask].copy().reset_index(drop=True)
    rejected = df.loc[~mask].copy().reset_index(drop=True)

    ledger: list[dict[str, Any]] = []
    for _, row in rejected.iterrows():
        entry: dict[str, Any] = {
            "date": str(row.get(date_col, "")),
            "cloud_free_pct": None if pd.isna(row["cloud_free_pct"]) else round(float(row["cloud_free_pct"]), 2),
            "reason": f"cloud_free_pct < {min_cloud_free_pct:.1f}%",
        }
        if id_col and id_col in row:
            entry[id_col] = row[id_col]
        ledger.append(entry)

    return SceneQualityGateResult(
        accepted=accepted,
        rejected=rejected,
        total_scenes=len(df),
        accepted_scenes=len(accepted),
        rejected_scenes=len(rejected),
        min_cloud_free_pct=min_cloud_free_pct,
        rejection_ledger=ledger,
    )


def build_coverage_badge(
    domain: str,
    covered_ids: set[Any] | list[Any],
    total_ids: set[Any] | list[Any],
    unit_label: str = "fields",
    qualifying_note: str = "",
) -> CoverageBadge:
    """Construct an explicit CoverageBadge from covered and total identifier sets."""
    total_set = {str(x) for x in total_ids if x is not None and str(x).strip()}
    covered_set = {str(x) for x in covered_ids if x is not None and str(x).strip()} & total_set
    return CoverageBadge(
        domain=domain,
        covered_units=len(covered_set),
        total_units=len(total_set),
        unit_label=unit_label,
        qualifying_note=qualifying_note,
    )
