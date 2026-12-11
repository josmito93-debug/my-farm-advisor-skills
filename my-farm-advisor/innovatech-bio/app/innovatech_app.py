#!/usr/bin/env python3
"""InnovaTech Bio unified digital intelligence dashboard.

Run from the repository root:

    export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime
    PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
    "${PY}" -m streamlit run \
        my-farm-advisor/innovatech-bio/app/innovatech_app.py

The app ships with bundled lightweight fixtures and can read a runtime folder
with the same filenames for grower-specific data.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

APP_DIR = Path(__file__).resolve().parent
SUITE_DIR = APP_DIR.parent
for path in (
    SUITE_DIR,
    SUITE_DIR / "bio-input-intelligence" / "src",
    SUITE_DIR / "pasture-livestock-monitor" / "src",
    SUITE_DIR / "tree-orchard-alerts" / "src",
    SUITE_DIR / "drone-analytics-pipeline" / "src",
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import drone_ingest as di  # noqa: E402
import micro_topography as mt  # noqa: E402
import orchard_alerts as oa  # noqa: E402
import pasture_metrics as pm  # noqa: E402
import roi_calculator as rc  # noqa: E402
import thermal_comfort as thm  # noqa: E402
import vrt_prescription as vp  # noqa: E402
import yield_eval as ye  # noqa: E402
from core import fixture_factory as ff  # noqa: E402
from core import quality_gates as qg  # noqa: E402


st.set_page_config(
    page_title="InnovaTech Bio · Digital Intelligence Suite",
    page_icon="🌱",
    layout="wide",
    initial_sidebar_state="expanded",
)

PALETTE = {
    "ink": "#10241c",
    "muted": "#5b6f66",
    "green": "#1f7a4d",
    "lime": "#8ec641",
    "amber": "#d99a1b",
    "red": "#c0392b",
    "blue": "#2b6cb0",
    "bg": "#f6f8f5",
}

CSS = f"""
<style>
.block-container {{ padding-top: 1.6rem; }}
.hero {{
  background: linear-gradient(110deg, #0f2e22 0%, #1f7a4d 65%, #8ec641 100%);
  color: #ffffff; border-radius: 16px; padding: 1.2rem 1.5rem; margin-bottom: 1rem;
}}
.hero h1 {{ margin: 0 0 .2rem 0; font-size: 1.9rem; }}
.hero p {{ margin: 0; opacity: .92; }}
.badge {{
  display: inline-block; padding: .18rem .55rem; border-radius: 999px;
  font-size: .74rem; font-weight: 600; margin-right: .35rem; margin-top: .35rem;
  background: #e7f3ea; color: #1f5d3f; border: 1px solid #cfe6d7;
}}
.badge.warn {{ background: #fdf3dd; color: #8a5a00; border-color: #f1dfae; }}
.note {{ color: {PALETTE['muted']}; font-size: .85rem; }}
</style>
"""


def badge_class(badge: qg.CoverageBadge) -> str:
    return "" if badge.is_complete else " warn"


def render_badge(badge: qg.CoverageBadge) -> None:
    st.markdown(
        f"<span class='badge{badge_class(badge)}'>{badge.format_badge()}</span>",
        unsafe_allow_html=True,
    )


def fmt(value: Any, digits: int = 1, prefix: str = "", suffix: str = "") -> str:
    try:
        if value is None or pd.isna(value):
            return "n/a"
        return f"{prefix}{float(value):,.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return str(value)


def kpi_card(column: Any, label: str, value: str, help_text: str = "") -> None:
    column.metric(label, value, help=help_text or None)


# ---------------------------------------------------------------------------
# Data loading (bundled fixtures or a runtime folder with identical filenames)
# ---------------------------------------------------------------------------
FIXTURES = SUITE_DIR / "examples" / "fixtures"


def resolve_data_dir(source: str, runtime_dir: str) -> Path:
    if source == "Runtime folder" and runtime_dir.strip():
        return Path(runtime_dir).expanduser().resolve()
    return FIXTURES


@st.cache_data(show_spinner=False)
def load_trial(data_dir: str) -> tuple[Any, Any]:
    root = Path(data_dir)
    bundle = ye.load_yield_comparison(
        root / "yield_comparison_sample.json",
        root / "trial_zones_sample.geojson",
    )
    return bundle, rc.evaluate_trial_roi(bundle)


@st.cache_data(show_spinner=False)
def load_pasture(data_dir: str) -> Any:
    root = Path(data_dir)
    return pm.evaluate_pasture_paddocks(
        root / "pasture_paddocks_sample.geojson",
        root / "pasture_timeseries_sample.csv",
    )


@st.cache_data(show_spinner=False)
def load_orchard(data_dir: str) -> Any:
    root = Path(data_dir)
    return oa.evaluate_orchard_alerts(
        root / "orchard_blocks_sample.geojson",
        root / "orchard_timeseries_sample.csv",
    )


@st.cache_data(show_spinner=False)
def load_thermal(data_dir: str) -> Any | None:
    root = Path(data_dir)
    forecast_path = root / "pasture_heat_forecast_sample.csv"
    if not forecast_path.exists():
        return None
    pasture = pm.evaluate_pasture_paddocks(
        root / "pasture_paddocks_sample.geojson",
        root / "pasture_timeseries_sample.csv",
    )
    return thm.evaluate_thermal_comfort(pasture.paddocks_gdf, pd.read_csv(forecast_path))


@st.cache_resource(show_spinner=False)
def load_drone_demo() -> dict[str, Any]:
    workdir = Path(tempfile.mkdtemp(prefix="innovatech-bio-drone-"))
    paths = ff.create_synthetic_drone_rasters(workdir / "rasters", size=56)
    stack = di.load_drone_stack(paths)
    topo = mt.analyze_micro_topography(
        stack.arrays["dsm"],
        stack.arrays["dtm"],
        stack.arrays.get("ndvi"),
        stack.mask,
        stack.resolution_m,
    )
    return {"workdir": workdir, "stack": stack, "topo": topo}


# ---------------------------------------------------------------------------
# Shared map helpers
# ---------------------------------------------------------------------------
def centroids_4326(gdf: gpd.GeoDataFrame) -> gpd.GeoSeries:
    """Accurate EPSG:4326 centroids via a metric projection (avoids geographic-CRS warnings)."""
    if gdf.empty:
        return gpd.GeoSeries([], crs="EPSG:4326")
    utm = gdf.estimate_utm_crs()
    return gdf.to_crs(utm).centroid.to_crs("EPSG:4326")


def polygon_map(gdf: gpd.GeoDataFrame, value: str | None, label: str, colorscale: str = "YlGn") -> Any:
    if gdf.empty:
        return None
    data = gdf.copy()
    cents = centroids_4326(data)
    data["_center_lat"] = cents.y.to_numpy()
    data["_center_lon"] = cents.x.to_numpy()
    geojson = json.loads(data.to_json())
    location_key = "zone_id" if "zone_id" in data.columns else "paddock_id" if "paddock_id" in data.columns else "unit_id"
    center = {"lat": float(data["_center_lat"].mean()), "lon": float(data["_center_lon"].mean())}
    kwargs: dict[str, Any] = dict(
        data_frame=data,
        geojson=geojson,
        locations=location_key,
        featureidkey=f"properties.{location_key}",
        hover_name=location_key,
        map_style="open-street-map",
        center=center,
        zoom=14,
        opacity=0.75,
        height=430,
    )
    if value and value in data.columns:
        return px.choropleth_map(color=value, color_continuous_scale=colorscale, **kwargs)
    return px.choropleth_map(color_discrete_sequence=[PALETTE["green"]], **kwargs)


def point_map(gdf: gpd.GeoDataFrame, color: str, color_map: dict[str, str] | None, label: str) -> Any:
    data = gdf.copy()
    cents = centroids_4326(data)
    data["_lat"] = cents.y.to_numpy()
    data["_lon"] = cents.x.to_numpy()
    return px.scatter_map(
        data,
        lat="_lat",
        lon="_lon",
        color=color,
        color_discrete_map=color_map,
        hover_name=label,
        map_style="open-street-map",
        zoom=13,
        height=430,
        size_max=18,
    )


# ---------------------------------------------------------------------------
# Pillar views
# ---------------------------------------------------------------------------
def view_bioinput(data_dir: Path) -> None:
    st.subheader("Pillar 1 · Biofertilizer Trial & ROI Intelligence")
    st.caption(
        "Connects yield-eval `yield_comparison.json` to spatial boundaries, compares Treated vs. "
        "Control NDVI/NDRE/EVI AUC, and computes synthetic NPK offsets and net margin (USD/ha)."
    )
    try:
        bundle, roi = load_trial(str(data_dir))
    except FileNotFoundError as exc:
        st.error(f"Trial data not found: {exc}")
        return

    render_badge(bundle.coverage_badge)

    c1, c2 = st.columns([1, 2])
    bio_cost = c1.number_input(
        "Bio-input cost (USD/ha)", min_value=0.0, value=float(roi.bio_input_cost_usd_ha), step=1.0
    )
    crop_price = c2.number_input(
        "Crop price override (USD/ton)", min_value=0.0, value=0.0, step=5.0,
        help="Leave 0 to use the crop-specific price in the trial protocol.",
    )
    roi = rc.evaluate_trial_roi(
        bundle,
        override_bio_cost_usd_ha=bio_cost,
        override_crop_price_usd_ton=crop_price if crop_price > 0 else None,
    )

    cols = st.columns(5)
    kpi_card(cols[0], "Synthetic NPK offset", fmt(roi.synthetic_npk_offset_pct, 1, suffix="%"),
             "Percent reduction in synthetic N + P2O5 + K2O versus the baseline protocol.")
    kpi_card(cols[1], "Fertilizer savings", fmt(roi.fertilizer_cost_savings_usd_ha, 2, "$", " /ha"))
    kpi_card(cols[2], "Yield lift", fmt(roi.mean_yield_delta_pct, 1, suffix="%"))
    kpi_card(cols[3], "Net margin delta", fmt(roi.net_margin_delta_usd_ha, 2, "$", " /ha"))
    kpi_card(cols[4], "Bio-input ROI", fmt(roi.bio_input_roi_pct, 0, suffix="%"))

    st.markdown(
        f"**Stress resilience:** `{roi.stress_resilience_rating}` · "
        f"heat days ≥32 °C: **{bundle.stress_context.get('heat_stress_days_gte_32c', 'n/a')}** · "
        f"max dry spell: **{bundle.stress_context.get('max_dry_spell_days', 'n/a')} days** · "
        f"seasonal precipitation: **{bundle.stress_context.get('seasonal_precip_mm', 'n/a')} mm**."
    )

    left, right = st.columns([1.15, 1])
    with left:
        zones = bundle.zones_gdf if not bundle.zones_gdf.empty else None
        fig = polygon_map(bundle.zones_gdf, "yield_ton_ha", "zone_id", "YlOrRd") if zones is not None else None
        if fig is not None:
            fig.update_layout(title="Trial zones · yield (t/ha)")
            st.plotly_chart(fig, width="stretch")
        else:
            st.info("No spatial boundaries matched the trial zones.")
    with right:
        scenes = bundle.scenes_accepted
        if not scenes.empty:
            fig = px.line(
                scenes.sort_values("doy"),
                x="doy",
                y="ndvi",
                color="zone_id",
                markers=True,
                labels={"doy": "Day of year", "ndvi": "NDVI"},
                title="Cloud-screened NDVI storylines (≥95% cloud-free)",
            )
            fig.update_layout(height=330, legend_title_text="")
            st.plotly_chart(fig, width="stretch")
            fig2 = px.line(
                scenes.sort_values("doy"),
                x="doy",
                y="ndre",
                color="zone_id",
                markers=True,
                labels={"doy": "Day of year", "ndre": "NDRE"},
                title="NDRE chlorophyll / nitrogen proxy",
            )
            fig2.update_layout(height=330, legend_title_text="")
            st.plotly_chart(fig2, width="stretch")

    st.markdown("#### Replicate economics")
    st.dataframe(roi.replicate_economics, hide_index=True)

    with st.expander("All trial zones · AUC and yield"):
        st.dataframe(bundle.zones_df, hide_index=True)
    with st.expander("Rejected optical scenes (cloud gate)"):
        if bundle.scenes_rejected.empty:
            st.success("No scenes were rejected.")
        else:
            st.dataframe(bundle.scenes_rejected, hide_index=True)

    st.download_button(
        "Download trial metrics (CSV)",
        data=bundle.zones_df.to_csv(index=False).encode("utf-8"),
        file_name="innovatech_bio_trial_metrics.csv",
        mime="text/csv",
    )
    st.download_button(
        "Download ROI summary (JSON)",
        data=json.dumps(roi.to_dict(), indent=2).encode("utf-8"),
        file_name="innovatech_bio_roi_summary.json",
        mime="application/json",
    )


def view_pasture(data_dir: Path, thermal: Any | None = None) -> None:
    st.subheader("Pillar 2 · Livestock & Pasture Management (Potreros)")
    st.caption(
        "Rotational grazing paddocks across Brachiaria, Panicum, Cynodon, and Lolium. "
        "Estimates forage dry matter, post-grazing recovery, and UGG/ha stocking alerts."
    )
    try:
        bundle = load_pasture(str(data_dir))
    except FileNotFoundError as exc:
        st.error(f"Pasture data not found: {exc}")
        return

    render_badge(bundle.coverage_badge)
    summary = bundle.paddocks_summary
    if summary.empty:
        st.warning("No paddocks passed the scene gate.")
        return

    cols = st.columns(5)
    kpi_card(cols[0], "Paddocks monitored", f"{len(summary)}")
    kpi_card(cols[1], "Mean total DM", fmt(summary["total_dm_kg_ha"].mean(), 0, suffix=" kg/ha"))
    kpi_card(cols[2], "Mean carrying capacity", fmt(summary["carrying_capacity_ugg_ha"].mean(), 1, suffix=" UGG/ha"))
    kpi_card(cols[3], "Ready for rotation", f"{int((summary['rotation_status'] == 'READY_FOR_ROTATION').sum())}")
    kpi_card(cols[4], "Overgrazed", f"{int((summary['rotation_status'] == 'OVERGRAZED').sum())}")

    if thermal is not None:
        level_colors = {
            "COMFORT": PALETTE["green"],
            "MILD_STRESS": PALETTE["amber"],
            "MODERATE_STRESS": "#d97706",
            "SEVERE_STRESS": PALETTE["red"],
        }
        st.markdown(
            f"""
<div style="border-left:6px solid {level_colors[thermal.current_level]};
            background:#ffffff;border-radius:10px;padding:.85rem 1rem;margin:.4rem 0 .8rem 0;
            box-shadow:0 1px 3px rgba(16,36,28,.08)">
  <strong>Herd heat stress now: {thermal.current_level.replace('_', ' ').title()}</strong><br/>
  <span class="note">Current THI <strong>{thermal.current_thi:.1f}</strong> ·
  peak <strong>{thermal.peak_thi:.1f} ({thermal.peak_level.replace('_', ' ').title()})</strong> ·
  <strong>{thermal.heat_stress_days}</strong> of {len(thermal.forecast)} forecast days at THI ≥ 72.</span>
</div>
""",
            unsafe_allow_html=True,
        )

        badge_cols = st.columns(3)
        for column, key in zip(badge_cols, ("shade_chm", "lst", "score")):
            with column:
                render_badge(thermal.badges[key])

        st.markdown("#### 7-day THI forecast")
        forecast = thermal.forecast.copy()
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=forecast["date"],
                y=forecast["thi"],
                mode="lines+markers",
                line=dict(color=PALETTE["green"], width=3),
                marker=dict(
                    size=10,
                    color=[level_colors[level] for level in forecast["thi_level"]],
                    line=dict(color="#ffffff", width=1),
                ),
                hovertemplate="%{x}<br>THI %{y:.1f}<extra></extra>",
            )
        )
        for threshold, label, color in (
            (thm.THI_COMFORT, "THI 72 · mild", PALETTE["amber"]),
            (thm.THI_MODERATE, "THI 79 · moderate", "#d97706"),
            (thm.THI_SEVERE, "THI 89 · severe", PALETTE["red"]),
        ):
            fig.add_hline(y=threshold, line_dash="dash", line_color=color, annotation_text=label)
        fig.update_layout(
            height=320,
            yaxis_title="THI",
            xaxis_title="",
            margin=dict(l=10, r=10, t=10, b=10),
        )
        st.plotly_chart(fig, width="stretch")

        st.markdown("#### Paddock cooling map & ranking")
        cooling = thermal.paddocks.copy()
        cents = centroids_4326(cooling)
        cooling["_lat"] = cents.y.to_numpy()
        cooling["_lon"] = cents.x.to_numpy()
        cooling["_size"] = pd.to_numeric(cooling["shade_pct"], errors="coerce").fillna(0.0) + 6.0

        map_col, table_col = st.columns([1.05, 1])
        with map_col:
            hover_cols = {
                "thermal_comfort_score": ":.1f",
                "shade_pct": ":.0f",
                "latest_ndmi": ":.2f",
                "twi_p95": ":.1f",
                "lst_delta_c": ":.2f",
                "cooling_advantage_c": ":.2f",
                "rotation_status": True,
            }
            fig = px.scatter_map(
                cooling,
                lat="_lat",
                lon="_lon",
                color="thermal_comfort_score",
                color_continuous_scale="RdYlGn",
                range_color=(0, 100),
                size="_size",
                size_max=26,
                hover_name="paddock_id",
                hover_data=hover_cols,
                map_style="open-street-map",
                zoom=13,
                height=430,
                labels={"thermal_comfort_score": "Comfort score"},
            )
            fig.update_layout(title="Thermal Comfort Score (0–100)")
            st.plotly_chart(fig, width="stretch")
        with table_col:
            ranking = thermal.paddocks.copy()
            ranking = ranking.sort_values("thermal_comfort_score", ascending=False)
            ranking_view = pd.DataFrame(
                {
                    "Paddock": ranking["paddock_id"],
                    "Score": ranking["thermal_comfort_score"],
                    "Shade %": pd.to_numeric(ranking["shade_pct"], errors="coerce").round(0),
                    "NDMI": pd.to_numeric(ranking["latest_ndmi"], errors="coerce").round(2),
                    "TWI P95": pd.to_numeric(ranking["twi_p95"], errors="coerce").round(1),
                    "ΔLST °C": ranking["lst_delta_c"],
                    "Cooling °C": ranking["cooling_advantage_c"],
                    "Status": ranking["rotation_status"],
                }
            )
            st.dataframe(ranking_view, hide_index=True)
            st.caption("Cooling advantage is a screening estimate vs. ranch-mean comfort (4 °C span).")

        st.markdown("#### Heat-refuge rotation callout")
        if thermal.heat_wave and not thermal.refuges.empty:
            refuge_lines = " · ".join(
                f"**{row['paddock_id']}** ({row['thermal_comfort_score']:.1f}, "
                f"{row['cooling_advantage_c']:+.2f} °C, {row['rotation_priority'].lower()})"
                for _, row in thermal.refuges.iterrows()
            )
            st.warning(
                f"Heat wave forecast (peak THI {thermal.peak_thi:.1f}). "
                f"Move the herd toward the coolest eligible paddocks: {refuge_lines}.",
                icon="🌡️",
            )
        elif thermal.heat_wave:
            st.warning("Heat wave forecast, but no paddock has grazeable forage. Open a rested paddock.")
        else:
            st.success("No heat wave (THI ≥ 72) in the 7-day forecast. Standard rotation applies.")

        if not thermal.treatment_comparison.empty:
            st.markdown("##### Microclimate: InnovaTech Bio inoculated vs. untreated")
            st.dataframe(thermal.treatment_comparison, hide_index=True)
            st.caption(
                "Inoculated paddocks typically retain higher NDMI/vigor and score cooler; "
                "shade and TWI are site properties, not product effects."
            )
    else:
        st.info("No pasture_heat_forecast_sample.csv found for this data source; thermal view skipped.")

    status_colors = {"READY_FOR_ROTATION": PALETTE["green"], "RECOVERING": PALETTE["amber"], "OVERGRAZED": PALETTE["red"]}
    left, right = st.columns([1, 1])
    with left:
        gdf = bundle.paddocks_gdf.dropna(subset=["rotation_status"])
        if not gdf.empty:
            fig = point_map(gdf, "rotation_status", status_colors, "paddock_id")
            fig.update_traces(marker=dict(size=16))
            fig.update_layout(title="Paddock rotation status")
            st.plotly_chart(fig, width="stretch")
    with right:
        fig = px.bar(
            summary.sort_values("total_dm_kg_ha"),
            x="total_dm_kg_ha",
            y="paddock_id",
            color="rotation_status",
            color_discrete_map=status_colors,
            orientation="h",
            labels={"total_dm_kg_ha": "Total dry matter (kg DM/ha)", "paddock_id": ""},
            title="Forage availability vs. entry threshold",
        )
        fig.add_vline(x=float(summary["entry_threshold_dm_kg_ha"].mean()), line_dash="dash", line_color=PALETTE["muted"])
        fig.update_layout(height=380)
        st.plotly_chart(fig, width="stretch")

    ts = bundle.timeseries_accepted.copy()
    if not ts.empty:
        ts["date_dt"] = pd.to_datetime(ts["date"])
        metric = st.radio("Time-series index", ["ndvi", "evi", "ndmi"], horizontal=True)
        fig = px.line(
            ts.sort_values("date_dt"),
            x="date_dt",
            y=metric,
            color="paddock_id",
            markers=True,
            labels={"date_dt": "Date", metric: metric.upper()},
            title=f"Cloud-screened {metric.upper()} by paddock",
        )
        fig.update_layout(height=380)
        st.plotly_chart(fig, width="stretch")

    st.markdown("#### Paddock summary")
    st.dataframe(summary, hide_index=True)

    st.markdown("#### InnovaTech Bio inoculated vs. untreated")
    st.dataframe(bundle.treatment_comparison, hide_index=True)

    st.download_button(
        "Download paddock summary (CSV)",
        data=summary.to_csv(index=False).encode("utf-8"),
        file_name="innovatech_bio_pasture_summary.csv",
        mime="text/csv",
    )


def view_orchard(data_dir: Path) -> None:
    st.subheader("Pillar 3 · Tree & Orchard Early-Warning Alerts")
    st.caption(
        "Sub-parcel and individual tree-crown anomaly detection using NDVI, NDRE, NDWI, and NDMI "
        "Z-scores and sudden dips, with georeferenced LOW / WATCH / CRITICAL pins."
    )
    try:
        bundle = load_orchard(str(data_dir))
    except FileNotFoundError as exc:
        st.error(f"Orchard data not found: {exc}")
        return

    render_badge(bundle.coverage_badge)
    alerts = bundle.alerts_df

    cols = st.columns(4)
    kpi_card(cols[0], "Monitored units", f"{len(bundle.unit_diagnostics)}")
    kpi_card(cols[1], "Critical alerts", f"{int((alerts['severity'] == 'CRITICAL').sum()) if not alerts.empty else 0}")
    kpi_card(cols[2], "Watch alerts", f"{int((alerts['severity'] == 'WATCH').sum()) if not alerts.empty else 0}")
    kpi_card(cols[3], "Low alerts", f"{int((alerts['severity'] == 'LOW').sum()) if not alerts.empty else 0}")

    if not alerts.empty:
        severity_colors = {"CRITICAL": PALETTE["red"], "WATCH": PALETTE["amber"], "LOW": PALETTE["blue"]}
        pins = gpd.GeoDataFrame(
            alerts,
            geometry=gpd.points_from_xy(alerts["lon"], alerts["lat"]),
            crs="EPSG:4326",
        )
        fig = point_map(pins, "severity", severity_colors, "unit_id")
        fig.update_traces(marker=dict(size=18, symbol="diamond"))
        fig.update_layout(title="Georeferenced early-warning pins")
        st.plotly_chart(fig, width="stretch")

        st.markdown("#### Active alerts")
        st.dataframe(
            alerts[["unit_id", "unit_type", "crop_variety", "severity", "primary_trigger", "z_ndre", "delta_ndre", "ndwi", "canopy_thinning_pct", "recommended_intervention"]],
            hide_index=True,
        )

        cs1, cs2 = st.columns(2)
        cs1.download_button(
            "Download alerts (GeoJSON)",
            data=json.dumps(bundle.alerts_geojson(), indent=2).encode("utf-8"),
            file_name="innovatech_bio_orchard_alerts.geojson",
            mime="application/geo+json",
        )
        cs2.download_button(
            "Download alerts (CSV)",
            data=alerts.to_csv(index=False).encode("utf-8"),
            file_name="innovatech_bio_orchard_alerts.csv",
            mime="text/csv",
        )
    else:
        st.success("No early-warning alerts in the current acquisition window.")

    ts = bundle.accepted_timeseries.copy()
    if not ts.empty:
        units = sorted(ts["unit_id"].unique())
        selected = st.multiselect("Units to plot", units, default=units[:4])
        subset = ts[ts["unit_id"].isin(selected)].copy()
        subset["date_dt"] = pd.to_datetime(subset["date"])
        fig = px.line(
            subset.sort_values("date_dt"),
            x="date_dt",
            y="ndre",
            color="unit_id",
            markers=True,
            labels={"date_dt": "Date", "ndre": "NDRE"},
            title="NDRE trajectories (selected units)",
        )
        fig.update_layout(height=360)
        st.plotly_chart(fig, width="stretch")

    with st.expander("Unit diagnostics"):
        st.dataframe(bundle.unit_diagnostics, hide_index=True)
    with st.expander("Rejected optical scenes (cloud gate)"):
        st.dataframe(bundle.rejected_timeseries, hide_index=True)


def view_drone() -> None:
    st.subheader("Pillar 4 · Drone Imagery & VRT Prescription Pipeline")
    st.caption(
        "CHM = DSM − DTM, stand/gap detection, Topographic Wetness Index (TWI), K-means management "
        "zones (k = 3–5), and GeoPackage / Shapefile / ISO-XML prescriptions."
    )
    demo = load_drone_demo()
    stack = demo["stack"]
    topo = demo["topo"]
    st.markdown(
        f"<span class='badge'>Demo raster · {stack.crs} · {stack.resolution_m[0]:.2f} m pixels</span>"
        "<span class='badge warn'>Synthetic demo rasters — replace with real flight data via the runtime contract</span>",
        unsafe_allow_html=True,
    )

    metrics = topo.metrics
    cols = st.columns(5)
    kpi_card(cols[0], "Stands detected", f"{metrics['stand_count']}")
    kpi_card(cols[1], "Gap fraction", fmt(metrics["gap_fraction_pct"], 1, suffix="%"))
    kpi_card(cols[2], "Mean canopy height", fmt(metrics["mean_canopy_height_m"], 2, suffix=" m"))
    kpi_card(cols[3], "Mean slope", fmt(metrics["mean_slope_deg"], 2, suffix="°"))
    kpi_card(cols[4], "Mean TWI", fmt(metrics["mean_twi"], 2))

    left, mid, right = st.columns(3)
    for column, (name, array, colorscale, title) in zip(
        (left, mid, right),
        (
            ("chm", topo.chm, "Greens", "Canopy Height Model (m)"),
            ("ndvi", stack.arrays["ndvi"], "RdYlGn", "NDVI"),
            ("twi", topo.twi, "Blues", "Topographic Wetness Index"),
        ),
    ):
        fig = px.imshow(np.asarray(array), color_continuous_scale=colorscale, origin="upper", title=title)
        fig.update_layout(height=320, coloraxis_showscale=True, margin=dict(l=10, r=10, t=40, b=10))
        column.plotly_chart(fig, width="stretch")

    st.markdown("#### Management zones & prescription")
    k = st.radio("Number of zones (k)", [3, 4, 5], horizontal=True, index=0)
    prescription = vp.build_vrt_prescription(stack, topo, k=int(k), export_formats=("csv",))
    st.dataframe(prescription.zones_gdf.drop(columns=["geometry"], errors="ignore"), hide_index=True)

    zone_fig = polygon_map(prescription.zones_gdf, "rate_l_ha", "zone_id", "YlOrBr")
    if zone_fig is not None:
        zone_fig.update_layout(title="VRT prescription · application rate (L/ha)")
        st.plotly_chart(zone_fig, width="stretch")

    out_dir = Path(demo["workdir"]) / "exports"
    exported = vp.build_vrt_prescription(
        stack, topo, k=int(k), output_dir=out_dir, export_formats=("gpkg", "shp", "isoxml", "csv")
    ).export_paths

    dl1, dl2, dl3, dl4 = st.columns(4)
    dl1.download_button(
        "Download GeoPackage",
        data=exported["gpkg"].read_bytes(),
        file_name="innovatech_bio_vrt.gpkg",
        mime="application/geopackage+sqlite3",
    )
    shp_buffer = io.BytesIO()
    with zipfile.ZipFile(shp_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for suffix in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
            part = exported["shp"].with_suffix(suffix)
            if part.exists():
                zf.write(part, arcname=part.name)
    dl2.download_button(
        "Download Shapefile (zip)",
        data=shp_buffer.getvalue(),
        file_name="innovatech_bio_vrt_shp.zip",
        mime="application/zip",
    )
    dl3.download_button(
        "Download ISO-XML",
        data=exported["isoxml"].read_bytes(),
        file_name="TASKDATA.XML",
        mime="application/xml",
    )
    dl4.download_button(
        "Download zone summary (CSV)",
        data=exported["csv"].read_bytes(),
        file_name="innovatech_bio_vrt_zones.csv",
        mime="text/csv",
    )

    st.info(
        "ISO-XML carries the task, product, and per-zone rate payload. Full ISO 11783-10 geometry "
        "uses a separate binary polygon format, so the companion GeoPackage/Shapefile is the "
        "geometry exchange layer."
    )


# ---------------------------------------------------------------------------
# Suite report
# ---------------------------------------------------------------------------
def build_suite_report(
    trial_bundle: Any,
    roi: Any,
    pasture: Any,
    orchard: Any,
    thermal: Any | None = None,
) -> str:
    lines = [
        "# InnovaTech Bio · Digital Intelligence Suite Report",
        "",
        "## Coverage",
        f"- {trial_bundle.coverage_badge.format_badge()}",
        f"- {pasture.coverage_badge.format_badge()}",
        f"- {orchard.coverage_badge.format_badge()}",
        "",
        "## Pillar 1 · Biofertilizer Trial & ROI",
        f"- Product: {roi.product_name}",
        f"- Matched replicates: {roi.matched_replicates} of {roi.total_zones} zones",
        f"- Synthetic NPK offset: {roi.synthetic_npk_offset_pct:.2f}% ({roi.synthetic_npk_offset_kg_ha:.1f} kg/ha)",
        f"- Fertilizer savings: ${roi.fertilizer_cost_savings_usd_ha:.2f}/ha",
        f"- Yield lift: {roi.mean_yield_delta_pct:.2f}%",
        f"- Net margin delta: ${roi.net_margin_delta_usd_ha:.2f}/ha",
        f"- Bio-input ROI: {roi.bio_input_roi_pct:.1f}%",
        f"- Stress resilience: {roi.stress_resilience_rating}",
        "",
        "## Pillar 2 · Pasture & Livestock",
    ]
    summary = pasture.paddocks_summary
    if not summary.empty:
        for _, row in summary.iterrows():
            lines.append(
                f"- {row['paddock_id']} ({row['treatment']}, {row['forage_species']}): "
                f"{row['total_dm_kg_ha']:.0f} kg DM/ha, {row['carrying_capacity_ugg_ha']:.1f} UGG/ha, "
                f"status {row['rotation_status']}."
            )
    if thermal is not None:
        lines.extend(
            [
                "",
                "### Herd thermal comfort",
                f"- {thermal.banner_text}",
                f"- Shade/CHM: {thermal.badges['shade_chm'].format_badge()}",
                f"- LST: {thermal.badges['lst'].format_badge()}",
            ]
        )
        if thermal.heat_wave and not thermal.refuges.empty:
            refuges = ", ".join(
                f"{row['paddock_id']} ({row['thermal_comfort_score']:.1f}, {row['cooling_advantage_c']:+.2f} °C)"
                for _, row in thermal.refuges.iterrows()
            )
            lines.append(f"- Heat-refuge rotation: {refuges}.")
        else:
            lines.append("- No heat wave (THI ≥ 72) in the 7-day forecast.")
    lines.extend(["", "## Pillar 3 · Orchard & Tree Alerts"])
    alerts = orchard.alerts_df
    if alerts.empty:
        lines.append("- No alerts in the current window.")
    else:
        for _, row in alerts.iterrows():
            lines.append(
                f"- {row['severity']} · {row['unit_id']} ({row['primary_trigger']}): "
                f"{row['recommended_intervention']}"
            )
    lines.extend(
        [
            "",
            "## Caveats",
            "- Optical metrics only use scenes with ≥95% cloud-free pixels.",
            "- Partial coverage is never extrapolated as a farm-wide average.",
            "- CSSI/ROI/pasture models are screening diagnostics, not certifications.",
            "- Replace synthetic demo drone rasters with real flight data before operational use.",
            "",
        ]
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# App shell
# ---------------------------------------------------------------------------
st.markdown(CSS, unsafe_allow_html=True)

with st.sidebar:
    st.markdown("### 🌱 InnovaTech Bio")
    st.caption("Microbial biofertilizers & biological inoculants · digital intelligence suite")
    source = st.radio("Data source", ["Bundled fixtures", "Runtime folder"], index=0)
    runtime_dir = ""
    if source == "Runtime folder":
        runtime_dir = st.text_input(
            "Runtime folder",
            value=str(FIXTURES),
            help="Folder containing the same filenames as examples/fixtures/.",
        )
    data_dir = resolve_data_dir(source, runtime_dir)
    st.caption(f"Reading: `{data_dir}`")
    st.divider()
    st.caption(
        "Guardrails: EPSG:4326 storage · local UTM metrics · ≥95% cloud-free scenes · explicit coverage badges."
    )

st.markdown(
    """
<div class="hero">
  <h1>InnovaTech Bio · Digital Intelligence Suite</h1>
  <p>Biofertilizer trials, rotational pastures, orchard early warning, and drone VRT prescriptions
  in one coverage-aware workspace.</p>
</div>
""",
    unsafe_allow_html=True,
)

try:
    trial_bundle, roi = load_trial(str(data_dir))
    pasture = load_pasture(str(data_dir))
    orchard = load_orchard(str(data_dir))
    thermal = load_thermal(str(data_dir))
except FileNotFoundError as exc:
    st.error(f"Could not load fixture data from {data_dir}: {exc}")
    st.stop()

tab_overview, tab_trial, tab_pasture, tab_orchard, tab_drone, tab_report = st.tabs(
    ["Overview", "Bio-Input ROI", "Pasture & Livestock", "Orchard Alerts", "Drone & VRT", "Suite Report"]
)

with tab_overview:
    st.subheader("Portfolio overview")
    st.markdown(
        "Four operational pillars share strict CRS governance, a ≥95% cloud-free optical gate, "
        "and coverage badges that never extrapolate partial data."
    )
    coverage_rows = pd.DataFrame(
        [
            {
                "Pillar": "Biofertilizer Trial & ROI",
                "Coverage": trial_bundle.coverage_badge.format_badge(),
                "Status": trial_bundle.coverage_badge.status_level,
            },
            {
                "Pillar": "Pasture & Livestock (Potreros)",
                "Coverage": pasture.coverage_badge.format_badge(),
                "Status": pasture.coverage_badge.status_level,
            },
            {
                "Pillar": "Orchard Early Warning",
                "Coverage": orchard.coverage_badge.format_badge(),
                "Status": orchard.coverage_badge.status_level,
            },
            {
                "Pillar": "Drone & VRT",
                "Coverage": "[DEMO] Synthetic rasters · real flight data required for operations",
                "Status": "DEMO",
            },
        ]
    )
    st.dataframe(coverage_rows, hide_index=True)

    cols = st.columns(5)
    kpi_card(cols[0], "Trial NPK offset", fmt(roi.synthetic_npk_offset_pct, 1, suffix="%"))
    kpi_card(cols[1], "Bio-input ROI", fmt(roi.bio_input_roi_pct, 0, suffix="%"))
    kpi_card(cols[2], "Pasture alerts", f"{int((pasture.paddocks_summary['rotation_status'] == 'OVERGRAZED').sum())}")
    kpi_card(cols[3], "Orchard alerts", f"{len(orchard.alerts_df)}")
    kpi_card(
        cols[4],
        "Herd heat stress",
        thermal.current_level.replace("_", " ").title() if thermal is not None else "n/a",
        help_text=f"Current THI {thermal.current_thi:.1f}; peak {thermal.peak_thi:.1f}" if thermal is not None else None,
    )

    st.markdown("#### What each pillar answers")
    st.markdown(
        "- **Bio-Input ROI:** Does the microbial protocol offset synthetic NPK and still improve net margin?\n"
        "- **Pasture & Livestock:** Which paddocks can carry the herd, and which need rest or intervention?\n"
        "- **Orchard Alerts:** Which blocks or crowns are diverging before symptoms are visible?\n"
        "- **Drone & VRT:** Where should variable-rate biological inputs go within each field?"
    )
    st.download_button(
        "Download suite report (Markdown)",
        data=build_suite_report(trial_bundle, roi, pasture, orchard, thermal).encode("utf-8"),
        file_name="innovatech_bio_suite_report.md",
        mime="text/markdown",
    )

with tab_trial:
    view_bioinput(data_dir)

with tab_pasture:
    view_pasture(data_dir, thermal)

with tab_orchard:
    view_orchard(data_dir)

with tab_drone:
    view_drone()

with tab_report:
    st.subheader("Grower-ready report")
    report = build_suite_report(trial_bundle, roi, pasture, orchard, thermal)
    st.markdown(report)
    st.download_button(
        "Download report (Markdown)",
        data=report.encode("utf-8"),
        file_name="innovatech_bio_suite_report.md",
        mime="text/markdown",
    )
