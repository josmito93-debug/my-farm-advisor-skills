"""Consolidated multi-pillar data inspector and export helpers for InnovaTech Bio.

Unifies Final Project (grower-intelligence-dashboard) field metrics, seasonal
weather, crop history, CSSI, Soil Health Score, and NDVI scenes with all four
InnovaTech Bio pillars without extrapolating missing data.
"""

from __future__ import annotations

import json
from typing import Any

import geopandas as gpd
import pandas as pd

from core import geometry_composer as gc
from core import i18n as tr

_FP_MERGE_COLS = (
    "unit_id",
    "display_name",
    "mean_gdd",
    "mean_precip",
    "mean_heat_days",
    "mean_heavy_rain_days",
    "mean_dry_spell",
    "climate_years",
    "dominant_crop_latest",
    "corn_share_latest",
    "soy_share_latest",
    "rotation_sequence",
    "cssi",
    "cssi_class",
    "max_corn_run",
    "predicted_next_crop",
    "avg_om_pct",
    "avg_ph",
    "total_aws_inches",
    "avg_cec",
    "avg_clay_pct",
    "avg_sand_pct",
    "dominant_soil",
    "drainage_class",
    "erosion_risk",
    "soil_health_score",
    "soil_health_class",
    "ndvi_available",
    "ndvi_years",
    "ndvi_peak_mean",
    "ndvi_season_mean",
    "ndvi_cumulative_mean",
    "ndvi_dip_count",
    "canopy_vigor",
)


def build_master_table(
    trial_bundle: Any,
    roi: Any,
    pasture: Any,
    thermal: Any | None,
    orchard: Any,
    runtime_bundle: Any | None = None,
    final_project: Any | None = None,
) -> pd.DataFrame:
    """Consolidate per-field / per-unit metrics across Final Project + all pillars."""
    if runtime_bundle is not None and hasattr(runtime_bundle, "fields"):
        base = runtime_bundle.fields.drop(columns=["geometry"], errors="ignore").copy()
        base = base.rename(columns={"field_id": "unit_id"})
        if "area_acres" not in base.columns and "area_ha" in base.columns:
            base["area_acres"] = (base["area_ha"].astype(float) * 2.47105381).round(2)
        keep_cols = [
            c
            for c in (
                "unit_id",
                "grower_slug",
                "county_name",
                "crop_name",
                "area_acres",
                "area_ha",
                "centroid_lat",
                "centroid_lon",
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
        frames = []
        if hasattr(trial_bundle, "zones_df") and not trial_bundle.zones_df.empty:
            cols = [c for c in ("zone_id", "crop", "treatment", "area_ha", "yield_ton_ha") if c in trial_bundle.zones_df.columns]
            tdf = trial_bundle.zones_df[cols].copy().rename(columns={"zone_id": "unit_id", "crop": "crop_name"})
            frames.append(tdf)
        if hasattr(pasture, "paddocks_summary") and not pasture.paddocks_summary.empty:
            cols = [c for c in ("paddock_id", "forage_species", "treatment", "area_ha") if c in pasture.paddocks_summary.columns]
            pdf = pasture.paddocks_summary[cols].copy().rename(columns={"paddock_id": "unit_id", "forage_species": "crop_name"})
            frames.append(pdf)
        if hasattr(orchard, "unit_diagnostics") and not orchard.unit_diagnostics.empty:
            odf = orchard.unit_diagnostics[["unit_id", "crop_variety"]].copy().rename(columns={"crop_variety": "crop_name"})
            frames.append(odf)
        if not frames:
            return pd.DataFrame(columns=["unit_id"])
        master = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["unit_id"], keep="first")
        if "area_ha" in master.columns:
            master["area_acres"] = (master["area_ha"].astype(float) * 2.47105381).round(2)

    # Merge Final Project field_metrics (CSSI, Soil Health Score, seasonal climate, NDVI season metrics)
    if final_project is not None and hasattr(final_project, "field_metrics") and not final_project.field_metrics.empty:
        fp_df = final_project.field_metrics.copy()
        fp_cols = [c for c in _FP_MERGE_COLS if c in fp_df.columns]
        fp_sub = fp_df[fp_cols].rename(columns={"ndvi_available": "ndvi_available_fp"})
        for col in list(fp_sub.columns):
            if col != "unit_id" and col in master.columns:
                fp_sub = fp_sub.drop(columns=[col])
        if len(fp_sub.columns) > 1:
            master = master.merge(fp_sub, on="unit_id", how="left")

    # Merge Trial zone metrics + paired replicate economics
    if hasattr(trial_bundle, "zones_df") and not trial_bundle.zones_df.empty:
        tcols = [c for c in ("zone_id", "field_id", "treatment", "replicate", "yield_ton_ha", "yield_cv_pct", "ndvi_auc") if c in trial_bundle.zones_df.columns]
        tdf = trial_bundle.zones_df[tcols].copy()
        join_col = "field_id" if "field_id" in tdf.columns and tdf["field_id"].isin(master["unit_id"]).any() else "zone_id"
        tdf = tdf.rename(columns={join_col: "unit_id"}).drop(columns=["zone_id", "field_id"], errors="ignore")
        if hasattr(roi, "replicate_economics") and not roi.replicate_economics.empty and "replicate" in tdf.columns:
            econ = roi.replicate_economics[["replicate", "net_margin_delta_usd_ha"]].rename(
                columns={"net_margin_delta_usd_ha": "pair_net_margin_delta_usd_ha"}
            )
            tdf = tdf.merge(econ, on="replicate", how="left")
            tdf["pair_npk_offset_pct"] = round(float(roi.synthetic_npk_offset_pct), 2)
        for col in list(tdf.columns):
            if col != "unit_id" and col in master.columns:
                tdf = tdf.drop(columns=[col])
        if len(tdf.columns) > 1:
            master = master.merge(tdf.drop_duplicates(subset=["unit_id"]), on="unit_id", how="left")

    # Merge Pasture summary metrics
    if hasattr(pasture, "paddocks_summary") and not pasture.paddocks_summary.empty:
        pcols = [c for c in ("paddock_id", "grazeable_dm_kg_ha", "carrying_capacity_ugg_ha", "rotation_status") if c in pasture.paddocks_summary.columns]
        pdf = pasture.paddocks_summary[pcols].rename(columns={"paddock_id": "unit_id"})
        master = master.merge(pdf, on="unit_id", how="left")

    # Merge Thermal comfort metrics
    if thermal is not None and hasattr(thermal, "paddocks") and not thermal.paddocks.empty:
        th_cols = [c for c in ("paddock_id", "thermal_comfort_score", "shade_pct", "latest_ndmi", "twi_p95", "lst_c", "cooling_advantage_c") if c in thermal.paddocks.columns]
        th_df = thermal.paddocks[th_cols].rename(columns={"paddock_id": "unit_id"})
        for col in list(th_df.columns):
            if col != "unit_id" and col in master.columns:
                th_df = th_df.drop(columns=[col])
        if len(th_df.columns) > 1:
            master = master.merge(th_df, on="unit_id", how="left")

    # Merge Orchard diagnostics & alert severity
    if hasattr(orchard, "unit_diagnostics") and not orchard.unit_diagnostics.empty:
        odf = orchard.unit_diagnostics[["unit_id", "z_ndre", "delta_ndre"]].copy()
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


def build_unified_geojson(
    master: pd.DataFrame,
    runtime_bundle: Any | None = None,
    trial_bundle: Any | None = None,
) -> bytes:
    """Export unified master attributes joined to EPSG:4326 field polygons."""
    if runtime_bundle is not None and hasattr(runtime_bundle, "fields"):
        geom_df = runtime_bundle.fields[["field_id", "geometry"]].rename(columns={"field_id": "unit_id"})
    elif trial_bundle is not None and hasattr(trial_bundle, "zones_gdf"):
        id_col = "zone_id" if "zone_id" in trial_bundle.zones_gdf.columns else "field_id"
        geom_df = trial_bundle.zones_gdf[[id_col, "geometry"]].rename(columns={id_col: "unit_id"})
    else:
        return gc.to_geojson_bytes(gpd.GeoDataFrame())
    merged = geom_df.merge(master, on="unit_id", how="left")
    gdf = gc.compose_fields(gpd.GeoDataFrame(merged, geometry="geometry", crs="EPSG:4326"), source_layer="unified_master")
    return gc.to_geojson_bytes(gdf)


def build_kpi_summary_json(
    trial_bundle: Any,
    roi: Any,
    pasture: Any,
    thermal: Any | None,
    orchard: Any,
    master: pd.DataFrame,
    runtime_bundle: Any | None = None,
    final_project: Any | None = None,
) -> str:
    """Serialize a structured JSON summary of KPIs, Final Project context, and coverage."""
    fp_info: dict[str, Any] = {"available": False, "fields": 0}
    if final_project is not None and hasattr(final_project, "field_metrics") and not final_project.field_metrics.empty:
        fm = final_project.field_metrics
        soil_cov = int(fm["soil_available"].sum()) if "soil_available" in fm.columns else 0
        ndvi_cov = int(fm["ndvi_available"].sum()) if "ndvi_available" in fm.columns else 0
        fp_info = {
            "available": True,
            "fields": len(fm),
            "soil_coverage": f"{soil_cov}/{len(fm)}",
            "ndvi_coverage": f"{ndvi_cov}/{len(fm)}",
            "mean_cssi": round(float(fm["cssi"].mean()), 1) if "cssi" in fm.columns and fm["cssi"].notna().any() else None,
            "sources": getattr(final_project, "sources", []),
        }

    payload: dict[str, Any] = {
        "mode": "runtime" if runtime_bundle is not None else "sample_fixtures",
        "grower": getattr(runtime_bundle, "display_name", "Sample Fixtures"),
        "total_units": len(master),
        "final_project": fp_info,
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


def build_suite_report(
    trial_bundle: Any,
    roi: Any,
    pasture: Any,
    orchard: Any,
    thermal: Any | None = None,
    lang: str = "en",
    final_project: Any | None = None,
    latest_spray: dict[str, Any] | None = None,
) -> str:
    """Build the bilingual Markdown executive report across Final Project + all pillars."""
    lines = [
        tr.t(lang, "report_title"),
        "",
        tr.t(lang, "report_coverage"),
        f"- {tr.localized_badge(trial_bundle.coverage_badge, lang)}",
        f"- {tr.localized_badge(pasture.coverage_badge, lang)}",
        f"- {tr.localized_badge(orchard.coverage_badge, lang)}",
    ]
    if final_project is not None and hasattr(final_project, "field_metrics") and not final_project.field_metrics.empty:
        fm = final_project.field_metrics
        soil_cov = f"{int(fm['soil_available'].sum())}/{len(fm)}" if "soil_available" in fm.columns else "0/0"
        ndvi_cov = f"{int(fm['ndvi_available'].sum())}/{len(fm)}" if "ndvi_available" in fm.columns else "0/0"
        mean_cssi = f"{float(fm['cssi'].mean()):.1f}" if "cssi" in fm.columns and fm["cssi"].notna().any() else tr.t(lang, "n_a")
        lines.extend(
            [
                "",
                tr.t(lang, "report_fp_heading"),
                tr.t(lang, "report_fp_line", fields=len(fm), cssi=mean_cssi, soil=soil_cov, ndvi=ndvi_cov),
            ]
        )

    lines.extend(
        [
            "",
            tr.t(lang, "report_pillar1"),
            tr.t(lang, "report_product", name=roi.product_name),
            tr.t(lang, "report_matched_replicates", matched=roi.matched_replicates, total=roi.total_zones),
            tr.t(lang, "report_npk_offset", pct=roi.synthetic_npk_offset_pct, kg=roi.synthetic_npk_offset_kg_ha),
            tr.t(lang, "report_fertilizer_savings", value=roi.fertilizer_cost_savings_usd_ha),
            tr.t(lang, "report_yield_lift", value=roi.mean_yield_delta_pct),
            tr.t(lang, "report_net_margin_delta", value=roi.net_margin_delta_usd_ha),
            tr.t(lang, "report_bio_roi", value=roi.bio_input_roi_pct),
            tr.t(lang, "report_stress_resilience", value=roi.stress_resilience_rating),
        ]
    )
    if latest_spray:
        lines.extend(
            [
                "",
                tr.t(lang, "report_spray_heading"),
                tr.t(
                    lang,
                    "report_spray_line",
                    date=latest_spray.get("date", ""),
                    status=latest_spray.get("status", ""),
                    score=latest_spray.get("score", 0),
                    reason=latest_spray.get("reason", ""),
                ),
            ]
        )

    lines.extend(["", tr.t(lang, "report_pillar2")])
    summary = pasture.paddocks_summary
    if not summary.empty:
        for _, row in summary.iterrows():
            lines.append(
                tr.t(
                    lang,
                    "report_paddock_line",
                    paddock=row["paddock_id"],
                    treatment=row["treatment"],
                    species=row["forage_species"],
                    dm=row["total_dm_kg_ha"],
                    ugg=row["carrying_capacity_ugg_ha"],
                    status=row["rotation_status"],
                )
            )
    if thermal is not None:
        lines.extend(
            [
                "",
                tr.t(lang, "report_thermal_heading"),
                f"- {thermal.banner_text}",
                tr.t(lang, "report_shade_chm", value=tr.localized_badge(thermal.badges["shade_chm"], lang)),
                tr.t(lang, "report_lst", value=tr.localized_badge(thermal.badges["lst"], lang)),
            ]
        )
        if thermal.heat_wave and not thermal.refuges.empty:
            refuges = ", ".join(
                f"{row['paddock_id']} ({row['thermal_comfort_score']:.1f}, {row['cooling_advantage_c']:+.2f} °C)"
                for _, row in thermal.refuges.iterrows()
            )
            lines.append(tr.t(lang, "report_heat_refuge", value=refuges))
        else:
            lines.append(tr.t(lang, "report_no_heatwave"))
    lines.extend(["", tr.t(lang, "report_pillar3")])
    alerts = orchard.alerts_df
    if alerts.empty:
        lines.append(tr.t(lang, "report_no_alerts"))
    else:
        for _, row in alerts.iterrows():
            lines.append(
                tr.t(
                    lang,
                    "report_alert_line",
                    severity=row["severity"],
                    unit=row["unit_id"],
                    trigger=row["primary_trigger"],
                    intervention=row["recommended_intervention"],
                )
            )
    lines.extend(
        [
            "",
            tr.t(lang, "report_caveats"),
            tr.t(lang, "report_caveat_cloud"),
            tr.t(lang, "report_caveat_partial"),
            tr.t(lang, "report_caveat_models"),
            tr.t(lang, "report_caveat_drone"),
            "",
        ]
    )
    return "\n".join(lines)
