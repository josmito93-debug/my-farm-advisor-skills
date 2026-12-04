#!/usr/bin/env python3
"""Deterministic, data-backed interpretation text for the dashboard."""

from __future__ import annotations

from typing import Any, Iterable

import pandas as pd

from grower_data import GrowerBundle


def _fmt(value: Any, digits: int = 1, suffix: str = "") -> str:
    try:
        if value is None or pd.isna(value):
            return "n/a"
        return f"{float(value):,.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return str(value)


def _pct(value: Any) -> str:
    return _fmt(value, 1, "%")


def build_findings(bundle: GrowerBundle) -> list[str]:
    k = bundle.kpis
    fields = bundle.field_metrics
    findings: list[str] = []

    findings.append(
        f"{k['display_name']} ({k['state']}) manages {_fmt(k['total_acres'], 1)} acres "
        f"across {k['fields']} fields in {k['county']} County. "
        f"The latest CDL year ({k['latest_cdl_year']}) is "
        f"{_pct(k['corn_share'])} corn and {_pct(k['soy_share'])} soybeans."
    )

    continuous = fields[fields["max_corn_run"].fillna(0) >= 5]
    if len(continuous):
        names = ", ".join(continuous["field_key"].astype(str).tolist())
        findings.append(
            f"{len(continuous)} field(s) are corn in all five CDL years "
            f"({names}). This is the clearest cropping-system sustainability risk "
            "in the current data."
        )
    elif k["row_crop_fields"]:
        findings.append(
            "No field is continuous corn across all five CDL years; the rotation "
            "pattern is comparatively diversified."
        )

    if k["mean_cssi"] is not None:
        findings.append(
            f"Mean Cropping System Sustainability Index (CSSI) is "
            f"{_fmt(k['mean_cssi'], 1)}/100, with a median of "
            f"{_fmt(k['median_cssi'], 1)}/100. CSSI is a screening indicator built "
            "from rotation evenness, legume frequency, and corn-run length."
        )
    else:
        findings.append(
            "No row-crop field received a CSSI score; the grower's fields are "
            "perennial or lack a usable crop sequence."
        )

    heat = k["mean_heat_days"]
    heat_label = "high" if heat is not None and heat >= 30 else "moderate" if heat is not None and heat >= 15 else "low"
    precip = k["mean_precip"]
    precip_label = "dry" if precip is not None and precip < 450 else "wet" if precip is not None and precip > 600 else "near-normal"
    findings.append(
        f"Growing-season climate averages {_fmt(k['mean_gdd'], 0)} GDD, "
        f"{_fmt(precip, 0)} mm precipitation, and {_fmt(heat, 1)} heat-stress days "
        f"(Tmax >= 32 C). Heat exposure is {heat_label}; seasonal moisture is "
        f"{precip_label} relative to the 450-600 mm screening band."
    )

    soil_fields = int(k["soil_fields"])
    if soil_fields == 0:
        findings.append(
            "No SSURGO soil summaries are available for this grower, so the soil "
            "health score cannot be computed. This is a coverage gap, not evidence "
            "that the soils are poor."
        )
    else:
        soil_rows = fields[fields["soil_available"]]
        findings.append(
            f"Soil summaries cover {soil_fields}/{k['fields']} fields. Covered fields "
            f"span OM {_fmt(soil_rows['avg_om_pct'].min(), 1)}-"
            f"{_fmt(soil_rows['avg_om_pct'].max(), 1)}%, AWC "
            f"{_fmt(soil_rows['total_aws_inches'].min(), 1)}-"
            f"{_fmt(soil_rows['total_aws_inches'].max(), 1)} in, and pH "
            f"{_fmt(soil_rows['avg_ph'].min(), 1)}-"
            f"{_fmt(soil_rows['avg_ph'].max(), 1)}. Soil health scores are "
            f"diagnostic and should not be read as grower-wide averages."
        )

    ndvi_fields = int(k["ndvi_fields"])
    if ndvi_fields == 0:
        findings.append(
            "No Sentinel NDVI summaries are available for this grower, so canopy "
            "vigor/stress cannot be screened from imagery."
        )
    else:
        ndvi_rows = fields[fields["ndvi_available"]]
        findings.append(
            f"Sentinel NDVI covers {ndvi_fields}/{k['fields']} fields. Mean peak NDVI "
            f"across covered field-years is {_fmt(ndvi_rows['ndvi_peak_mean'].mean(), 2)}; "
            "use the Soil & Canopy tab for field-level screening and treat the result "
            "as a stress flag, not a yield estimate."
        )

    findings.append(
        "CDL labels stop at 2023, so 2024-2025 crop years are unclassified. Weather is "
        "NASA POWER reanalysis sampled at field centroids, and boundaries are OSM "
        "polygons; both are screening inputs, not legal or on-farm measurements."
    )
    return findings


def build_actions(bundle: GrowerBundle) -> list[str]:
    k = bundle.kpis
    fields = bundle.field_metrics
    actions: list[str] = []

    continuous = fields[fields["max_corn_run"].fillna(0) >= 5]
    if len(continuous):
        names = ", ".join(continuous["field_key"].astype(str).tolist())
        actions.append(
            f"Evaluate a soybean, cover-crop, or longer rotation on the continuous-corn "
            f"fields ({names}). Confirm herbicide carryover, drainage, and agronomic fit "
            "with an agronomist before changing the rotation."
        )

    if k["mean_heat_days"] is not None and k["mean_heat_days"] >= 30:
        actions.append(
            "Heat exposure is high. Review hybrid maturity, planting window, and "
            "irrigation capacity, and use the Weather & Climate tab to compare heat "
            "stress across years."
        )

    if k["mean_precip"] is not None and k["mean_precip"] < 450:
        actions.append(
            "Seasonal moisture is on the dry side. Prioritize drought scouting, "
            "water-storage checks, and fields with low available water capacity."
        )
    elif k["mean_precip"] is not None and k["mean_precip"] > 600:
        actions.append(
            "Seasonal moisture is high. Prioritize drainage, trafficability, and "
            "wet-canopy disease scouting in the wettest years."
        )

    if k["soil_fields"] < k["fields"]:
        actions.append(
            f"Soil coverage is {k['soil_fields']}/{k['fields']} fields. Collect SSURGO "
            "or lab soil samples on the uncovered fields before making grower-wide "
            "fertility or soil-health claims."
        )
    if k["soil_fields"]:
        low_awc = fields[fields["total_aws_inches"].notna()].nsmallest(3, "total_aws_inches")
        if len(low_awc):
            names = ", ".join(low_awc["field_key"].astype(str).tolist())
            actions.append(
                f"Prioritize drought scouting on the lowest-AWC covered fields "
                f"({names}); AWC is a storage indicator, not a current moisture reading."
            )

    if k["ndvi_fields"] < k["fields"]:
        actions.append(
            f"Sentinel NDVI covers {k['ndvi_fields']}/{k['fields']} fields. Expand the "
            "existing Assignment 3 NDVI workflow to the remaining fields to make canopy "
            "stress a grower-wide screening metric."
        )

    actions.append(
        "Verify field boundaries and CDL labels before operational decisions. OSM "
        "polygons are volunteer-mapped, and CDL is a 30 m pixel composition product, "
        "not a management record."
    )
    return actions


def _markdown_table(frame: pd.DataFrame) -> str:
    columns = [str(column) for column in frame.columns]
    lines = [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for _, row in frame.iterrows():
        values = [str(row[column]) for column in frame.columns]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def coverage_table(bundle: GrowerBundle) -> pd.DataFrame:
    rows = []
    labels = {
        "boundaries": "Field boundaries",
        "weather": "Daily weather",
        "cdl": "CDL crop history",
        "rotation": "Rotation summary",
        "soil": "SSURGO soil summary",
        "ndvi": "Sentinel NDVI",
    }
    for key, label in labels.items():
        item = bundle.coverage.get(key, {})
        rows.append(
            {
                "Product": label,
                "Covered fields": item.get("covered", 0),
                "Total fields": item.get("total", 0),
                "Coverage": f"{item.get('pct', 0.0):.1f}%",
            }
        )
    return pd.DataFrame(rows)


def build_interpretation(bundle: GrowerBundle) -> str:
    k = bundle.kpis
    lines = [
        f"# {k['display_name']} ({k['state']}) - Grower Intelligence Summary",
        "",
        "## Snapshot",
        "",
        f"- **Location:** {k['county']} County, {k['state']}",
        f"- **Scale:** {k['fields']} fields across {k['farms']} farm(s), {_fmt(k['total_acres'], 1)} acres",
        f"- **Latest CDL mix ({k['latest_cdl_year']}):** {_pct(k['corn_share'])} corn / {_pct(k['soy_share'])} soybeans",
        f"- **Climate:** {_fmt(k['mean_gdd'], 0)} GDD, {_fmt(k['mean_precip'], 0)} mm seasonal precipitation, {_fmt(k['mean_heat_days'], 1)} heat-stress days",
        f"- **Cropping system:** mean CSSI {_fmt(k['mean_cssi'], 1)}/100; {k['continuous_corn_fields']} continuous-corn field(s)",
        f"- **Coverage:** soil {k['soil_fields']}/{k['fields']}; NDVI {k['ndvi_fields']}/{k['fields']}",
        "",
        "## What stands out",
        "",
    ]
    lines.extend(f"- {finding}" for finding in build_findings(bundle))
    lines.extend(["", "## Actionable takeaways", ""])
    lines.extend(f"- {action}" for action in build_actions(bundle))
    lines.extend(["", "## Data coverage", ""])
    table = coverage_table(bundle)
    lines.append(_markdown_table(table))
    lines.extend(
        [
            "",
            "## Caveats",
            "",
            "- Soil and canopy metrics are coverage-aware; they are not grower-wide averages when coverage is partial.",
            "- CSSI is a transparent cropping-system indicator, not a carbon, soil-health, or sustainability certification.",
            "- Weather is gridded reanalysis, CDL is a 30 m classification, and OSM boundaries are volunteer-mapped.",
            "- CDL covers 2019-2023; 2024-2025 crop labels are unavailable.",
            "",
            "_Generated from runtime data-pipeline artifacts. No farm data were fabricated or downloaded by this workflow._",
            "",
        ]
    )
    return "\n".join(lines)


def grower_comparison(bundles: Iterable[GrowerBundle]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for bundle in bundles:
        k = bundle.kpis
        rows.append(
            {
                "grower_slug": k["grower_slug"],
                "display_name": k["display_name"],
                "state": k["state"],
                "county": k["county"],
                "fields": k["fields"],
                "total_acres": k["total_acres"],
                "latest_cdl_year": k["latest_cdl_year"],
                "corn_share_pct": k["corn_share"],
                "soy_share_pct": k["soy_share"],
                "mean_gdd": k["mean_gdd"],
                "mean_precip_mm": k["mean_precip"],
                "mean_heat_days": k["mean_heat_days"],
                "continuous_corn_fields": k["continuous_corn_fields"],
                "mean_cssi": k["mean_cssi"],
                "soil_fields": k["soil_fields"],
                "ndvi_fields": k["ndvi_fields"],
            }
        )
    return pd.DataFrame(rows)
