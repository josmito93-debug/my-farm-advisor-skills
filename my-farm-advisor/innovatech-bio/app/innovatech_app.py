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
from core import runtime_adapter as ra  # noqa: E402
from core import map_helpers as mh  # noqa: E402
import thermal_comfort as thm  # noqa: E402
import vrt_prescription as vp  # noqa: E402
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


def callout(tone: str, text: str) -> None:
    """Native Streamlit callout. tone: success | info | warning | error."""
    renderer = {
        "success": st.success,
        "info": st.info,
        "warning": st.warning,
        "error": st.error,
    }.get(tone, st.info)
    renderer(f"**Today's field decision.** {text}")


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
    kwargs: dict[str, Any] = {"use_container_width": True, "hide_index": True}
    if height is not None:
        kwargs["height"] = height
    st.dataframe(df, **kwargs)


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
) -> Any:
    data = gdf.copy()
    cents = centroids_4326(data)
    data["_lat"] = cents.y.to_numpy()
    data["_lon"] = cents.x.to_numpy()
    key = _location_key(data)
    view = mh.fit_map_view(data)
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
def view_overview(trial: Any, roi: Any, pasture: Any, thermal: Any, orchard: Any) -> None:
    coolest = thermal.paddocks.sort_values("thermal_comfort_score", ascending=False).iloc[0] if thermal is not None else None
    alerts = orchard.alerts_df
    critical = int((alerts["severity"] == "CRITICAL").sum()) if not alerts.empty else 0

    metric_row(
        [
            {"label": "Synthetic NPK saved", "value": f"{roi.synthetic_npk_offset_pct:.1f}%", "delta": f"{roi.synthetic_npk_offset_kg_ha:.0f} kg/ha less", "help": "Fertilizante sintético ahorrado"},
            {"label": "Bio net margin", "value": f"${roi.net_margin_delta_usd_ha:,.0f}/ha", "delta": f"ROI {roi.bio_input_roi_pct:.0f}%", "help": "Margen neto del bioinsumo"},
            {
                "label": "Coolest paddock",
                "value": str(coolest["paddock_id"]) if coolest is not None else "n/a",
                "delta": f"{coolest['cooling_advantage_c']:+.1f} °C vs ranch" if coolest is not None else None,
                "help": "Potrero más fresco",
            },
            {"label": "Orchard alerts", "value": str(len(alerts)), "delta": f"{critical} critical" if critical else "no critical", "help": "Alertas del huerto"},
        ]
    )

    if thermal is not None and thermal.heat_wave and not thermal.refuges.empty:
        top = thermal.refuges.iloc[0]
        tone = "error" if thermal.peak_level == "SEVERE_STRESS" else "warning"
        callout(
            tone,
            f"Heat wave building to THI {thermal.peak_thi:.0f}. Move the herd into "
            f"**{top['paddock_id']}** ({top['thermal_comfort_score']:.0f}/100, "
            f"{top['cooling_advantage_c']:+.1f} °C cooler) before the first THI ≥ 72 day.",
        )
    elif thermal is not None:
        callout("info", "No heat wave in the 7-day forecast. Keep the normal rotation and re-check the THI strip tomorrow.")
    else:
        callout("warning", "Thermal layer not found for this data source. Add pasture_heat_forecast_sample.csv to enable heat-refuge guidance.")

    section("Coolest paddocks right now", "65% map · 35% ranking")
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        if thermal is not None:
            fig = polygon_map(
                thermal.paddocks,
                "thermal_comfort_score",
                "Thermal comfort (0–100)",
                colorscale="RdYlGn",
                hover_data=hover_spec(thermal.paddocks, {"thermal_comfort_score": ":.1f", "shade_pct": ":.0f", "latest_ndmi": ":.2f"}),
            )
            if fig is not None:
                chart(fig)
    with rank_col:
        if thermal is not None:
            top = thermal.paddocks.sort_values("thermal_comfort_score", ascending=False).head(5)
            chart(ranked_bar(top, "paddock_id", "thermal_comfort_score", "Top coolest", suffix="/100", colorscale="RdYlGn"))

    with st.expander("Coverage & data quality audit"):
        coverage = pd.DataFrame(
            [
                {"Pillar": "Biofertilizer Trial & ROI", "Coverage": trial.coverage_badge.format_badge()},
                {"Pillar": "Pasture & Livestock", "Coverage": pasture.coverage_badge.format_badge()},
                {"Pillar": "Herd thermal comfort", "Coverage": thermal.badges["score"].format_badge() if thermal else "unavailable"},
                {"Pillar": "Tree & Orchard", "Coverage": orchard.coverage_badge.format_badge()},
                {"Pillar": "Drone & VRT", "Coverage": "[DEMO] Synthetic rasters · real flight data required"},
            ]
        )
        show_table(coverage)
        st.caption("Optical metrics only use scenes with ≥95% cloud-free pixels; partial coverage is never extrapolated.")


def view_bioinput(bundle: Any, roi: Any, runtime: bool = False) -> None:
    st.caption(bundle.coverage_badge.format_badge())
    if runtime:
        st.caption(
            "Runtime mode: fields are paired within the same crop into deterministic treated/control cohorts. "
            "Yield is a CDL + NDVI baseline proxy; this is an observational comparison, not a randomized trial."
        )
    with st.expander("Adjust economics (optional)"):
        c1, c2 = st.columns(2)
        bio_cost = c1.number_input("Bio-input cost (USD/ha)", min_value=0.0, value=float(roi.bio_input_cost_usd_ha), step=1.0)
        crop_price = c2.number_input("Crop price override (USD/ton, 0 = protocol)", min_value=0.0, value=0.0, step=5.0)
    roi = rc.evaluate_trial_roi(
        bundle,
        override_bio_cost_usd_ha=bio_cost,
        override_crop_price_usd_ton=crop_price if crop_price > 0 else None,
    )

    metric_row(
        [
            {"label": "Synthetic NPK saved", "value": f"{roi.synthetic_npk_offset_pct:.1f}%", "delta": f"{roi.synthetic_npk_offset_kg_ha:.0f} kg/ha", "help": "Fertilizante sintético ahorrado"},
            {"label": "Fertilizer savings", "value": f"${roi.fertilizer_cost_savings_usd_ha:,.0f}/ha", "delta": "input cost avoided", "help": "Ahorro en fertilizante"},
            {"label": "Yield lift", "value": f"{roi.mean_yield_delta_pct:.1f}%", "delta": f"{roi.mean_yield_delta_ton_ha:+.2f} t/ha", "help": "Aumento de rendimiento"},
            {"label": "Net margin", "value": f"${roi.net_margin_delta_usd_ha:,.0f}/ha", "delta": f"ROI {roi.bio_input_roi_pct:.0f}%", "help": "Margen neto por hectárea"},
        ]
    )

    best = roi.replicate_economics.sort_values("net_margin_delta_usd_ha", ascending=False).iloc[0]
    if roi.net_margin_delta_usd_ha >= 0:
        callout(
            "success",
            f"The protocol pays back on the paired baseline. Strongest cohort: **{best['crop']}** at "
            f"**+${best['net_margin_delta_usd_ha']:,.0f}/ha** (NPK −{roi.synthetic_npk_offset_pct:.1f}%, "
            f"yield {best['delta_yield_pct']:+.1f}%). Stress resilience: "
            f"{roi.stress_resilience_rating.replace('_', ' ').lower()}.",
        )
    else:
        callout(
            "warning",
            f"Input savings do not yet offset the yield gap in this window (net "
            f"**${roi.net_margin_delta_usd_ha:,.0f}/ha**, yield {roi.mean_yield_delta_pct:+.1f}%). "
            f"Keep NPK −{roi.synthetic_npk_offset_pct:.1f}% as a scenario, confirm with a replicated strip trial "
            "before scaling the protocol.",
        )

    section("Trial zones", "65% map · 35% net margin ranking")
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        fig = polygon_map(
            bundle.zones_gdf,
            "yield_ton_ha",
            "Trial yield (t/ha)",
            colorscale="YlOrRd",
            hover_data=hover_spec(bundle.zones_gdf, {"yield_ton_ha": ":.2f", "treatment": True, "crop": True, "replicate": True}),
        )
        if fig is not None:
            chart(fig)
        else:
            st.info("No spatial boundaries matched the trial zones.")
    with rank_col:
        chart(ranked_bar(roi.replicate_economics, "treated_zone_id", "net_margin_delta_usd_ha", "Net margin by replicate", suffix=" USD/ha", colorscale="RdYlGn"))

    with st.expander("Replicate economics audit"):
        show_table(roi.replicate_economics)
    with st.expander("Zone AUC & yield detail"):
        show_table(bundle.zones_df)
    with st.expander("Rejected optical scenes (≥95% cloud gate)"):
        if bundle.scenes_rejected.empty:
            st.success("No scenes rejected.")
        else:
            show_table(bundle.scenes_rejected)
    with st.expander("Downloads"):
        st.download_button("Trial metrics (CSV)", bundle.zones_df.to_csv(index=False).encode(), "innovatech_bio_trial_metrics.csv", "text/csv")
        st.download_button("ROI summary (JSON)", json.dumps(roi.to_dict(), indent=2).encode(), "innovatech_bio_roi_summary.json", "application/json")


def view_pasture(pasture: Any, thermal: Any | None) -> None:
    summary = pasture.paddocks_summary
    if summary.empty:
        st.warning(
            "No paddock has cloud-free forage scenes. Weather-only thermal status is shown below; "
            "forage, biomass, and grazing metrics are unavailable for this grower."
        )

    st.caption(pasture.coverage_badge.format_badge())
    if thermal is not None:
        st.caption(" · ".join(badge.format_badge() for badge in thermal.badges.values()))
    ready = int((summary["rotation_status"] == "READY_FOR_ROTATION").sum()) if not summary.empty else 0
    over = int((summary["rotation_status"] == "OVERGRAZED").sum()) if not summary.empty else 0
    coolest = thermal.paddocks.sort_values("thermal_comfort_score", ascending=False).iloc[0] if thermal is not None else None

    metric_row(
        [
            {
                "label": "Herd heat stress",
                "value": thermal.current_level.replace("_", " ").title() if thermal else "n/a",
                "delta": f"THI {thermal.current_thi:.0f} now" if thermal else None,
                "help": "Estrés térmico del ganado",
            },
            {
                "label": "Coolest paddock",
                "value": str(coolest["paddock_id"]) if coolest is not None else "n/a",
                "delta": f"{coolest['cooling_advantage_c']:+.1f} °C" if coolest is not None else None,
                "help": "Potrero más fresco",
            },
            {"label": "Ready to graze", "value": f"{ready}/{len(summary)}", "delta": "rotation-ready", "help": "Listos para pastoreo"},
            {"label": "Overgrazed", "value": str(over), "delta": "rest required" if over else "none", "help": "Sobre-pastoreados"},
        ]
    )

    if thermal is not None and thermal.heat_wave and not thermal.refuges.empty:
        top = thermal.refuges.iloc[0]
        callout(
            "error" if thermal.peak_level == "SEVERE_STRESS" else "warning",
            f"Open **{top['paddock_id']}** first: comfort **{top['thermal_comfort_score']:.0f}/100**, "
            f"about **{top['cooling_advantage_c']:+.1f} °C** versus the ranch mean, "
            f"{top['grazeable_dm_kg_ha']:,.0f} kg DM/ha grazeable. Peak THI reaches {thermal.peak_thi:.0f} "
            f"({thermal.peak_level.replace('_', ' ').lower()}).",
        )
    elif thermal is not None:
        callout("info", "No THI ≥ 72 in the 7-day forecast. Follow the normal rest period and re-check the strip tomorrow.")

    section("Paddock canvas", "switch layer · 65% map · 35% ranking")
    layer_options = ["Thermal Comfort 0–100", "Tree Shade %", "Pasture Moisture NDMI", "Grazeable Biomass"]
    layer = st.segmented_control("Map layer", options=layer_options, default="Thermal Comfort 0–100")
    if thermal is None:
        layer = "Grazeable Biomass"
    layer = layer or "Thermal Comfort 0–100"

    field_specs = {
        "Thermal Comfort 0–100": ("thermal_comfort_score", "RdYlGn", "Comfort 0–100", "/100"),
        "Tree Shade %": ("shade_pct", "YlGn", "Tree shade %", "%"),
        "Pasture Moisture NDMI": ("latest_ndmi", "Blues", "NDMI moisture", ""),
        "Grazeable Biomass": ("grazeable_dm_kg_ha", "YlGn", "Grazeable DM", " kg/ha"),
    }
    value_col, scale, label, suffix = field_specs[layer]

    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        gdf = thermal.paddocks if thermal is not None else pasture.paddocks_gdf
        if value_col in gdf.columns:
            fig = polygon_map(
                gdf,
                value_col,
                label,
                colorscale=scale,
                hover_data=hover_spec(gdf, {value_col: ":.2f", "rotation_status": True, "treatment": True}),
            )
            if fig is not None:
                chart(fig)
        else:
            st.info(f"No {label} layer for this data source.")
    with rank_col:
        gdf = thermal.paddocks if thermal is not None else pasture.paddocks_gdf
        if value_col in gdf.columns:
            ranked = gdf.dropna(subset=[value_col]).sort_values(value_col, ascending=False).head(6)
            chart(ranked_bar(ranked, "paddock_id", value_col, f"Top {label}", suffix=suffix, colorscale=scale, decimals=0 if suffix in ("%", "/100") else 1))

    if thermal is not None:
        section("7-day heat stress forecast", "THI 72 / 79 / 89 thresholds")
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
            (thm.THI_COMFORT, "72 mild", "#F9A825"),
            (thm.THI_MODERATE, "79 moderate", "#EF6C00"),
            (thm.THI_SEVERE, "89 severe", "#C62828"),
        ):
            fig.add_hline(y=threshold, line_dash="dash", line_color=color, annotation_text=text)
        fig.update_layout(title="Daily peak THI", yaxis_title="THI", xaxis_title="")
        chart(fig, height=300)

    with st.expander("Paddock audit table"):
        show_table(summary)
    with st.expander("Inoculated vs. untreated (forage)"):
        show_table(pasture.treatment_comparison)
    if thermal is not None:
        with st.expander("Thermal audit table"):
            cols = ["paddock_id", "treatment", "shade_pct", "twi_p95", "lst_c", "latest_ndmi", "thermal_comfort_score", "cooling_advantage_c", "missing_layers", "rotation_status"]
            show_table(thermal.paddocks[[c for c in cols if c in thermal.paddocks.columns]])
        with st.expander("Inoculated vs. untreated (microclimate)"):
            show_table(thermal.treatment_comparison)
    with st.expander("Rejected optical scenes"):
        show_table(pasture.timeseries_rejected)
    with st.expander("Downloads"):
        st.download_button("Paddock summary (CSV)", summary.to_csv(index=False).encode(), "innovatech_bio_pasture_summary.csv", "text/csv")
        if thermal is not None:
            st.download_button(
                "Thermal comfort (CSV)",
                thermal.paddocks.drop(columns=["geometry"], errors="ignore").to_csv(index=False).encode(),
                "innovatech_bio_thermal_comfort.csv",
                "text/csv",
            )


def view_orchard(bundle: Any) -> None:
    st.caption(bundle.coverage_badge.format_badge())
    alerts = bundle.alerts_df
    critical = int((alerts["severity"] == "CRITICAL").sum()) if not alerts.empty else 0
    watch = int((alerts["severity"] == "WATCH").sum()) if not alerts.empty else 0
    lowest = alerts.sort_values("z_ndre").iloc[0] if not alerts.empty else None

    metric_row(
        [
            {"label": "Critical alerts", "value": str(critical), "delta": "scout < 48 h" if critical else "none", "help": "Alertas críticas"},
            {"label": "Watch alerts", "value": str(watch), "delta": "scout < 7 days" if watch else "none", "help": "En observación"},
            {"label": "Units monitored", "value": str(len(bundle.unit_diagnostics)), "delta": "blocks + crowns", "help": "Unidades monitoreadas"},
            {"label": "Lowest NDRE Z", "value": f"{lowest['z_ndre']:.1f}" if lowest is not None else "n/a", "delta": str(lowest["unit_id"]) if lowest is not None else None, "help": "Z de NDRE más bajo"},
        ]
    )

    if critical and lowest is not None:
        callout(
            "error",
            f"Scout **{lowest['unit_id']}** within 48 hours. NDRE is {lowest['z_ndre']:.1f} standard "
            f"deviations below its own baseline and NDWI is {lowest['ndwi']:.2f}; confirm the water/root driver, "
            "then apply a targeted soil consortium plus foliar biostimulant.",
        )
    elif watch:
        callout("warning", "Schedule preventive scouting this week for the WATCH units and plan a bio drench before symptoms escalate.")
    else:
        callout("success", "No early-warning alerts. Keep the current monitoring cadence.")

    section("Early-warning canvas", "65% map · 35% NDRE anomaly ranking")
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        if not alerts.empty:
            pins = gpd.GeoDataFrame(alerts, geometry=gpd.points_from_xy(alerts["lon"], alerts["lat"]), crs="EPSG:4326")
            fig = point_map(
                pins,
                "severity",
                "Georeferenced alert pins",
                color_map={"CRITICAL": "#C62828", "WATCH": "#F9A825", "LOW": "#1565C0"},
                hover_data={"z_ndre": ":.2f", "delta_ndre": ":.2f", "ndwi": ":.2f"},
            )
            chart(fig)
        else:
            st.success("No alerts in the current acquisition window.")
    with rank_col:
        if not bundle.unit_diagnostics.empty:
            diagnostics = bundle.unit_diagnostics.copy()
            chart(ranked_bar(diagnostics.sort_values("z_ndre").head(8), "unit_id", "z_ndre", "Lowest NDRE Z-score", suffix=" Z", colorscale="RdYlGn"))
    if not alerts.empty:
        section("Active alerts", "full audit below")
        show_table(
            alerts[["unit_id", "unit_type", "crop_variety", "severity", "primary_trigger", "z_ndre", "delta_ndre", "canopy_thinning_pct", "recommended_intervention"]]
        )

    with st.expander("Unit diagnostics (all units, including NONE)"):
        show_table(bundle.unit_diagnostics)
    with st.expander("Rejected optical scenes (≥95% cloud gate)"):
        show_table(bundle.rejected_timeseries)
    with st.expander("Downloads"):
        if not alerts.empty:
            st.download_button("Alerts (GeoJSON)", json.dumps(bundle.alerts_geojson(), indent=2).encode(), "innovatech_bio_orchard_alerts.geojson", "application/geo+json")
            st.download_button("Alerts (CSV)", alerts.to_csv(index=False).encode(), "innovatech_bio_orchard_alerts.csv", "text/csv")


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


def view_drone(runtime_bundle: Any | None = None) -> None:
    if runtime_bundle is not None:
        field_ids = sorted(runtime_bundle.fields["field_id"].tolist())
        field_id = st.selectbox("Field for VRT", field_ids)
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
            "Real DEM + real NDVI (latest accepted scene)"
            if real_dem and real_ndvi
            else "Partial layers: real field geometry with "
            + ("real DEM" if real_dem else "synthetic DEM")
            + " and "
            + ("real NDVI" if real_ndvi else "synthetic NDVI")
        )
        st.caption(f"Runtime field **{field_id}** · {layer_badge} · local UTM grid ({stack.crs}).")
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

    k = int(st.segmented_control("Zones (k)", options=[3, 4, 5], default=3) or 3)
    prescription = vp.build_vrt_prescription(stack, topo, k=k, export_formats=("csv",))
    zones = prescription.zones_gdf
    high_zone = zones.sort_values("rate_l_ha", ascending=False).iloc[0]

    metric_row(
        [
            {"label": "Stands detected", "value": f"{metrics['stand_count']}", "delta": "canopy objects", "help": "Estratos detectados"},
            {"label": "Canopy gap", "value": f"{metrics['gap_fraction_pct']:.0f}%", "delta": "field area", "help": "Brecha de dosel"},
            {"label": "Mean canopy height", "value": f"{metrics['mean_canopy_height_m']:.1f} m", "delta": "CHM = DSM − DTM", "help": "Altura media del dosel"},
            {"label": "Mean TWI", "value": f"{metrics['mean_twi']:.1f}", "delta": "wetness index", "help": "Índice de humedad topográfica"},
        ]
    )

    callout(
        "info",
        f"Apply the highest biological rate (**{high_zone['rate_l_ha']:.0f} L/ha**) to "
        f"**{high_zone['zone_id']}** ({high_zone['area_ha']:.2f} ha, vigor {high_zone['vigor_idx']:.2f}). "
        "Lower-vigor zones respond most; keep the maintenance rate on the healthiest zone.",
    )

    section("Drone canvas", "switch layer · 65% map · 35% zone ranking")
    layer = st.segmented_control(
        "Drone layer",
        options=["Canopy Height", "NDVI", "TWI", "Prescription Rate"],
        default="Canopy Height",
    ) or "Canopy Height"
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        if layer == "Prescription Rate":
            fig = polygon_map(
                zones,
                "rate_l_ha",
                "Prescription rate (L/ha)",
                colorscale="YlOrBr",
                hover_data={"rate_l_ha": ":.1f", "area_ha": ":.2f", "vigor_idx": ":.2f"},
            )
            if fig is not None:
                chart(fig)
        else:
            overlay = None
            if layer == "NDVI":
                if real_ndvi:
                    ndvi_bounds = mh.raster_bounds_4326(stack.crs, stack.transform, stack.shape)
                    overlay = mh.ndvi_image_layer(stack.arrays["ndvi"], ndvi_bounds, mask=stack.mask)
                    title = "NDVI · real accepted scene over Esri World Imagery"
                elif runtime_bundle is None:
                    ndvi_bounds = mh.raster_bounds_4326(stack.crs, stack.transform, stack.shape)
                    overlay = mh.ndvi_image_layer(stack.arrays["ndvi"], ndvi_bounds, mask=stack.mask)
                    title = "NDVI (synthetic demo) over Esri World Imagery"
                else:
                    title = "Field boundary over Esri World Imagery"
            else:
                title = f"{layer} · field boundary over Esri World Imagery"
            fig = field_context_map(field_gdf, overlay, title)
            chart(fig)
            if layer == "NDVI" and runtime_bundle is not None and not real_ndvi:
                st.caption(
                    "No ≥95% cloud-free NDVI scene is available for this field, so no raster is painted over the "
                    "imagery. The synthetic preview is in 'Raster preview (UTM, metres)' below."
                )
            elif layer in ("Canopy Height", "TWI"):
                st.caption(
                    f"{layer} has no real drone canopy raster, so the map shows the real field boundary over imagery. "
                    "See the derived/synthetic preview in 'Raster preview (UTM, metres)' below."
                )
    with rank_col:
        chart(ranked_bar(zones, "zone_id", "rate_l_ha", f"Zone bio-rate ranking (k={k})", suffix=" L/ha", colorscale="YlOrBr", decimals=0))

    with st.expander("Raster preview (UTM, metres)"):
        arrays = {
            "Canopy Height": (topo.chm, "Greens", "Canopy height (m)"),
            "NDVI": (stack.arrays["ndvi"], "RdYlGn", "NDVI"),
            "TWI": (topo.twi, "Blues", "Topographic Wetness Index"),
        }
        preview_layer = layer if layer in arrays else "Canopy Height"
        array, scale, title = arrays[preview_layer]
        grid = np.asarray(array)
        rows, cols = grid.shape
        left, bottom, right, top = stack.bounds_utm
        fig = px.imshow(
            grid,
            color_continuous_scale=scale,
            origin="upper",
            x=np.linspace(left, right, cols),
            y=np.linspace(top, bottom, rows),
            title=f"{title} · local UTM grid",
        )
        fig.update_xaxes(title="UTM x (m)", tickformat=",.0f")
        fig.update_yaxes(title="UTM y (m)", tickformat=",.0f")
        chart(fig, height=360)
        if preview_layer == "NDVI":
            source_note = (
                "Real NDVI from the latest accepted (≥95% cloud-free) scene."
                if real_ndvi
                else "Synthetic NDVI preview — no accepted scene for this field."
            )
        elif preview_layer == "TWI":
            source_note = "TWI derived from the real DEM." if real_dem else "Synthetic TWI preview — no DEM for this field."
        else:
            source_note = "Synthetic CHM preview — no drone canopy layer in runtime data."
        st.caption(
            f"{source_note} Grid {rows} × {cols} px at {stack.resolution_m[0]:.2f} × {stack.resolution_m[1]:.2f} m."
        )

    with st.expander("Management zone audit"):
        show_table(zones.drop(columns=["geometry"], errors="ignore"))
    with st.expander("Topography & stand metrics"):
        show_table(pd.DataFrame([metrics]))
    with st.expander("Download VRT prescription (GPKG · SHP · ISO-XML)"):
        out_dir = Path(demo["workdir"]) / "exports"
        exported = vp.build_vrt_prescription(stack, topo, k=k, output_dir=out_dir, export_formats=("gpkg", "shp", "isoxml", "csv")).export_paths
        c1, c2, c3, c4 = st.columns(4)
        c1.download_button("GeoPackage", exported["gpkg"].read_bytes(), "innovatech_bio_vrt.gpkg", "application/geopackage+sqlite3")
        shp_buffer = io.BytesIO()
        with zipfile.ZipFile(shp_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for suffix in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
                part = exported["shp"].with_suffix(suffix)
                if part.exists():
                    zf.write(part, arcname=part.name)
        c2.download_button("Shapefile (zip)", shp_buffer.getvalue(), "innovatech_bio_vrt_shp.zip", "application/zip")
        c3.download_button("ISO-XML", exported["isoxml"].read_bytes(), "TASKDATA.XML", "application/xml")
        c4.download_button("Zone CSV", exported["csv"].read_bytes(), "innovatech_bio_vrt_zones.csv", "text/csv")
        st.caption("ISO-XML carries the task, product, and per-zone rates. Geometry is exchanged through the GeoPackage/Shapefile.")
    with st.expander("CRS & raster metadata"):
        st.json(
            {
                "analysis_crs": stack.crs,
                "storage_crs": "EPSG:4326",
                "pixel_size_m": [round(v, 3) for v in stack.resolution_m],
                "grid_shape": list(stack.shape),
                "valid_field_pixels": int(stack.mask.sum()),
                "basemap": mh.ESRI_ATTRIBUTION,
                "layer_sources": {
                    "dem": "real DEM" if real_dem else "synthetic",
                    "ndvi": "real accepted scene" if real_ndvi else "synthetic",
                    "chm": "synthetic (no drone CHM)",
                    "twi": "derived from real DEM" if real_dem else "synthetic",
                },
            }
        )


def view_report(trial: Any, roi: Any, pasture: Any, orchard: Any, thermal: Any | None) -> None:
    alerts = orchard.alerts_df
    critical = int((alerts["severity"] == "CRITICAL").sum()) if not alerts.empty else 0
    metric_row(
        [
            {"label": "Pillars covered", "value": "4/4", "delta": "trial · pasture · orchard · drone", "help": "Pilares cubiertos"},
            {"label": "Bio net margin", "value": f"${roi.net_margin_delta_usd_ha:,.0f}/ha", "delta": f"ROI {roi.bio_input_roi_pct:.0f}%", "help": "Margen neto"},
            {"label": "Peak herd THI", "value": f"{thermal.peak_thi:.0f}" if thermal else "n/a", "delta": thermal.peak_level.replace("_", " ").title() if thermal else "unavailable", "help": "THI máximo"},
            {"label": "Critical orchard alerts", "value": str(critical), "delta": "scout now" if critical else "none", "help": "Alertas críticas"},
        ]
    )
    report = build_suite_report(trial, roi, pasture, orchard, thermal)
    st.download_button("Download grower report (Markdown)", report.encode(), "innovatech_bio_suite_report.md", "text/markdown")
    st.markdown(report)


# ---------------------------------------------------------------------------
# Suite report
# ---------------------------------------------------------------------------
def build_suite_report(trial_bundle: Any, roi: Any, pasture: Any, orchard: Any, thermal: Any | None = None) -> str:
    lines = [
        "# InnovaTech Bio · Precision Intelligence Report",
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
            lines.append(f"- {row['severity']} · {row['unit_id']} ({row['primary_trigger']}): {row['recommended_intervention']}")
    lines.extend(
        [
            "",
            "## Caveats",
            "- Optical metrics only use scenes with ≥95% cloud-free pixels.",
            "- Partial coverage is never extrapolated as a farm-wide average.",
            "- ROI/pasture/thermal/orchard models are screening diagnostics, not certifications.",
            "- Replace synthetic demo drone rasters with real flight data before operational use.",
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
    st.title("InnovaTech Bio — Precision Intelligence Suite")
    st.caption("Microbial biofertilizers · pastures · orchards · drone VRT")
with head_right:
    source = st.radio(
        "Data source",
        ["Sample Fixtures", "Runtime Data"],
        horizontal=True,
        index=1 if runtime_growers else 0,
        help="Runtime Data uses the real grower fields from DATA_PIPELINE_DATA_ROOT.",
    )

runtime_bundle: Any | None = None
if source == "Runtime Data":
    pipeline_root = runtime_root
    growers = runtime_growers
    if pipeline_root is None or not growers:
        st.error("Runtime data unavailable. Set DATA_PIPELINE_DATA_ROOT or switch to Sample Fixtures.")
        st.stop()
    if not growers:
        st.error(f"No growers with field boundaries found under {pipeline_root}.")
        st.stop()
    options = ["All Growers"] + [grower["grower_slug"] for grower in growers]
    default_index = options.index("il-grower") if "il-grower" in options else 0
    grower_choice = st.selectbox("Grower / Farm", options, index=default_index)
    slugs = tuple(g["grower_slug"] for g in growers) if grower_choice == "All Growers" else (grower_choice,)
    try:
        suite = load_runtime_suite(str(pipeline_root), slugs)
    except Exception as exc:  # pragma: no cover - data dependent
        st.error(f"Could not load runtime suite for {', '.join(slugs)}: {exc}")
        st.stop()
    runtime_bundle = suite.bundle
    trial_bundle, roi = suite.trial, suite.roi
    pasture, thermal, orchard = suite.pasture, suite.thermal, suite.orchard
    cov = runtime_bundle.coverage
    quality = [
        f"Cloud-free scenes {runtime_bundle.cloud_stats['accepted_scenes']}/{runtime_bundle.cloud_stats['total_scenes']}",
        f"Soil SSURGO {cov['soil'].covered_units}/{cov['soil'].total_units} fields",
        f"NDVI {cov['vegetation'].covered_units}/{cov['vegetation'].total_units} fields",
        f"DEM/TWI {cov['dem'].covered_units}/{cov['dem'].total_units} fields",
        "EVI/NDRE/NDMI are NDVI-derived proxies",
        "Basemap: Esri World Imagery",
    ]
    st.caption(
        f"Runtime: {runtime_bundle.display_name} ({runtime_bundle.state}) · "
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
        st.error(f"Could not load fixture data from {data_dir}: {exc}")
        st.stop()
    quality = [
        "≥95% cloud-free optical gate",
        "EPSG:4326 storage · local UTM metrics",
        f"Trial {trial_bundle.coverage_badge.covered_units}/{trial_bundle.coverage_badge.total_units}",
        f"Pasture {pasture.coverage_badge.covered_units}/{pasture.coverage_badge.total_units}",
        f"Orchard {orchard.coverage_badge.covered_units}/{orchard.coverage_badge.total_units}",
    ]
    if thermal is not None:
        quality.append(f"LST {thermal.badges['lst'].covered_units}/{thermal.badges['lst'].total_units}")
    st.caption("Sample fixtures · " + " · ".join(quality) + " · Basemap: Esri World Imagery")

tabs = st.tabs(["Overview", "Bio-Input ROI", "Pasture & Livestock", "Orchard Alerts", "Drone & VRT", "Suite Report"])

with tabs[0]:
    view_overview(trial_bundle, roi, pasture, thermal, orchard)
    if runtime_bundle is not None:
        st.caption(
            "Runtime mode: treated/control labels are deterministic cohorts within the same crop. "
            "Yield is a CDL + NDVI baseline proxy; the pairing is observational, not randomized."
        )
with tabs[1]:
    view_bioinput(trial_bundle, roi, runtime=runtime_bundle is not None)
with tabs[2]:
    view_pasture(pasture, thermal)
with tabs[3]:
    view_orchard(orchard)
with tabs[4]:
    view_drone(runtime_bundle)
with tabs[5]:
    view_report(trial_bundle, roi, pasture, orchard, thermal)
    if runtime_bundle is not None:
        st.caption("Runtime report: coverage badges above reflect real field counts; optical indices are NDVI-derived proxies.")
