"""Tree & Orchard Early-Warning Alert System for InnovaTech Bio Pillar 3.

Supports sub-parcel orchard blocks and individual tree-crown units. Applies the
>= 95% cloud-free optical gate, computes rolling baseline Z-scores and sudden
dips across NDVI, NDRE, NDWI, and NDMI, tracks canopy cover thinning, and emits
georeferenced LOW / WATCH / CRITICAL alert pins as GeoJSON and CSV with targeted
biological intervention recommendations.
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

from core import crs_governance as crs_gov
from core import quality_gates as qg


SEVERITY_RANK = {"CRITICAL": 3, "WATCH": 2, "LOW": 1}

RECOMMENDATIONS: dict[str, str] = {
    "CRITICAL": (
        "Scout within 48h. Sample roots and leaves for pathogens/nematodes, verify "
        "irrigation and drainage, and apply a targeted InnovaTech Bio soil consortium "
        "(plus foliar biostimulant) only after confirming the stress driver."
    ),
    "WATCH": (
        "Scout within 7 days. Check soil moisture, root-zone compaction, and early "
        "nutrient deficiency; plan a preventive InnovaTech Bio drench or foliar "
        "biostimulant application before symptoms become visible."
    ),
    "LOW": (
        "Monitor next acquisition. Verify the flag is not a phenology or atmosphere "
        "artifact; no immediate intervention required."
    ),
}


@dataclass
class OrchardAlert:
    alert_id: str
    unit_id: str
    unit_type: str
    crop_variety: str
    treatment: str
    date: str
    severity: str
    primary_trigger: str
    z_ndre: float | None
    delta_ndre: float | None
    ndre: float | None
    ndvi: float | None
    ndwi: float | None
    ndmi: float | None
    canopy_cover_pct: float | None
    canopy_thinning_pct: float | None
    lon: float
    lat: float
    recommended_intervention: str

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class OrchardAlertBundle:
    alerts: list[OrchardAlert]
    units_gdf: gpd.GeoDataFrame
    unit_diagnostics: pd.DataFrame
    accepted_timeseries: pd.DataFrame
    rejected_timeseries: pd.DataFrame
    coverage_badge: qg.CoverageBadge
    scene_gate: qg.SceneQualityGateResult
    warnings: list[str] = field(default_factory=list)

    @property
    def alerts_df(self) -> pd.DataFrame:
        if not self.alerts:
            return pd.DataFrame()
        return pd.DataFrame([a.to_dict() for a in self.alerts]).sort_values(
            ["severity", "unit_id"],
            key=lambda s: s.map(SEVERITY_RANK) if s.name == "severity" else s,
            ascending=[False, True],
        )

    def alerts_geojson(self) -> dict[str, Any]:
        features: list[dict[str, Any]] = []
        for a in self.alerts:
            props = a.to_dict()
            lon = props.pop("lon")
            lat = props.pop("lat")
            features.append(
                {
                    "type": "Feature",
                    "properties": props,
                    "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
                }
            )
        return {
            "type": "FeatureCollection",
            "name": "innotech_bio_orchard_alerts",
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
            "features": features,
        }


def _z_score(value: float, baseline: pd.Series) -> float | None:
    clean = pd.to_numeric(baseline, errors="coerce").dropna()
    if len(clean) < 3:
        return None
    mean = float(clean.mean())
    std = float(clean.std(ddof=1))
    denom = max(std, 0.015)
    return round((float(value) - mean) / denom, 3)


def _severity(z_ndre: float | None, delta_ndre: float | None, water_stress: bool, thinning_pct: float | None) -> tuple[str | None, str]:
    """Classify an alert severity and primary trigger from Z-score, dip, and thinning signals."""
    if (z_ndre is not None and z_ndre <= -2.5) or (
        delta_ndre is not None and delta_ndre <= -0.08 and water_stress
    ):
        trigger = "NDRE Z-score collapse" if z_ndre is not None and z_ndre <= -2.5 else "Sudden NDRE dip with active water stress"
        return "CRITICAL", trigger
    if (
        (z_ndre is not None and -2.5 < z_ndre <= -1.5)
        or (delta_ndre is not None and delta_ndre <= -0.05)
        or (thinning_pct is not None and thinning_pct >= 8.0)
    ):
        if delta_ndre is not None and delta_ndre <= -0.05:
            trigger = "Sudden NDRE dip"
        elif thinning_pct is not None and thinning_pct >= 8.0:
            trigger = "Canopy thinning"
        else:
            trigger = "NDRE Z-score watch"
        return "WATCH", trigger
    if z_ndre is not None and -1.5 < z_ndre <= -1.0:
        return "LOW", "Mild NDRE Z-score deviation"
    return None, ""


def evaluate_orchard_alerts(
    blocks_path: str | Path,
    timeseries_path: str | Path,
    min_cloud_free_pct: float = qg.MIN_CLOUD_FREE_PCT,
    baseline_scenes: int = 3,
) -> OrchardAlertBundle:
    """Detect early orchard stress alerts from boundary and time-series files."""
    raw_gdf = gpd.read_file(blocks_path)
    ts_raw = pd.read_csv(timeseries_path)
    return evaluate_orchard_timeseries(
        raw_gdf,
        ts_raw,
        min_cloud_free_pct=min_cloud_free_pct,
        baseline_scenes=baseline_scenes,
    )


def evaluate_orchard_timeseries(
    units_input: gpd.GeoDataFrame,
    timeseries_df: pd.DataFrame,
    min_cloud_free_pct: float = qg.MIN_CLOUD_FREE_PCT,
    baseline_scenes: int = 3,
) -> OrchardAlertBundle:
    """Detect early orchard stress alerts from in-memory boundaries and time series."""
    checked_gdf = crs_gov.assert_storage_crs(units_input)
    units_gdf = crs_gov.enrich_with_metric_geometry(checked_gdf)

    ts_raw = timeseries_df.copy()
    scene_gate = qg.apply_optical_cloud_gate(
        ts_raw, min_cloud_free_pct=min_cloud_free_pct, id_col="unit_id"
    )
    ts = scene_gate.accepted.copy()
    if not ts.empty:
        ts["date_dt"] = pd.to_datetime(ts["date"])
        ts = ts.sort_values(["unit_id", "date_dt"]).reset_index(drop=True)

    alerts: list[OrchardAlert] = []
    diagnostics: list[dict[str, Any]] = []
    warnings: list[str] = []
    covered_units: set[str] = set()

    for _, unit in units_gdf.iterrows():
        uid = str(unit["unit_id"])
        u_ts = ts[ts["unit_id"] == uid].copy() if not ts.empty else pd.DataFrame()
        if u_ts.empty:
            warnings.append(f"{uid}: no cloud-free scenes (>= {min_cloud_free_pct:.1f}%).")
            diagnostics.append(
                {
                    "unit_id": uid,
                    "unit_type": str(unit.get("unit_type", "block")),
                    "crop_variety": str(unit.get("crop_variety", "")),
                    "treatment": str(unit.get("treatment", "")),
                    "latest_date": None,
                    "usable_scenes": 0,
                    "ndvi": np.nan,
                    "ndre": np.nan,
                    "ndwi": np.nan,
                    "ndmi": np.nan,
                    "canopy_cover_pct": np.nan,
                    "canopy_thinning_pct": np.nan,
                    "z_ndvi": np.nan,
                    "z_ndre": np.nan,
                    "z_ndwi": np.nan,
                    "z_ndmi": np.nan,
                    "delta_ndvi": np.nan,
                    "delta_ndre": np.nan,
                    "delta_ndmi": np.nan,
                    "water_stress": False,
                    "alert_severity": "NONE",
                    "primary_trigger": "",
                }
            )
            continue
        covered_units.add(uid)

        latest = u_ts.iloc[-1]
        prev = u_ts.iloc[-2] if len(u_ts) >= 2 else None
        baseline = u_ts.iloc[:-1].tail(max(baseline_scenes, 3))

        z_ndre = _z_score(float(latest["ndre"]), baseline["ndre"])
        z_ndvi = _z_score(float(latest["ndvi"]), baseline["ndvi"])
        z_ndwi = _z_score(float(latest["ndwi"]), baseline["ndwi"])
        z_ndmi = _z_score(float(latest["ndmi"]), baseline["ndmi"])

        delta_ndre = round(float(latest["ndre"]) - float(prev["ndre"]), 4) if prev is not None else None
        delta_ndvi = round(float(latest["ndvi"]) - float(prev["ndvi"]), 4) if prev is not None else None
        delta_ndmi = round(float(latest["ndmi"]) - float(prev["ndmi"]), 4) if prev is not None else None

        baseline_cover = pd.to_numeric(baseline["canopy_cover_pct"], errors="coerce").mean()
        thinning_pct = (
            round(100.0 * (float(baseline_cover) - float(latest["canopy_cover_pct"])) / float(baseline_cover), 2)
            if pd.notna(baseline_cover) and float(baseline_cover) > 0
            else None
        )

        water_stress = bool(float(latest["ndwi"]) < 0.10 or (delta_ndmi is not None and delta_ndmi <= -0.07))
        severity, trigger = _severity(z_ndre, delta_ndre, water_stress, thinning_pct)

        diagnostics.append(
            {
                "unit_id": uid,
                "unit_type": str(unit.get("unit_type", "block")),
                "crop_variety": str(unit.get("crop_variety", "")),
                "treatment": str(unit.get("treatment", "")),
                "latest_date": str(latest["date"]),
                "usable_scenes": len(u_ts),
                "ndvi": round(float(latest["ndvi"]), 3),
                "ndre": round(float(latest["ndre"]), 3),
                "ndwi": round(float(latest["ndwi"]), 3),
                "ndmi": round(float(latest["ndmi"]), 3),
                "canopy_cover_pct": round(float(latest["canopy_cover_pct"]), 1),
                "canopy_thinning_pct": thinning_pct,
                "z_ndvi": z_ndvi,
                "z_ndre": z_ndre,
                "z_ndwi": z_ndwi,
                "z_ndmi": z_ndmi,
                "delta_ndvi": delta_ndvi,
                "delta_ndre": delta_ndre,
                "delta_ndmi": delta_ndmi,
                "water_stress": water_stress,
                "alert_severity": severity or "NONE",
                "primary_trigger": trigger or "",
            }
        )

        if severity:
            alerts.append(
                OrchardAlert(
                    alert_id=f"{uid}-{latest['date']}",
                    unit_id=uid,
                    unit_type=str(unit.get("unit_type", "block")),
                    crop_variety=str(unit.get("crop_variety", "")),
                    treatment=str(unit.get("treatment", "")),
                    date=str(latest["date"]),
                    severity=severity,
                    primary_trigger=trigger,
                    z_ndre=z_ndre,
                    delta_ndre=delta_ndre,
                    ndre=round(float(latest["ndre"]), 3),
                    ndvi=round(float(latest["ndvi"]), 3),
                    ndwi=round(float(latest["ndwi"]), 3),
                    ndmi=round(float(latest["ndmi"]), 3),
                    canopy_cover_pct=round(float(latest["canopy_cover_pct"]), 1),
                    canopy_thinning_pct=thinning_pct,
                    lon=float(unit["centroid_lon"]),
                    lat=float(unit["centroid_lat"]),
                    recommended_intervention=RECOMMENDATIONS[severity],
                )
            )

    diagnostics_df = pd.DataFrame(diagnostics)
    joined = units_gdf.merge(
        diagnostics_df.drop(columns=["unit_type", "crop_variety", "treatment"], errors="ignore"),
        on="unit_id",
        how="left",
    )
    joined = gpd.GeoDataFrame(joined, geometry="geometry", crs="EPSG:4326")

    badge = qg.build_coverage_badge(
        domain="Orchard & Tree-Crown Early Warning",
        covered_ids=covered_units,
        total_ids=set(units_gdf["unit_id"].astype(str)),
        unit_label="units",
        qualifying_note=f"Optical scene gate >=95% cloud-free: {scene_gate.accepted_scenes}/{scene_gate.total_scenes} scenes",
    )

    return OrchardAlertBundle(
        alerts=alerts,
        units_gdf=joined,
        unit_diagnostics=diagnostics_df,
        accepted_timeseries=scene_gate.accepted,
        rejected_timeseries=scene_gate.rejected,
        coverage_badge=badge,
        scene_gate=scene_gate,
        warnings=warnings,
    )
