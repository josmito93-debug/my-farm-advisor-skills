#!/usr/bin/env python3
"""InnovaTech Bio unified digital intelligence dashboard.

Native Streamlit layout (no custom CSS or HTML cards) with four operational
pillars: biofertilizer trial ROI, pasture/livestock (including herd thermal
comfort), orchard early warning, and drone VRT prescriptions.

Run from the repository root:

    export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime
    PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
    "${PY}" -m streamlit run \
        my-farm-advisor/innovatech-bio/app/innovatech_app.py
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
from shapely.geometry import box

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
import bio_spray_window as bsw  # noqa: E402
from core import runtime_adapter as ra  # noqa: E402
from core import data_inspector as di_table  # noqa: E402
from core import final_project_adapter as fp_ad  # noqa: E402
from core import final_project_charts as fp_charts  # noqa: E402
from core import geometry_composer as gc  # noqa: E402
from core import map_helpers as mh  # noqa: E402
from core import i18n as tr  # noqa: E402
import thermal_comfort as thm  # noqa: E402
import vrt_prescription as vp  # noqa: E402
import bio_consortium_recommender as bcr  # noqa: E402
import yield_eval as ye  # noqa: E402
from core import fixture_factory as ff  # noqa: E402
from core import quality_gates as qg  # noqa: E402


st.set_page_config(
    page_title="InnovaTech Bio · Precision Intelligence Suite",
    page_icon="🌱",
    layout="wide",
)

FIXTURES = SUITE_DIR / "examples" / "fixtures"


# ---------------------------------------------------------------------------
# Formatting and data loading
# ---------------------------------------------------------------------------
def fmt(value: Any, digits: int = 1, prefix: str = "", suffix: str = "") -> str:
    try:
        if value is None or pd.isna(value):
            return "n/a"
        return f"{prefix}{float(value):,.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return str(value)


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


@st.cache_data(show_spinner=False)
def load_orchard(data_dir: str) -> Any:
    root = Path(data_dir)
    return oa.evaluate_orchard_alerts(
        root / "orchard_blocks_sample.geojson",
        root / "orchard_timeseries_sample.csv",
    )


@st.cache_resource(show_spinner="Loading runtime grower data…")
def load_runtime_suite(root_str: str, grower_slugs: tuple[str, ...]) -> Any:
    root = Path(root_str)
    bundles = [ra.load_grower(slug, root) for slug in grower_slugs]
    bundle = ra.combine_bundles(bundles)
    return ra.build_suite(bundle)


@st.cache_resource(show_spinner=False)
def load_final_project_bundle(grower_slugs: tuple[str, ...]) -> Any | None:
    try:
        return fp_ad.load_final_project(grower_slugs)
    except Exception:
        return None


@st.cache_resource(show_spinner="Preparing field rasters…")
def load_runtime_drone(_bundle: Any, field_id: str, workdir: str) -> dict[str, Any]:
    return ra.build_drone_stack(_bundle, field_id, workdir)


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
# Native Streamlit building blocks
# ---------------------------------------------------------------------------
def metric_row(cards: list[dict[str, Any]]) -> None:
    columns = st.columns(len(cards))
    for column, card in zip(columns, cards):
        column.metric(
            label=card["label"],
            value=card["value"],
            delta=card.get("delta"),
            help=card.get("help") or card.get("spanish"),
        )


def callout(tone: str, text: str, lang: str = "en") -> None:
    """Native Streamlit callout. tone: success | info | warning | error."""
    renderer = {
        "success": st.success,
        "info": st.info,
        "warning": st.warning,
        "error": st.error,
    }.get(tone, st.info)
    renderer(tr.t(lang, "callout_prefix") + text)


def section(title: str, caption: str = "") -> None:
    st.subheader(title)
    if caption:
        st.caption(caption)


def hover_spec(df: pd.DataFrame, spec: dict[str, Any]) -> dict[str, Any]:
    """Keep only hover columns present in the current dataframe."""
    return {key: value for key, value in spec.items() if key in df.columns}


def chart(fig: Any, height: int = 420) -> None:
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=50, b=10))
    st.plotly_chart(fig, use_container_width=True)


def show_table(df: pd.DataFrame, height: int | None = None) -> None:
    clean = df.copy()
    for col in clean.columns:
        if clean[col].dtype == object and clean[col].map(lambda v: isinstance(v, Path)).any():
            clean[col] = clean[col].map(lambda v: str(v) if v is not None else None)
    kwargs: dict[str, Any] = {"use_container_width": True, "hide_index": True}
    if height is not None:
        kwargs["height"] = height
    st.dataframe(clean, **kwargs)


def centroids_4326(gdf: gpd.GeoDataFrame) -> gpd.GeoSeries:
    if gdf.empty:
        return gpd.GeoSeries([], crs="EPSG:4326")
    utm = gdf.estimate_utm_crs()
    return gdf.to_crs(utm).centroid.to_crs("EPSG:4326")


def _location_key(gdf: gpd.GeoDataFrame) -> str:
    for key in ("zone_id", "paddock_id", "unit_id"):
        if key in gdf.columns:
            return key
    raise KeyError("GeoDataFrame needs zone_id, paddock_id, or unit_id for mapping.")


def polygon_map(
    gdf: gpd.GeoDataFrame,
    value: str | None,
    title: str,
    colorscale: str = "YlGn",
    color_column: str | None = None,
    color_map: dict[str, str] | None = None,
    hover_data: dict[str, Any] | None = None,
    height: int = 430,
) -> Any:
    if gdf.empty:
        return None
    data = gdf.copy()
    cents = centroids_4326(data)
    data["_lat"] = cents.y.to_numpy()
    data["_lon"] = cents.x.to_numpy()
    key = _location_key(data)
    geojson = json.loads(data.to_json(default=str))
    view = mh.fit_map_view(data)
    kwargs: dict[str, Any] = dict(
        data_frame=data,
        geojson=geojson,
        locations=key,
        featureidkey=f"properties.{key}",
        hover_name=key,
        hover_data=hover_data,
        map_style="white-bg",
        center=view["center"],
        zoom=view["zoom"],
        opacity=0.75,
        height=height,
        title=title,
    )
    if color_column and color_map:
        fig = px.choropleth_map(color=color_column, color_discrete_map=color_map, **kwargs)
    elif value:
        fig = px.choropleth_map(color=value, color_continuous_scale=colorscale, **kwargs)
    else:
        fig = px.choropleth_map(color_discrete_sequence=["#2E7D32"], **kwargs)

    # Render missing-coverage polygons in light gray so NaN fields remain distinct.
    if value and value in data.columns and data[value].isna().any():
        missing = data[data[value].isna()].copy()
        m_geo = json.loads(missing.to_json(default=str))
        fig.add_trace(
            go.Choroplethmap(
                geojson=m_geo,
                locations=missing[key],
                featureidkey=f"properties.{key}",
                z=[0] * len(missing),
                colorscale=[[0, "#9aa59c"], [1, "#9aa59c"]],
                showscale=False,
                marker_opacity=0.35,
                marker_line_width=0,
                name="No coverage",
                hovertemplate="%{location}<br>No coverage<extra></extra>",
            )
        )

    # Outline every polygon so fields with NaN metrics still appear on the map.
    lons, lats = mh.boundary_lines(data)
    if lons:
        fig.add_trace(
            go.Scattermap(
                lon=lons,
                lat=lats,
                mode="lines",
                line=dict(color="#FFFFFF", width=1.5),
                name="Field boundary",
                hoverinfo="skip",
                showlegend=False,
            )
        )
    fig.update_layout(map_layers=mh.satellite_layers())
    return fig


def point_map(
    gdf: gpd.GeoDataFrame,
    color: str,
    title: str,
    color_map: dict[str, str] | None = None,
    color_scale: str | None = None,
    hover_data: dict[str, Any] | None = None,
    size_col: str | None = None,
    height: int = 430,
    boundary_gdf: gpd.GeoDataFrame | None = None,
) -> Any:
    data = gdf.copy()
    cents = centroids_4326(data)
    data["_lat"] = cents.y.to_numpy()
    data["_lon"] = cents.x.to_numpy()
    key = _location_key(data)
    fit_gdf = boundary_gdf if boundary_gdf is not None and not boundary_gdf.empty else data
    view = mh.fit_map_view(fit_gdf)
    kwargs: dict[str, Any] = dict(
        data_frame=data,
        lat="_lat",
        lon="_lon",
        color=color,
        hover_name=key,
        hover_data=hover_data,
        map_style="white-bg",
        center=view["center"],
        zoom=min(view["zoom"], 15),
        height=height,
        size_max=26,
        title=title,
    )
    if size_col:
        kwargs["size"] = size_col
    if color_map:
        fig = px.scatter_map(color_discrete_map=color_map, **kwargs)
    else:
        fig = px.scatter_map(color_continuous_scale=color_scale or "YlGn", **kwargs)
    if boundary_gdf is not None and not boundary_gdf.empty:
        lons, lats = mh.boundary_lines(boundary_gdf)
        if lons:
            fig.add_trace(
                go.Scattermap(
                    lon=lons,
                    lat=lats,
                    mode="lines",
                    line=dict(color="#FFFFFF", width=1.5),
                    name="Field boundary",
                    hoverinfo="skip",
                    showlegend=False,
                )
            )
    fig.update_layout(map_layers=mh.satellite_layers())
    return fig


def ranked_bar(
    df: pd.DataFrame,
    label_col: str,
    value_col: str,
    title: str,
    suffix: str = "",
    color_col: str | None = None,
    color_map: dict[str, str] | None = None,
    colorscale: str = "YlGn",
    decimals: int = 1,
    height: int = 430,
) -> Any:
    data = df.dropna(subset=[value_col]).copy()
    data["_text"] = data[value_col].map(lambda v: f"{float(v):,.{decimals}f}{suffix}")
    kwargs: dict[str, Any] = dict(
        data_frame=data.sort_values(value_col),
        x=value_col,
        y=label_col,
        orientation="h",
        text="_text",
        title=title,
    )
    if color_col and color_map:
        kwargs.update(color=color_col, color_discrete_map=color_map)
    else:
        kwargs.update(color=value_col, color_continuous_scale=colorscale)
    fig = px.bar(**kwargs)
    fig.update_traces(textposition="outside", cliponaxis=False, marker_line_width=0)
    fig.update_layout(
        xaxis_title="",
        yaxis_title="",
        bargap=0.38,
        xaxis=dict(showticklabels=False),
        coloraxis_showscale=False,
        height=height,
    )
    return fig


# ---------------------------------------------------------------------------
# Pillar views
# ---------------------------------------------------------------------------
def view_overview(
    trial: Any,
    roi: Any,
    pasture: Any,
    thermal: Any,
    orchard: Any,
    lang: str = "en",
    runtime_bundle: Any | None = None,
    final_project: Any | None = None,
) -> None:
    coolest = thermal.paddocks.sort_values("thermal_comfort_score", ascending=False).iloc[0] if thermal is not None else None
    alerts = orchard.alerts_df
    critical = int((alerts["severity"] == "CRITICAL").sum()) if not alerts.empty else 0

    metric_row(
        [
            {
                "label": tr.t(lang, "metric_npk_saved"),
                "value": f"{roi.synthetic_npk_offset_pct:.1f}%",
                "delta": tr.t(lang, "kg_ha_less", n=f"{roi.synthetic_npk_offset_kg_ha:.0f}"),
                "help": tr.t(lang, "help_npk_saved"),
            },
            {
                "label": tr.t(lang, "metric_bio_net_margin"),
                "value": f"${roi.net_margin_delta_usd_ha:,.0f}/ha",
                "delta": f"ROI {roi.bio_input_roi_pct:.0f}%",
                "help": tr.t(lang, "help_bio_net_margin"),
            },
            {
                "label": tr.t(lang, "metric_coolest_paddock"),
                "value": str(coolest["paddock_id"]) if coolest is not None else tr.t(lang, "n_a"),
                "delta": f"{coolest['cooling_advantage_c']:+.1f} °C {tr.t(lang, 'vs_ranch')}" if coolest is not None else None,
                "help": tr.t(lang, "help_coolest_paddock"),
            },
            {
                "label": tr.t(lang, "metric_orchard_alerts"),
                "value": str(len(alerts)),
                "delta": tr.t(lang, "critical_delta", n=critical) if critical else tr.t(lang, "no_critical"),
                "help": tr.t(lang, "help_orchard_alerts"),
            },
        ]
    )

    if thermal is not None and thermal.heat_wave and not thermal.refuges.empty:
        top = thermal.refuges.iloc[0]
        tone = "error" if thermal.peak_level == "SEVERE_STRESS" else "warning"
        callout(
            tone,
            tr.t(
                lang,
                "callout_heatwave",
                thi=thermal.peak_thi,
                paddock=top["paddock_id"],
                score=top["thermal_comfort_score"],
                cool=top["cooling_advantage_c"],
            ),
            lang,
        )
    elif thermal is not None:
        callout("info", tr.t(lang, "callout_no_heatwave"), lang)
    else:
        callout("warning", tr.t(lang, "callout_thermal_missing"), lang)

    master = di_table.build_master_table(
        trial, roi, pasture, thermal, orchard, runtime_bundle=runtime_bundle, final_project=final_project
    )

    section(tr.t(lang, "section_coolest"), tr.t(lang, "map_rank_caption"))
    metric_options = {
        "thermal_comfort_score": ("Thermal Comfort (0–100)", "RdYlGn"),
        "cssi": ("CSSI (0–100)", "RdYlGn"),
        "soil_health_score": ("Soil Health Score (0–100)", "YlGn"),
        "ndvi_season_mean": ("NDVI Season Mean", "Greens"),
        "mean_gdd": ("Mean Seasonal GDD", "YlOrRd"),
        "mean_precip": ("Mean Seasonal Precip (mm)", "Blues"),
        "mean_heat_days": ("Mean Heat-Stress Days", "OrRd"),
    }
    available_metrics = [k for k in metric_options if (thermal is not None and k in thermal.paddocks.columns) or k in master.columns]
    sel_metric = st.selectbox(
        tr.t(lang, "overview_map_metric"),
        available_metrics,
        format_func=lambda k: metric_options[k][0],
        key="overview_map_metric_select",
    )
    sel_label, sel_scale = metric_options[sel_metric]

    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        if thermal is not None:
            map_gdf = thermal.paddocks.copy()
            if sel_metric not in map_gdf.columns and sel_metric in master.columns:
                map_gdf = map_gdf.merge(
                    master[["unit_id", sel_metric]].rename(columns={"unit_id": "paddock_id"}),
                    on="paddock_id",
                    how="left",
                )
            fig = polygon_map(
                map_gdf,
                sel_metric,
                sel_label,
                colorscale=sel_scale,
                hover_data=hover_spec(map_gdf, {sel_metric: ":.2f", "thermal_comfort_score": ":.1f", "shade_pct": ":.0f", "latest_ndmi": ":.2f"}),
            )
            if fig is not None:
                fig.update_layout(height=420, margin=dict(l=10, r=10, t=50, b=10))
                event = st.plotly_chart(fig, use_container_width=True, on_select="rerun", key="overview_map_interactive")
                pts = getattr(getattr(event, "selection", None), "points", None) or []
                if pts and isinstance(pts[0], dict) and pts[0].get("location"):
                    st.session_state["selected_unit_id"] = str(pts[0]["location"])
    with rank_col:
        if thermal is not None:
            rank_df = map_gdf if sel_metric in map_gdf.columns else thermal.paddocks
            top = rank_df.dropna(subset=[sel_metric]).sort_values(sel_metric, ascending=False).head(5)
            if not top.empty:
                chart(ranked_bar(top, "paddock_id", sel_metric, sel_label, colorscale=sel_scale))

    with st.expander(tr.t(lang, "expander_coverage_audit")):
        coverage = pd.DataFrame(
            [
                {"Pillar": tr.t(lang, "pillar_trial_roi"), "Coverage": tr.localized_badge(trial.coverage_badge, lang)},
                {"Pillar": tr.t(lang, "pillar_pasture"), "Coverage": tr.localized_badge(pasture.coverage_badge, lang)},
                {
                    "Pillar": tr.t(lang, "pillar_herd_thermal"),
                    "Coverage": tr.localized_badge(thermal.badges["score"], lang) if thermal else tr.t(lang, "unavailable"),
                },
                {"Pillar": tr.t(lang, "pillar_tree_orchard"), "Coverage": tr.localized_badge(orchard.coverage_badge, lang)},
                {"Pillar": tr.t(lang, "pillar_drone_vrt"), "Coverage": tr.t(lang, "drone_coverage_demo")},
            ]
        )
        coverage = coverage.rename(columns={"Pillar": tr.t(lang, "col_pillar"), "Coverage": tr.t(lang, "col_coverage")})
        show_table(coverage)
        st.caption(tr.t(lang, "coverage_note"))

    with st.expander(tr.t(lang, "expander_master_table")):
        show_table(master)
    with st.expander(tr.t(lang, "expander_column_coverage")):
        show_table(di_table.compute_column_coverage(master))
    with st.expander("Evidence Source Matrix (Survey vs. Proxy vs. Measured)"):
        evidence_df = pd.DataFrame(
            [
                {"Evidence Class": "Public Survey (SSURGO)", "Metrics": "OM%, pH, CEC, AWC, Sand/Clay%, Soil Health Score", "Decision Use": "Baseline context only — not a current lab fertility test"},
                {"Evidence Class": "Satellite Optical Proxy (>=95% cloud-free)", "Metrics": "NDVI, NDRE, NDMI, Canopy Vigor, Orchard Z-NDRE", "Decision Use": "Screening & scouting prioritization — not direct yield/disease proof"},
                {"Evidence Class": "Modeled / Advisory Geometry", "Metrics": "TWI P95, THI Thermal Comfort, Refuge Outlines, Alert Buffers (50/100/150 m)", "Decision Use": "Advisory operational planning — verify on site"},
                {"Evidence Class": "Trial / Lab / Machine Export", "Metrics": "Treated vs. Control Yield, NPK Offset, Net Margin, VRT GPKG/SHP/ISO-XML", "Decision Use": "Direct operational & economic evaluation"},
            ]
        )
        show_table(evidence_df)
    if final_project is not None:
        if not final_project.weather_seasonal.empty:
            with st.expander(tr.t(lang, "expander_fp_weather")):
                show_table(final_project.weather_seasonal)
        if not final_project.crop_history.empty:
            with st.expander(tr.t(lang, "expander_fp_crop_history")):
                show_table(final_project.crop_history)
        if not final_project.ndvi_scenes.empty:
            with st.expander(tr.t(lang, "expander_fp_ndvi_scenes")):
                show_table(final_project.ndvi_scenes)
    if runtime_bundle is not None and hasattr(runtime_bundle, "fields"):
        composed = gc.compose_fields(runtime_bundle.fields, metric_col="latest_ndvi", source_layer="overview_fields")
        with st.expander(tr.t(lang, "expander_geom_audit")):
            show_table(gc.geometry_audit_summary(composed))
    with st.expander(tr.t(lang, "section_data_exports")):
        c1, c2, c3 = st.columns(3)
        c1.download_button(
            tr.t(lang, "download_master_csv"),
            master.to_csv(index=False).encode(),
            "master_intelligence_summary.csv",
            "text/csv",
            key="overview_master_csv",
        )
        c2.download_button(
            tr.t(lang, "download_kpi_json"),
            di_table.build_kpi_summary_json(
                trial, roi, pasture, thermal, orchard, master, runtime_bundle=runtime_bundle, final_project=final_project
            ).encode(),
            "suite_kpi_summary.json",
            "application/json",
            key="overview_kpi_json",
        )
        c3.download_button(
            tr.t(lang, "download_unified_geojson"),
            di_table.build_unified_geojson(master, runtime_bundle=runtime_bundle, trial_bundle=trial),
            "unified_fields.geojson",
            "application/geo+json",
            key="overview_unified_geojson",
        )


def view_storylines(
    final_project: Any | None,
    runtime_bundle: Any | None = None,
    lang: str = "en",
) -> None:
    if final_project is None or final_project.field_metrics.empty:
        st.info(tr.t(lang, "storylines_fixtures_note"))
        return

    fm = final_project.field_metrics
    ndvi_fields = fm[fm["ndvi_available"].fillna(False)] if "ndvi_available" in fm.columns else fm
    default_id = str(ndvi_fields["unit_id"].iloc[0]) if not ndvi_fields.empty else str(fm["unit_id"].iloc[0])
    field_ids = fm["unit_id"].astype(str).tolist()
    clicked_id = st.session_state.get("selected_unit_id")
    if clicked_id in field_ids:
        default_id = str(clicked_id)
    selected_id = st.selectbox(
        tr.t(lang, "storylines_field_select"),
        field_ids,
        index=field_ids.index(default_id) if default_id in field_ids else 0,
    )

    weather_daily = getattr(runtime_bundle, "weather_daily", pd.DataFrame()) if runtime_bundle is not None else pd.DataFrame()
    scenes_runtime = getattr(runtime_bundle, "scenes", pd.DataFrame()) if runtime_bundle is not None else pd.DataFrame()

    section(tr.t(lang, "storylines_weather_section"))
    w1, w2 = st.columns(2)
    with w1:
        fig_gdd, status_gdd = fp_charts.gdd_cumulative_figure(weather_daily, unit_id=selected_id)
        if fig_gdd is None:
            fig_gdd, status_gdd = fp_charts.gdd_totals_figure(final_project.weather_seasonal, unit_id=selected_id)
        if fig_gdd is not None:
            chart(fig_gdd, height=360)
            if status_gdd == "partial":
                st.caption("[PARTIAL] Daily weather unavailable; showing seasonal GDD totals.")
    with w2:
        fig_p, _ = fp_charts.precip_year_figure(final_project.weather_seasonal, unit_id=selected_id)
        if fig_p is not None:
            chart(fig_p, height=360)

    s1, s2, s3 = st.columns(3)
    with s1:
        f_heat, _ = fp_charts.stress_days_figure(
            final_project.weather_seasonal, selected_id, "heat_days", "Heat-Stress Days (Tmax >= 32 °C)", "Days", "#b42318"
        )
        if f_heat is not None:
            chart(f_heat, height=280)
    with s2:
        f_rain, _ = fp_charts.stress_days_figure(
            final_project.weather_seasonal, selected_id, "heavy_rain_days", "Heavy-Rain Days", "Days", "#2563eb"
        )
        if f_rain is not None:
            chart(f_rain, height=280)
    with s3:
        f_dry, _ = fp_charts.stress_days_figure(
            final_project.weather_seasonal, selected_id, "dry_spell_max_days", "Max Dry Spell (Days)", "Days", "#b7791f"
        )
        if f_dry is not None:
            chart(f_dry, height=280)

    section(tr.t(lang, "storylines_crop_soil_section"))
    c1, c2 = st.columns(2)
    with c1:
        f_crop, _ = fp_charts.crop_composition_figure(final_project.crop_history, unit_id=selected_id)
        if f_crop is not None:
            chart(f_crop, height=360)
    with c2:
        f_cssi, _ = fp_charts.cssi_figure(fm)
        if f_cssi is not None:
            chart(f_cssi, height=360)

    f_rot, _ = fp_charts.rotation_heatmap_figure(final_project.crop_history)
    if f_rot is not None:
        chart(f_rot, height=max(300, 24 * len(fm)))

    so1, so2 = st.columns(2)
    with so1:
        f_soil, st_soil = fp_charts.soil_health_figure(fm)
        if f_soil is not None:
            chart(f_soil, height=340)
            if st_soil == "partial":
                covered_n = int(fm["soil_health_score"].notna().sum())
                st.caption(f"[PARTIAL] Soil Health Score shown for {covered_n}/{len(fm)} covered fields.")
        else:
            st.info(tr.t(lang, "storylines_no_soil"))
    with so2:
        f_om, _ = fp_charts.om_awc_scatter_figure(fm)
        if f_om is not None:
            chart(f_om, height=340)

    tx1, tx2 = st.columns(2)
    with tx1:
        f_tex, _ = fp_charts.soil_texture_figure(fm)
        if f_tex is not None:
            chart(f_tex, height=320)
    with tx2:
        f_ph, _ = fp_charts.soil_ph_cec_figure(fm)
        if f_ph is not None:
            chart(f_ph, height=320)

    ndvi_df = final_project.ndvi_scenes
    if not ndvi_df.empty and (ndvi_df["unit_id"].astype(str) == selected_id).any():
        years = sorted(ndvi_df[ndvi_df["unit_id"].astype(str) == selected_id]["year"].astype(int).unique().tolist(), reverse=True)
        sel_year = st.selectbox(tr.t(lang, "storylines_year_select"), years, key="storylines_ndvi_year")
        n1, n2 = st.columns(2)
        with n1:
            f_ndvi, _ = fp_charts.ndvi_storyline_figure(
                ndvi_df, selected_id, int(sel_year), scenes_runtime=scenes_runtime, weather_daily=weather_daily
            )
            if f_ndvi is not None:
                chart(f_ndvi, height=360)
        with n2:
            f_ny, _ = fp_charts.ndvi_year_figure(final_project.ndvi_year_metrics, unit_id=selected_id)
            if f_ny is not None:
                chart(f_ny, height=360)
    else:
        st.info(tr.t(lang, "storylines_no_ndvi"))


def view_bioinput(bundle: Any, roi: Any, runtime: bool = False, lang: str = "en", runtime_bundle: Any | None = None) -> None:
    st.caption(tr.localized_badge(bundle.coverage_badge, lang))
    if runtime:
        st.caption(tr.t(lang, "runtime_bio_note"))
    with st.expander(tr.t(lang, "expander_adjust")):
        c1, c2 = st.columns(2)
        bio_cost = c1.number_input(
            tr.t(lang, "input_bio_cost"),
            min_value=0.0,
            value=float(roi.bio_input_cost_usd_ha),
            step=1.0,
        )
        crop_price = c2.number_input(
            tr.t(lang, "input_crop_price"),
            min_value=0.0,
            value=0.0,
            step=5.0,
        )
    roi = rc.evaluate_trial_roi(
        bundle,
        override_bio_cost_usd_ha=bio_cost,
        override_crop_price_usd_ton=crop_price if crop_price > 0 else None,
    )

    metric_row(
        [
            {
                "label": tr.t(lang, "metric_npk_saved"),
                "value": f"{roi.synthetic_npk_offset_pct:.1f}%",
                "delta": f"{roi.synthetic_npk_offset_kg_ha:.0f} kg/ha",
                "help": tr.t(lang, "help_npk_saved"),
            },
            {
                "label": tr.t(lang, "metric_fertilizer_savings"),
                "value": f"${roi.fertilizer_cost_savings_usd_ha:,.0f}/ha",
                "delta": tr.t(lang, "delta_input_cost_avoided"),
                "help": tr.t(lang, "help_fertilizer_savings"),
            },
            {
                "label": tr.t(lang, "metric_yield_lift"),
                "value": f"{roi.mean_yield_delta_pct:.1f}%",
                "delta": f"{roi.mean_yield_delta_ton_ha:+.2f} t/ha",
                "help": tr.t(lang, "help_yield_lift"),
            },
            {
                "label": tr.t(lang, "metric_net_margin"),
                "value": f"${roi.net_margin_delta_usd_ha:,.0f}/ha",
                "delta": f"ROI {roi.bio_input_roi_pct:.0f}%",
                "help": tr.t(lang, "help_net_margin_ha"),
            },
        ]
    )

    best = roi.replicate_economics.sort_values("net_margin_delta_usd_ha", ascending=False).iloc[0]
    if roi.net_margin_delta_usd_ha >= 0:
        callout(
            "success",
            tr.t(
                lang,
                "callout_protocol_pays",
                crop=best["crop"],
                net=best["net_margin_delta_usd_ha"],
                npk=roi.synthetic_npk_offset_pct,
                yield_delta=best["delta_yield_pct"],
                resilience=roi.stress_resilience_rating.replace("_", " ").lower(),
            ),
            lang,
        )
    else:
        callout(
            "warning",
            tr.t(
                lang,
                "callout_input_gap",
                net=roi.net_margin_delta_usd_ha,
                yield_delta=roi.mean_yield_delta_pct,
                npk=roi.synthetic_npk_offset_pct,
            ),
            lang,
        )

    section(tr.t(lang, "section_trial_zones"), tr.t(lang, "map_rank_margin"))
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        fig = polygon_map(
            bundle.zones_gdf,
            "yield_ton_ha",
            tr.t(lang, "map_title_trial_yield"),
            colorscale="YlOrRd",
            hover_data=hover_spec(bundle.zones_gdf, {"yield_ton_ha": ":.2f", "treatment": True, "crop": True, "replicate": True}),
        )
        if fig is not None:
            chart(fig)
        else:
            st.info(tr.t(lang, "info_no_boundaries"))
    with rank_col:
        chart(ranked_bar(roi.replicate_economics, "treated_zone_id", "net_margin_delta_usd_ha", tr.t(lang, "chart_net_margin_replicate"), suffix=" USD/ha", colorscale="RdYlGn"))

    if not roi.replicate_economics.empty and {"treated_yield_ton_ha", "control_yield_ton_ha"}.issubset(roi.replicate_economics.columns):
        y_long = roi.replicate_economics.melt(
            id_vars=["replicate"],
            value_vars=["treated_yield_ton_ha", "control_yield_ton_ha"],
            var_name="Group",
            value_name="Yield (t/ha)",
        )
        y_long["Group"] = y_long["Group"].map({"treated_yield_ton_ha": "Treated", "control_yield_ton_ha": "Control"})
        fig_tc = px.bar(
            y_long,
            x="replicate",
            y="Yield (t/ha)",
            color="Group",
            barmode="group",
            color_discrete_map={"Treated": "#1b7f3b", "Control": "#9aa59c"},
            title=tr.t(lang, "chart_treated_vs_control"),
        )
        chart(fig_tc, height=320)

    section(
        "Ventana de bio-aplicación" if lang == "es" else "Bio-Spray Window",
        "Evaluación de temperatura, humedad y lluvia para aplicación de bioinsumos (sin datos horarios de viento)."
        if lang == "es"
        else "Temperature, humidity, and rain screening for live bio-input application (hourly wind unavailable).",
    )
    weather_src = pd.DataFrame()
    if runtime_bundle is not None and hasattr(runtime_bundle, "weather_daily") and not runtime_bundle.weather_daily.empty:
        wd = runtime_bundle.weather_daily.copy()
        wd["date"] = pd.to_datetime(wd["date"])
        weather_src = wd.sort_values("date").groupby("date", as_index=False).mean(numeric_only=True).tail(7)
    elif (FIXTURES / "pasture_heat_forecast_sample.csv").exists():
        weather_src = pd.read_csv(FIXTURES / "pasture_heat_forecast_sample.csv").head(7)

    if not weather_src.empty:
        spray_df = bsw.evaluate_spray_windows(weather_src, lang=lang)
        latest_sw = spray_df.iloc[-1]
        tone = "success" if latest_sw["status"] == "OPTIMAL" else ("warning" if latest_sw["status"] == "CAUTION" else "error")
        callout(tone, f"{latest_sw['date']} · {latest_sw['status']} ({latest_sw['score']}/100) — {latest_sw['reason']}", lang)
        with st.expander("Ventanas recientes de bio-aplicación" if lang == "es" else "Recent bio-spray windows"):
            show_table(spray_df)
    else:
        st.info("No weather series available for spray-window scoring.")

    with st.expander(tr.t(lang, "expander_replicate_audit")):
        show_table(roi.replicate_economics)
    with st.expander(tr.t(lang, "expander_zone_auc")):
        show_table(bundle.zones_df)
    with st.expander(tr.t(lang, "expander_rejected_gate")):
        if bundle.scenes_rejected.empty:
            st.success(tr.t(lang, "success_no_scenes_rejected"))
        else:
            show_table(bundle.scenes_rejected)
    with st.expander(tr.t(lang, "downloads")):
        st.download_button(tr.t(lang, "download_trial_csv"), bundle.zones_df.to_csv(index=False).encode(), "innovatech_bio_trial_metrics.csv", "text/csv")
        st.download_button(tr.t(lang, "download_roi_json"), json.dumps(roi.to_dict(), indent=2).encode(), "innovatech_bio_roi_summary.json", "application/json")


def view_pasture(pasture: Any, thermal: Any | None, lang: str = "en") -> None:
    summary = pasture.paddocks_summary
    if summary.empty:
        st.warning(tr.t(lang, "warn_no_paddock_scenes"))

    st.caption(tr.localized_badge(pasture.coverage_badge, lang))
    if thermal is not None:
        st.caption(" · ".join(tr.localized_badge(badge, lang) for badge in thermal.badges.values()))
    ready = int((summary["rotation_status"] == "READY_FOR_ROTATION").sum()) if not summary.empty else 0
    over = int((summary["rotation_status"] == "OVERGRAZED").sum()) if not summary.empty else 0
    coolest = thermal.paddocks.sort_values("thermal_comfort_score", ascending=False).iloc[0] if thermal is not None else None

    metric_row(
        [
            {
                "label": tr.t(lang, "metric_herd_heat_stress"),
                "value": tr.term(lang, thermal.current_level) if thermal else tr.t(lang, "n_a"),
                "delta": tr.t(lang, "delta_thi_now", thi=thermal.current_thi) if thermal else None,
                "help": tr.t(lang, "help_herd_heat_stress"),
            },
            {
                "label": tr.t(lang, "metric_coolest_paddock"),
                "value": str(coolest["paddock_id"]) if coolest is not None else tr.t(lang, "n_a"),
                "delta": f"{coolest['cooling_advantage_c']:+.1f} °C" if coolest is not None else None,
                "help": tr.t(lang, "help_coolest_paddock"),
            },
            {
                "label": tr.t(lang, "metric_ready_to_graze"),
                "value": f"{ready}/{len(summary)}",
                "delta": tr.t(lang, "delta_rotation_ready"),
                "help": tr.t(lang, "help_ready_to_graze"),
            },
            {
                "label": tr.t(lang, "metric_overgrazed"),
                "value": str(over),
                "delta": tr.t(lang, "delta_rest_required") if over else tr.t(lang, "none"),
                "help": tr.t(lang, "help_overgrazed"),
            },
        ]
    )

    if thermal is not None and thermal.heat_wave and not thermal.refuges.empty:
        top = thermal.refuges.iloc[0]
        callout(
            "error" if thermal.peak_level == "SEVERE_STRESS" else "warning",
            tr.t(
                lang,
                "callout_open_first",
                paddock=top["paddock_id"],
                score=top["thermal_comfort_score"],
                cool=top["cooling_advantage_c"],
                dm=top["grazeable_dm_kg_ha"],
                thi=thermal.peak_thi,
                level=tr.term(lang, thermal.peak_level).lower(),
            ),
            lang,
        )
    elif thermal is not None:
        callout("info", tr.t(lang, "callout_no_thi"), lang)

    section(tr.t(lang, "section_paddock_canvas"), tr.t(lang, "caption_switch_layer"))
    layer_keys = ["thermal", "shade", "ndmi", "biomass"]
    layer_labels = {
        "thermal": tr.t(lang, "layer_thermal"),
        "shade": tr.t(lang, "layer_shade"),
        "ndmi": tr.t(lang, "layer_ndmi"),
        "biomass": tr.t(lang, "layer_biomass"),
    }
    layer = st.segmented_control(
        tr.t(lang, "map_layer"),
        options=layer_keys,
        format_func=lambda key: layer_labels[key],
        default="thermal",
    )
    if thermal is None:
        layer = "biomass"
    layer = layer or "thermal"

    field_specs = {
        "thermal": ("thermal_comfort_score", "RdYlGn", "label_comfort", "/100", "map_title_thermal"),
        "shade": ("shade_pct", "YlGn", "label_tree_shade", "%", "layer_shade"),
        "ndmi": ("latest_ndmi", "Blues", "label_ndmi_moisture", "", "layer_ndmi"),
        "biomass": ("grazeable_dm_kg_ha", "YlGn", "label_grazeable_dm", " kg/ha", "layer_biomass"),
    }
    value_col, scale, label_key, suffix, chart_label_key = field_specs[layer]
    label = tr.t(lang, label_key)
    chart_label = tr.t(lang, chart_label_key)

    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        gdf = thermal.paddocks if thermal is not None else pasture.paddocks_gdf
        if value_col in gdf.columns:
            composed_paddocks = gc.compose_paddocks(
                gdf,
                refuges_df=thermal.refuges if thermal is not None else None,
                metric_col=value_col,
            )
            zones_only = composed_paddocks[composed_paddocks["geometry_kind"] == "zone"]
            refuges_only = composed_paddocks[composed_paddocks["geometry_kind"] == "refuge_zone"]
            fig = polygon_map(
                zones_only,
                value_col,
                label,
                colorscale=scale,
                hover_data=hover_spec(zones_only, {value_col: ":.2f", "rotation_status": True, "treatment": True}),
            )
            if fig is not None:
                if not refuges_only.empty:
                    lons_r, lats_r = mh.boundary_lines(refuges_only)
                    if lons_r:
                        fig.add_trace(
                            go.Scattermap(
                                lon=lons_r,
                                lat=lats_r,
                                mode="lines",
                                line=dict(color="#FF9800", width=2.5),
                                name="Thermal refuge (advisory)",
                                hoverinfo="skip",
                                showlegend=False,
                            )
                        )
                chart(fig)
        else:
            st.info(tr.t(lang, "info_no_layer", label=label))
    with rank_col:
        gdf = thermal.paddocks if thermal is not None else pasture.paddocks_gdf
        if value_col in gdf.columns:
            ranked = gdf.dropna(subset=[value_col]).sort_values(value_col, ascending=False).head(6)
            chart(
                ranked_bar(
                    ranked,
                    "paddock_id",
                    value_col,
                    tr.t(lang, "chart_top", label=chart_label),
                    suffix=suffix,
                    colorscale=scale,
                    decimals=0 if suffix in ("%", "/100") else 1,
                )
            )

    if thermal is not None:
        section(tr.t(lang, "section_heat_forecast"), tr.t(lang, "caption_heat_thresholds"))
        forecast = thermal.forecast.copy()
        colors = {"COMFORT": "#2E7D32", "MILD_STRESS": "#F9A825", "MODERATE_STRESS": "#EF6C00", "SEVERE_STRESS": "#C62828"}
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=forecast["date"],
                y=forecast["thi"],
                mode="lines+markers",
                line=dict(color="#2E7D32", width=3),
                marker=dict(size=10, color=[colors[level] for level in forecast["thi_level"]]),
                hovertemplate="%{x}<br>THI %{y:.1f}<extra></extra>",
            )
        )
        for threshold, text, color in (
            (thm.THI_COMFORT, tr.t(lang, "thresh_mild"), "#F9A825"),
            (thm.THI_MODERATE, tr.t(lang, "thresh_moderate"), "#EF6C00"),
            (thm.THI_SEVERE, tr.t(lang, "thresh_severe"), "#C62828"),
        ):
            fig.add_hline(y=threshold, line_dash="dash", line_color=color, annotation_text=text)
        fig.update_layout(title=tr.t(lang, "chart_daily_peak_thi"), yaxis_title="THI", xaxis_title="")
        chart(fig, height=300)

    if not summary.empty:
        p1, p2 = st.columns(2)
        with p1:
            if {"total_dm_kg_ha", "grazeable_dm_kg_ha"}.issubset(summary.columns):
                b_long = summary.melt(
                    id_vars=["paddock_id"],
                    value_vars=["total_dm_kg_ha", "grazeable_dm_kg_ha"],
                    var_name="Metric",
                    value_name="kg DM/ha",
                )
                b_long["Metric"] = b_long["Metric"].map({"total_dm_kg_ha": "Total DM", "grazeable_dm_kg_ha": "Grazeable DM"})
                chart(px.bar(b_long, x="paddock_id", y="kg DM/ha", color="Metric", barmode="group", title=tr.t(lang, "chart_pasture_biomass")), height=320)
        with p2:
            if not pasture.treatment_comparison.empty and "mean_carrying_capacity_ugg_ha" in pasture.treatment_comparison.columns:
                chart(
                    px.bar(
                        pasture.treatment_comparison,
                        x="treatment",
                        y="mean_carrying_capacity_ugg_ha",
                        color="treatment",
                        title=tr.t(lang, "chart_pasture_treatments"),
                        labels={"mean_carrying_capacity_ugg_ha": "UGG/ha", "treatment": ""},
                    ),
                    height=320,
                )

    with st.expander(tr.t(lang, "expander_paddock_audit")):
        show_table(summary)
    with st.expander(tr.t(lang, "expander_inoculated_forage")):
        show_table(pasture.treatment_comparison)
    if thermal is not None:
        with st.expander(tr.t(lang, "expander_thermal_audit")):
            cols = ["paddock_id", "treatment", "shade_pct", "twi_p95", "lst_c", "latest_ndmi", "thermal_comfort_score", "cooling_advantage_c", "missing_layers", "rotation_status"]
            show_table(thermal.paddocks[[c for c in cols if c in thermal.paddocks.columns]])
        with st.expander(tr.t(lang, "expander_inoculated_micro")):
            show_table(thermal.treatment_comparison)
    with st.expander(tr.t(lang, "expander_rejected_scenes")):
        show_table(pasture.timeseries_rejected)
    with st.expander(tr.t(lang, "downloads")):
        st.download_button(
            tr.t(lang, "download_paddock_csv"),
            summary.to_csv(index=False).encode(),
            "innovatech_bio_pasture_summary.csv",
            "text/csv",
        )
        if thermal is not None:
            st.download_button(
                tr.t(lang, "download_thermal_csv"),
                thermal.paddocks.drop(columns=["geometry"], errors="ignore").to_csv(index=False).encode(),
                "innovatech_bio_thermal_comfort.csv",
                "text/csv",
            )


def view_orchard(bundle: Any, lang: str = "en") -> None:
    st.caption(tr.localized_badge(bundle.coverage_badge, lang))
    alerts = bundle.alerts_df
    critical = int((alerts["severity"] == "CRITICAL").sum()) if not alerts.empty else 0
    watch = int((alerts["severity"] == "WATCH").sum()) if not alerts.empty else 0
    lowest = alerts.sort_values("z_ndre").iloc[0] if not alerts.empty else None

    metric_row(
        [
            {
                "label": tr.t(lang, "metric_critical_alerts"),
                "value": str(critical),
                "delta": tr.t(lang, "delta_scout_48") if critical else tr.t(lang, "none"),
                "help": tr.t(lang, "help_critical_alerts"),
            },
            {
                "label": tr.t(lang, "metric_watch_alerts"),
                "value": str(watch),
                "delta": tr.t(lang, "delta_scout_7") if watch else tr.t(lang, "none"),
                "help": tr.t(lang, "help_watch_alerts"),
            },
            {
                "label": tr.t(lang, "metric_units_monitored"),
                "value": str(len(bundle.unit_diagnostics)),
                "delta": tr.t(lang, "delta_blocks_crowns"),
                "help": tr.t(lang, "help_units_monitored"),
            },
            {
                "label": tr.t(lang, "metric_lowest_ndre_z"),
                "value": f"{lowest['z_ndre']:.1f}" if lowest is not None else tr.t(lang, "n_a"),
                "delta": str(lowest["unit_id"]) if lowest is not None else None,
                "help": tr.t(lang, "help_lowest_ndre_z"),
            },
        ]
    )

    if critical and lowest is not None:
        callout(
            "error",
            tr.t(lang, "callout_scout_critical", unit=lowest["unit_id"], z=lowest["z_ndre"], ndwi=lowest["ndwi"]),
            lang,
        )
    elif watch:
        callout("warning", tr.t(lang, "callout_watch"), lang)
    else:
        callout("success", tr.t(lang, "callout_no_alerts"), lang)

    section(tr.t(lang, "section_early_warning"), tr.t(lang, "caption_ndre_ranking"))
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        if not alerts.empty:
            pins = gpd.GeoDataFrame(alerts, geometry=gpd.points_from_xy(alerts["lon"], alerts["lat"]), crs="EPSG:4326")
            buffers = gc.compose_alert_buffers(alerts, boundary_gdf=bundle.units_gdf)
            fig = point_map(
                pins,
                "severity",
                tr.t(lang, "map_title_alert_pins"),
                color_map={"CRITICAL": "#C62828", "WATCH": "#F9A825", "LOW": "#1565C0"},
                hover_data={"z_ndre": ":.2f", "delta_ndre": ":.2f", "ndwi": ":.2f"},
                boundary_gdf=bundle.units_gdf,
            )
            if not buffers.empty:
                lons_b, lats_b = mh.boundary_lines(buffers)
                if lons_b:
                    fig.add_trace(
                        go.Scattermap(
                            lon=lons_b,
                            lat=lats_b,
                            mode="lines",
                            line=dict(color="#FFB300", width=2),
                            name="Scouting buffer",
                            hoverinfo="skip",
                            showlegend=False,
                        )
                    )
            chart(fig)
            st.caption(tr.t(lang, "caption_alert_buffers"))
        else:
            st.success(tr.t(lang, "success_no_alerts_window"))
    with rank_col:
        if not bundle.unit_diagnostics.empty:
            diagnostics = bundle.unit_diagnostics.copy()
            chart(ranked_bar(diagnostics.sort_values("z_ndre").head(8), "unit_id", "z_ndre", tr.t(lang, "chart_lowest_ndre_z"), suffix=" Z", colorscale="RdYlGn"))
    if not alerts.empty:
        o1, o2 = st.columns(2)
        with o1:
            sev_counts = alerts.groupby("severity", as_index=False)["unit_id"].count().rename(columns={"unit_id": "Alerts"})
            chart(
                px.bar(
                    sev_counts,
                    x="severity",
                    y="Alerts",
                    color="severity",
                    color_discrete_map={"CRITICAL": "#C62828", "WATCH": "#F9A825", "LOW": "#1565C0"},
                    title=tr.t(lang, "chart_orchard_severity"),
                ),
                height=300,
            )
        with o2:
            chart(
                px.scatter(
                    alerts,
                    x="z_ndre",
                    y="delta_ndre",
                    color="severity",
                    hover_name="unit_id",
                    color_discrete_map={"CRITICAL": "#C62828", "WATCH": "#F9A825", "LOW": "#1565C0"},
                    title=tr.t(lang, "chart_orchard_anomaly"),
                ),
                height=300,
            )
        section(tr.t(lang, "section_active_alerts"), tr.t(lang, "caption_full_audit"))
        show_table(
            alerts[["unit_id", "unit_type", "crop_variety", "severity", "primary_trigger", "z_ndre", "delta_ndre", "canopy_thinning_pct", "recommended_intervention"]]
        )

    with st.expander(tr.t(lang, "expander_unit_diagnostics")):
        show_table(bundle.unit_diagnostics)
    with st.expander(tr.t(lang, "expander_rejected_gate")):
        show_table(bundle.rejected_timeseries)
    with st.expander(tr.t(lang, "downloads")):
        if not alerts.empty:
            st.download_button(
                tr.t(lang, "download_alerts_geojson"),
                json.dumps(bundle.alerts_geojson(), indent=2).encode(),
                "innovatech_bio_orchard_alerts.geojson",
                "application/geo+json",
            )
            st.download_button(
                tr.t(lang, "download_alerts_csv"),
                alerts.to_csv(index=False).encode(),
                "innovatech_bio_orchard_alerts.csv",
                "text/csv",
            )
            buffers = gc.compose_alert_buffers(alerts, boundary_gdf=bundle.units_gdf)
            if not buffers.empty:
                st.download_button(
                    tr.t(lang, "download_alert_buffers_geojson"),
                    gc.to_geojson_bytes(buffers),
                    "innovatech_bio_orchard_alert_buffers.geojson",
                    "application/geo+json",
                )


def field_context_map(
    field_gdf: gpd.GeoDataFrame,
    overlay: dict[str, Any] | None,
    title: str,
) -> Any:
    """Satellite basemap + optional 4326 raster overlay + field boundary outline."""
    view = mh.fit_map_view(field_gdf, pad=0.18)
    lons, lats = mh.boundary_lines(field_gdf)
    fig = go.Figure()
    fig.add_trace(
        go.Scattermap(
            lon=lons,
            lat=lats,
            mode="lines",
            line=dict(color="#FFFFFF", width=3),
            name="Field boundary",
            hoverinfo="skip",
            showlegend=False,
        )
    )
    layers = [*mh.satellite_layers(), *([overlay] if overlay else [])]
    fig.update_layout(
        title=title,
        map_style="white-bg",
        map_center=view["center"],
        map_zoom=view["zoom"],
        map_layers=layers,
    )
    return fig


def view_drone(runtime_bundle: Any | None = None, lang: str = "en") -> None:
    if runtime_bundle is not None:
        field_ids = sorted(runtime_bundle.fields["field_id"].tolist())
        field_id = st.selectbox(tr.t(lang, "label_field_for_vrt"), field_ids)
        workdir = Path(tempfile.gettempdir()) / "innovatech-bio-runtime" / runtime_bundle.grower_slug / field_id
        context = load_runtime_drone(runtime_bundle, field_id, str(workdir))
        demo = {**context, "workdir": workdir}
        stack = context["stack"]
        field_gdf = runtime_bundle.fields[runtime_bundle.fields["field_id"] == field_id]
        real_ndvi = bool(context["real_ndvi"])
        real_dem = bool(context["real_dem"])
        demo["topo"] = mt.analyze_micro_topography(
            stack.arrays["dsm"],
            stack.arrays["dtm"],
            stack.arrays.get("ndvi"),
            stack.mask,
            stack.resolution_m,
        )
        layer_badge = (
            tr.t(lang, "drone_badge_real")
            if real_dem and real_ndvi
            else tr.t(lang, "drone_partial_prefix")
            + (tr.t(lang, "real_dem") if real_dem else tr.t(lang, "synthetic_dem"))
            + " "
            + ("and" if lang == "en" else "y")
            + " "
            + (tr.t(lang, "real_ndvi") if real_ndvi else tr.t(lang, "synthetic_ndvi"))
        )
        st.caption(tr.t(lang, "caption_runtime_field", field=field_id, badge=layer_badge, crs=stack.crs))
    else:
        demo = load_drone_demo()
        stack = demo["stack"]
        bounds = mh.raster_bounds_4326(stack.crs, stack.transform, stack.shape)
        field_gdf = gpd.GeoDataFrame(
            {"field_id": ["DEMO-FIELD"]},
            geometry=[box(*bounds)],
            crs="EPSG:4326",
        )
        real_ndvi = False
        real_dem = False
    topo = demo["topo"]
    metrics = topo.metrics

    k = int(st.segmented_control(tr.t(lang, "label_zones_k"), options=[3, 4, 5], default=3) or 3)
    prescription = vp.build_vrt_prescription(stack, topo, k=k, export_formats=("csv",))
    zones = gc.compose_vrt_zones(prescription.zones_gdf, boundary_gdf=field_gdf)
    zones = bcr.recommend_consortium_for_zones(zones)
    high_zone = zones.sort_values("rate_l_ha", ascending=False).iloc[0]

    ndvi_arr = np.asarray(stack.arrays.get("ndvi"), dtype=float)
    valid_vals = ndvi_arr[np.asarray(stack.mask, dtype=bool) & np.isfinite(ndvi_arr)]
    if valid_vals.size > 0 and float(np.mean(valid_vals)) > 0:
        cv_pct = 100.0 * float(np.std(valid_vals)) / float(np.mean(valid_vals))
        if cv_pct < 15.0:
            st.warning(f"VRT Variability Gate: Field NDVI CV is {cv_pct:.1f}% (< 15%) — uniform rate recommended; VRT may not pay.")
        elif cv_pct <= 25.0:
            st.info(f"VRT Variability Gate: Field NDVI CV is {cv_pct:.1f}% (15–25%) — VRT seeding & nitrogen likely pay.")
        else:
            st.success(f"VRT Variability Gate: Field NDVI CV is {cv_pct:.1f}% (> 25%) — high variability; all VRT applications likely pay.")

    metric_row(
        [
            {
                "label": tr.t(lang, "metric_stands_detected"),
                "value": f"{metrics['stand_count']}",
                "delta": tr.t(lang, "delta_canopy_objects"),
                "help": tr.t(lang, "help_stands_detected"),
            },
            {
                "label": tr.t(lang, "metric_canopy_gap"),
                "value": f"{metrics['gap_fraction_pct']:.0f}%",
                "delta": tr.t(lang, "delta_field_area"),
                "help": tr.t(lang, "help_canopy_gap"),
            },
            {
                "label": tr.t(lang, "metric_mean_canopy_height"),
                "value": f"{metrics['mean_canopy_height_m']:.1f} m",
                "delta": "CHM = DSM − DTM",
                "help": tr.t(lang, "help_mean_canopy_height"),
            },
            {
                "label": tr.t(lang, "metric_mean_twi"),
                "value": f"{metrics['mean_twi']:.1f}",
                "delta": tr.t(lang, "delta_wetness_index"),
                "help": tr.t(lang, "help_mean_twi"),
            },
        ]
    )

    callout(
        "info",
        tr.t(
            lang,
            "callout_apply_rate",
            rate=high_zone["rate_l_ha"],
            zone=high_zone["zone_id"],
            area=high_zone["area_ha"],
            vigor=high_zone["vigor_idx"],
        ),
        lang,
    )

    section(tr.t(lang, "section_drone_canvas"), tr.t(lang, "caption_drone_canvas"))
    layer_labels = {
        "chm": tr.t(lang, "layer_canopy_height"),
        "ndvi": tr.t(lang, "layer_ndvi"),
        "twi": tr.t(lang, "layer_twi"),
        "prescription": tr.t(lang, "layer_prescription"),
    }
    layer = st.segmented_control(
        tr.t(lang, "label_drone_layer"),
        options=["chm", "ndvi", "twi", "prescription"],
        format_func=lambda key: layer_labels[key],
        default="chm",
    ) or "chm"
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        if layer == "prescription":
            fig = polygon_map(
                zones,
                "rate_l_ha",
                tr.t(lang, "map_title_prescription"),
                colorscale="YlOrBr",
                hover_data={"rate_l_ha": ":.1f", "area_ha": ":.2f", "vigor_idx": ":.2f"},
            )
            if fig is not None:
                chart(fig)
        else:
            overlay = None
            if layer == "ndvi":
                if real_ndvi:
                    ndvi_bounds = mh.raster_bounds_4326(stack.crs, stack.transform, stack.shape)
                    overlay = mh.ndvi_image_layer(stack.arrays["ndvi"], ndvi_bounds, mask=stack.mask)
                    title = tr.t(lang, "drone_title_ndvi_real")
                elif runtime_bundle is None:
                    ndvi_bounds = mh.raster_bounds_4326(stack.crs, stack.transform, stack.shape)
                    overlay = mh.ndvi_image_layer(stack.arrays["ndvi"], ndvi_bounds, mask=stack.mask)
                    title = tr.t(lang, "drone_title_ndvi_synth")
                else:
                    title = tr.t(lang, "drone_title_boundary")
            else:
                title = tr.t(lang, "drone_title_layer_boundary", layer=layer_labels[layer])
            fig = field_context_map(field_gdf, overlay, title)
            chart(fig)
            if layer == "ndvi" and runtime_bundle is not None and not real_ndvi:
                st.caption(tr.t(lang, "caption_drone_no_ndvi"))
            elif layer in ("chm", "twi"):
                st.caption(tr.t(lang, "caption_drone_synthetic_layer", layer=layer_labels[layer]))
    with rank_col:
        chart(ranked_bar(zones, "zone_id", "rate_l_ha", tr.t(lang, "chart_zone_ranking", k=k), suffix=" L/ha", colorscale="YlOrBr", decimals=0))
        chart(
            px.bar(
                zones.sort_values("rate_l_ha"),
                x="zone_id",
                y="area_ha",
                color="rate_l_ha",
                color_continuous_scale="YlOrBr",
                title=tr.t(lang, "chart_vrt_area_rate"),
                labels={"area_ha": "Area (ha)", "zone_id": "Zone", "rate_l_ha": "L/ha"},
            ),
            height=260,
        )

    with st.expander(tr.t(lang, "expander_raster_preview")):
        arrays = {
            "chm": (topo.chm, "Greens", "raster_title_canopy_height"),
            "ndvi": (stack.arrays["ndvi"], "RdYlGn", "raster_title_ndvi"),
            "twi": (topo.twi, "Blues", "raster_title_twi"),
        }
        preview_layer = layer if layer in arrays else "chm"
        array, scale, title_key = arrays[preview_layer]
        grid = np.asarray(array)
        rows, cols = grid.shape
        left, bottom, right, top = stack.bounds_utm
        fig = px.imshow(
            grid,
            color_continuous_scale=scale,
            origin="upper",
            x=np.linspace(left, right, cols),
            y=np.linspace(top, bottom, rows),
            title=tr.t(lang, "raster_title_utm", title=tr.t(lang, title_key)),
        )
        fig.update_xaxes(title=tr.t(lang, "axis_utm_x"), tickformat=",.0f")
        fig.update_yaxes(title=tr.t(lang, "axis_utm_y"), tickformat=",.0f")
        chart(fig, height=360)
        if preview_layer == "ndvi":
            source_note = tr.t(lang, "source_note_ndvi_real") if real_ndvi else tr.t(lang, "source_note_ndvi_synth")
        elif preview_layer == "twi":
            source_note = tr.t(lang, "source_note_twi_real") if real_dem else tr.t(lang, "source_note_twi_synth")
        else:
            source_note = tr.t(lang, "source_note_chm_synth")
        st.caption(
            tr.t(
                lang,
                "raster_grid_note",
                source_note=source_note,
                rows=rows,
                cols=cols,
                res0=stack.resolution_m[0],
                res1=stack.resolution_m[1],
            )
        )

    with st.expander("Bio-Consortium Recommendations per Zone" if lang == "en" else "Recomendaciones de bio-consorcio por zona"):
        rec_cols = [c for c in ("zone_id", "area_ha", "vigor_idx", "consortium_profile", "priority", "recommended_rate_l_ha", "rationale") if c in zones.columns]
        show_table(zones[rec_cols])

    with st.expander(tr.t(lang, "expander_zone_audit")):
        show_table(zones.drop(columns=["geometry"], errors="ignore"))
    with st.expander(tr.t(lang, "expander_topo_metrics")):
        show_table(pd.DataFrame([metrics]))
    with st.expander(tr.t(lang, "expander_download_vrt")):
        out_dir = Path(demo["workdir"]) / "exports"
        exported = vp.build_vrt_prescription(stack, topo, k=k, output_dir=out_dir, export_formats=("gpkg", "shp", "isoxml", "csv")).export_paths
        c1, c2, c3, c4 = st.columns(4)
        c1.download_button(tr.t(lang, "download_geopackage"), exported["gpkg"].read_bytes(), "innovatech_bio_vrt.gpkg", "application/geopackage+sqlite3")
        shp_buffer = io.BytesIO()
        with zipfile.ZipFile(shp_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for suffix in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
                part = exported["shp"].with_suffix(suffix)
                if part.exists():
                    zf.write(part, arcname=part.name)
        c2.download_button(tr.t(lang, "download_shapefile_zip"), shp_buffer.getvalue(), "innovatech_bio_vrt_shp.zip", "application/zip")
        c3.download_button(tr.t(lang, "download_isoxml"), exported["isoxml"].read_bytes(), "TASKDATA.XML", "application/xml")
        c4.download_button(tr.t(lang, "download_zone_csv"), exported["csv"].read_bytes(), "innovatech_bio_vrt_zones.csv", "text/csv")
        st.caption(tr.t(lang, "caption_isoxml_note"))
    with st.expander(tr.t(lang, "expander_crs_metadata")):
        st.json(
            {
                "analysis_crs": stack.crs,
                "storage_crs": "EPSG:4326",
                "pixel_size_m": [round(v, 3) for v in stack.resolution_m],
                "grid_shape": list(stack.shape),
                "valid_field_pixels": int(stack.mask.sum()),
                "basemap": mh.ESRI_ATTRIBUTION,
                "layer_sources": {
                    "dem": tr.t(lang, "src_real_dem") if real_dem else tr.t(lang, "src_synthetic"),
                    "ndvi": tr.t(lang, "src_real_accepted") if real_ndvi else tr.t(lang, "src_synthetic"),
                    "chm": tr.t(lang, "src_chm_synthetic"),
                    "twi": tr.t(lang, "src_twi_real_dem") if real_dem else tr.t(lang, "src_synthetic"),
                },
            }
        )


def view_report(
    trial: Any,
    roi: Any,
    pasture: Any,
    orchard: Any,
    thermal: Any | None,
    lang: str = "en",
    runtime_bundle: Any | None = None,
    final_project: Any | None = None,
) -> None:
    alerts = orchard.alerts_df
    critical = int((alerts["severity"] == "CRITICAL").sum()) if not alerts.empty else 0
    metric_row(
        [
            {
                "label": tr.t(lang, "metric_pillars_covered"),
                "value": "4/4",
                "delta": tr.t(lang, "delta_pillars"),
                "help": tr.t(lang, "help_pillars_covered"),
            },
            {
                "label": tr.t(lang, "metric_bio_net_margin"),
                "value": f"${roi.net_margin_delta_usd_ha:,.0f}/ha",
                "delta": f"ROI {roi.bio_input_roi_pct:.0f}%",
                "help": tr.t(lang, "help_bio_net_margin"),
            },
            {
                "label": tr.t(lang, "metric_peak_herd_thi"),
                "value": f"{thermal.peak_thi:.0f}" if thermal else tr.t(lang, "n_a"),
                "delta": tr.term(lang, thermal.peak_level) if thermal else tr.t(lang, "unavailable"),
                "help": tr.t(lang, "help_peak_herd_thi"),
            },
            {
                "label": tr.t(lang, "metric_critical_orchard_alerts"),
                "value": str(critical),
                "delta": tr.t(lang, "delta_scout_now") if critical else tr.t(lang, "none"),
                "help": tr.t(lang, "help_critical_orchard_alerts"),
            },
        ]
    )
    report = build_suite_report(trial, roi, pasture, orchard, thermal, lang=lang)
    master = di_table.build_master_table(
        trial, roi, pasture, thermal, orchard, runtime_bundle=runtime_bundle, final_project=final_project
    )
    c1, c2, c3, c4 = st.columns(4)
    c1.download_button(tr.t(lang, "download_grower_report"), report.encode(), "innovatech_bio_suite_report.md", "text/markdown")
    c2.download_button(tr.t(lang, "download_master_csv"), master.to_csv(index=False).encode(), "master_intelligence_summary.csv", "text/csv", key="report_master_csv")
    c3.download_button(
        tr.t(lang, "download_kpi_json"),
        di_table.build_kpi_summary_json(
            trial, roi, pasture, thermal, orchard, master, runtime_bundle=runtime_bundle, final_project=final_project
        ).encode(),
        "suite_kpi_summary.json",
        "application/json",
        key="report_kpi_json",
    )
    c4.download_button(
        tr.t(lang, "download_unified_geojson"),
        di_table.build_unified_geojson(master, runtime_bundle=runtime_bundle, trial_bundle=trial),
        "unified_fields.geojson",
        "application/geo+json",
        key="report_unified_geojson",
    )
    st.markdown(report)


# ---------------------------------------------------------------------------
# Suite report
# ---------------------------------------------------------------------------
def build_suite_report(
    trial_bundle: Any,
    roi: Any,
    pasture: Any,
    orchard: Any,
    thermal: Any | None = None,
    lang: str = "en",
) -> str:
    lines = [
        tr.t(lang, "report_title"),
        "",
        tr.t(lang, "report_coverage"),
        f"- {tr.localized_badge(trial_bundle.coverage_badge, lang)}",
        f"- {tr.localized_badge(pasture.coverage_badge, lang)}",
        f"- {tr.localized_badge(orchard.coverage_badge, lang)}",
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
        "",
        tr.t(lang, "report_pillar2"),
    ]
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


# ---------------------------------------------------------------------------
# Header, data source, tabs
# ---------------------------------------------------------------------------
runtime_root: Path | None = None
runtime_growers: list[dict[str, Any]] = []
try:
    runtime_root = ra.resolve_pipeline_root()
    runtime_growers = ra.discover_growers(runtime_root)
except Exception:  # pragma: no cover - environment dependent
    runtime_root = None

head_left, head_right = st.columns([0.62, 0.38], vertical_alignment="center")
with head_left:
    st.title(tr.t(st.session_state.get("ui_language", "en"), "app_title"))
    st.caption(tr.t(st.session_state.get("ui_language", "en"), "app_subtitle"))
with head_right:
    lang_choice = st.segmented_control(
        tr.t(st.session_state.get("ui_language", "en"), "language"),
        options=["en", "es"],
        format_func=lambda code: tr.LANGUAGE_LABELS[code],
        default="en",
        key="ui_language",
    )
    lang = lang_choice or "en"
    source = st.radio(
        tr.t(lang, "data_source"),
        options=["fixtures", "runtime"],
        format_func=lambda key: tr.t(lang, "source_fixtures" if key == "fixtures" else "source_runtime"),
        horizontal=True,
        index=1 if runtime_growers else 0,
        help=tr.t(lang, "source_help"),
    )

runtime_bundle: Any | None = None
final_project_bundle: Any | None = None
if source == "runtime":
    pipeline_root = runtime_root
    growers = runtime_growers
    if pipeline_root is None or not growers:
        st.error(tr.t(lang, "err_runtime_unavailable"))
        st.stop()
    if not growers:
        st.error(tr.t(lang, "err_no_growers", root=pipeline_root))
        st.stop()
    options = ["__all__"] + [grower["grower_slug"] for grower in growers]
    default_index = options.index("il-grower") if "il-grower" in options else 0
    grower_choice = st.selectbox(
        tr.t(lang, "grower_farm"),
        options,
        index=default_index,
        format_func=lambda slug: tr.t(lang, "grower_all") if slug == "__all__" else slug,
    )
    slugs = tuple(g["grower_slug"] for g in growers) if grower_choice == "__all__" else (grower_choice,)
    try:
        suite = load_runtime_suite(str(pipeline_root), slugs)
    except Exception as exc:  # pragma: no cover - data dependent
        st.error(tr.t(lang, "err_load_suite", slugs=", ".join(slugs), exc=exc))
        st.stop()
    runtime_bundle = suite.bundle
    final_project_bundle = load_final_project_bundle(slugs)
    trial_bundle, roi = suite.trial, suite.roi
    pasture, thermal, orchard = suite.pasture, suite.thermal, suite.orchard
    cov = runtime_bundle.coverage
    quality = [
        tr.t(lang, "quality_scene", a=runtime_bundle.cloud_stats["accepted_scenes"], t=runtime_bundle.cloud_stats["total_scenes"]),
        tr.t(lang, "quality_soil", c=cov["soil"].covered_units, t=cov["soil"].total_units),
        tr.t(lang, "quality_ndvi", c=cov["vegetation"].covered_units, t=cov["vegetation"].total_units),
        tr.t(lang, "quality_dem", c=cov["dem"].covered_units, t=cov["dem"].total_units),
        tr.t(lang, "quality_proxies"),
        tr.t(lang, "quality_basemap"),
    ]
    st.caption(
        tr.t(lang, "runtime_caption", name=runtime_bundle.display_name, state=runtime_bundle.state)
        + " · ".join(quality)
    )
else:
    data_dir = FIXTURES
    try:
        trial_bundle, roi = load_trial(str(data_dir))
        pasture = load_pasture(str(data_dir))
        orchard = load_orchard(str(data_dir))
        thermal = load_thermal(str(data_dir))
    except FileNotFoundError as exc:
        st.error(tr.t(lang, "err_fixtures", root=data_dir, exc=exc))
        st.stop()
    quality = [
        tr.t(lang, "quality_cloud_gate"),
        tr.t(lang, "quality_crs"),
        tr.t(lang, "quality_trial", c=trial_bundle.coverage_badge.covered_units, t=trial_bundle.coverage_badge.total_units),
        tr.t(lang, "quality_pasture", c=pasture.coverage_badge.covered_units, t=pasture.coverage_badge.total_units),
        tr.t(lang, "quality_orchard", c=orchard.coverage_badge.covered_units, t=orchard.coverage_badge.total_units),
    ]
    if thermal is not None:
        quality.append(tr.t(lang, "quality_lst", c=thermal.badges["lst"].covered_units, t=thermal.badges["lst"].total_units))
    st.caption(tr.t(lang, "fixtures_prefix") + " · ".join(quality) + " · " + tr.t(lang, "quality_basemap"))

tabs = st.tabs(
    [
        tr.t(lang, "tab_overview"),
        tr.t(lang, "tab_storylines"),
        tr.t(lang, "tab_bioinput"),
        tr.t(lang, "tab_pasture"),
        tr.t(lang, "tab_orchard"),
        tr.t(lang, "tab_drone"),
        tr.t(lang, "tab_report"),
    ]
)

with tabs[0]:
    view_overview(
        trial_bundle, roi, pasture, thermal, orchard,
        lang=lang, runtime_bundle=runtime_bundle, final_project=final_project_bundle,
    )
    if runtime_bundle is not None:
        st.caption(tr.t(lang, "runtime_overview_note"))
with tabs[1]:
    view_storylines(final_project_bundle, runtime_bundle=runtime_bundle, lang=lang)
with tabs[2]:
    view_bioinput(trial_bundle, roi, runtime=runtime_bundle is not None, lang=lang, runtime_bundle=runtime_bundle)
with tabs[3]:
    view_pasture(pasture, thermal, lang=lang)
with tabs[4]:
    view_orchard(orchard, lang=lang)
with tabs[5]:
    view_drone(runtime_bundle, lang=lang)
with tabs[6]:
    view_report(
        trial_bundle, roi, pasture, orchard, thermal,
        lang=lang, runtime_bundle=runtime_bundle, final_project=final_project_bundle,
    )
    if runtime_bundle is not None:
        st.caption(tr.t(lang, "runtime_report_note"))
