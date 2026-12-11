#!/usr/bin/env python3
"""InnovaTech Bio unified digital intelligence dashboard.

A dark-slate AgriTech workspace with four operational pillars:
biofertilizer trial ROI, pasture/livestock (including herd thermal comfort),
orchard early warning, and drone VRT prescriptions.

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
import theme  # noqa: E402
import vrt_prescription as vp  # noqa: E402
import yield_eval as ye  # noqa: E402
from core import fixture_factory as ff  # noqa: E402
from core import quality_gates as qg  # noqa: E402


st.set_page_config(
    page_title="InnovaTech Bio · Precision Intelligence Suite",
    page_icon="🌱",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.markdown(theme.CSS, unsafe_allow_html=True)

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
# Map and chart helpers
# ---------------------------------------------------------------------------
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
    colorscale: Any | None = None,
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
    center = {"lat": float(data["_lat"].mean()), "lon": float(data["_lon"].mean())}
    kwargs: dict[str, Any] = dict(
        data_frame=data,
        geojson=geojson,
        locations=key,
        featureidkey=f"properties.{key}",
        hover_name=key,
        hover_data=hover_data,
        map_style="carto-darkmatter",
        center=center,
        zoom=13,
        opacity=0.82,
        height=height,
    )
    if color_column and color_map:
        fig = px.choropleth_map(color=color_column, color_discrete_map=color_map, **kwargs)
        theme.apply_layout(fig, height=height, show_legend=True)
    elif value:
        fig = px.choropleth_map(
            color=value,
            color_continuous_scale=colorscale or theme.COMFORT_SCALE,
            **kwargs,
        )
        theme.apply_layout(fig, height=height)
        fig.update_layout(coloraxis_colorbar=dict(thickness=9, len=0.68, outlinewidth=0, tickfont=dict(size=10)))
    else:
        fig = px.choropleth_map(color_discrete_sequence=[theme.PALETTE["emerald"]], **kwargs)
        theme.apply_layout(fig, height=height)
    fig.update_layout(title=title)
    return fig


def point_map(
    gdf: gpd.GeoDataFrame,
    color: str,
    title: str,
    color_map: dict[str, str] | None = None,
    color_scale: Any | None = None,
    hover_data: dict[str, Any] | None = None,
    size_col: str | None = None,
    height: int = 430,
) -> Any:
    data = gdf.copy()
    cents = centroids_4326(data)
    data["_lat"] = cents.y.to_numpy()
    data["_lon"] = cents.x.to_numpy()
    key = _location_key(data)
    kwargs: dict[str, Any] = dict(
        data_frame=data,
        lat="_lat",
        lon="_lon",
        color=color,
        hover_name=key,
        hover_data=hover_data,
        map_style="carto-darkmatter",
        zoom=13,
        height=height,
        size_max=26,
    )
    if size_col:
        kwargs["size"] = size_col
    if color_map:
        fig = px.scatter_map(color_discrete_map=color_map, **kwargs)
        theme.apply_layout(fig, height=height, show_legend=True)
    else:
        fig = px.scatter_map(color_continuous_scale=color_scale or theme.COMFORT_SCALE, **kwargs)
        theme.apply_layout(fig, height=height)
        fig.update_layout(coloraxis_colorbar=dict(thickness=9, len=0.68, outlinewidth=0, tickfont=dict(size=10)))
    fig.update_layout(title=title)
    return fig


def ranked_bar(
    df: pd.DataFrame,
    label_col: str,
    value_col: str,
    title: str,
    suffix: str = "",
    color_col: str | None = None,
    color_map: dict[str, str] | None = None,
    color_scale: Any | None = None,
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
    )
    if color_col and color_map:
        kwargs.update(color=color_col, color_discrete_map=color_map)
    elif color_scale is not None:
        kwargs.update(color=value_col, color_continuous_scale=color_scale)
    fig = px.bar(**kwargs)
    fig.update_traces(textposition="outside", cliponaxis=False, marker_line_width=0)
    fig.update_layout(
        title=title,
        xaxis_title="",
        yaxis_title="",
        bargap=0.38,
        xaxis=dict(showticklabels=False),
    )
    theme.apply_layout(fig, height=height, show_legend=bool(color_col and color_map))
    if color_scale is not None and not color_col:
        fig.update_layout(coloraxis_showscale=False)
    return fig


def chart(fig: Any) -> None:
    st.plotly_chart(fig, width="stretch")


def pill_html(badges: list[tuple[str, str]]) -> str:
    return " ".join(theme.pill(text, tone) for text, tone in badges)


def coverage_badges(*badges: qg.CoverageBadge, extra: list[tuple[str, str]] | None = None) -> str:
    items: list[tuple[str, str]] = list(extra or [])
    for badge in badges:
        items.append((badge.format_badge(), theme.coverage_tone(badge.status_level)))
    return pill_html(items)


# ---------------------------------------------------------------------------
# Pillar views
# ---------------------------------------------------------------------------
def view_overview(trial: Any, roi: Any, pasture: Any, thermal: Any, orchard: Any) -> None:
    coolest = thermal.paddocks.sort_values("thermal_comfort_score", ascending=False).iloc[0] if thermal is not None else None
    alerts = orchard.alerts_df
    critical = int((alerts["severity"] == "CRITICAL").sum()) if not alerts.empty else 0
    score = float(coolest["thermal_comfort_score"]) if coolest is not None else np.nan

    theme.render_kpis(
        [
            {
                "label": "Synthetic NPK saved",
                "value": f"{roi.synthetic_npk_offset_pct:.1f}%",
                "delta": f"{roi.synthetic_npk_offset_kg_ha:.0f} kg/ha less",
                "tone": "up",
                "spanish": "Fertilizante sintético ahorrado",
            },
            {
                "label": "Bio net margin",
                "value": f"${roi.net_margin_delta_usd_ha:,.0f}/ha",
                "delta": f"ROI {roi.bio_input_roi_pct:.0f}%",
                "tone": "up",
                "spanish": "Margen neto del bioinsumo",
            },
            {
                "label": "Coolest paddock",
                "value": str(coolest["paddock_id"]) if coolest is not None else "n/a",
                "delta": f"{coolest['cooling_advantage_c']:+.1f} °C vs ranch" if coolest is not None else None,
                "tone": "neutral",
                "hint": f"Comfort {score:.0f}/100" if thermal is not None else "Thermal data unavailable",
                "spanish": "Potrero más fresco",
            },
            {
                "label": "Orchard alerts",
                "value": str(len(alerts)),
                "delta": f"{critical} critical" if critical else "no critical",
                "tone": "down" if critical else "neutral",
                "spanish": "Alertas del huerto",
            },
        ]
    )

    if thermal is not None:
        if thermal.heat_wave and not thermal.refuges.empty:
            top = thermal.refuges.iloc[0]
            tone = "critical" if thermal.peak_level == "SEVERE_STRESS" else "watch"
            st.markdown(
                theme.banner(
                    "Today's field decision",
                    f"Heat wave building to THI {thermal.peak_thi:.0f}. Move the herd into "
                    f"<strong>{top['paddock_id']}</strong> ({top['thermal_comfort_score']:.0f}/100, "
                    f"{top['cooling_advantage_c']:+.1f} °C cooler) before the first THI ≥ 72 day.",
                    "Ola de calor: mueva el ganado al potrero más fresco antes del primer día con THI ≥ 72.",
                    tone=tone,
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                theme.banner(
                    "Today's field decision",
                    "No heat wave in the 7-day forecast. Keep the normal rotation and re-check the THI strip tomorrow.",
                    "Sin ola de calor en 7 días. Mantenga la rotación normal.",
                    tone="info",
                ),
                unsafe_allow_html=True,
            )
    else:
        st.markdown(
            theme.banner(
                "Today's field decision",
                "Thermal layer not found for this data source. Add pasture_heat_forecast_sample.csv to enable heat-refuge guidance.",
                "Capa térmica no disponible para esta fuente de datos.",
                tone="watch",
            ),
            unsafe_allow_html=True,
        )

    st.markdown(theme.section("Coolest paddocks right now", "65% map · 35% ranking"), unsafe_allow_html=True)
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        if thermal is not None:
            fig = polygon_map(
                thermal.paddocks,
                "thermal_comfort_score",
                "Thermal comfort (0–100) · cyan = cooler",
                colorscale=theme.COMFORT_SCALE,
                hover_data={"thermal_comfort_score": ":.1f", "shade_pct": ":.0f", "latest_ndmi": ":.2f"},
            )
            if fig is not None:
                chart(fig)
    with rank_col:
        if thermal is not None:
            top = thermal.paddocks.sort_values("thermal_comfort_score", ascending=False).head(5)
            chart(ranked_bar(top, "paddock_id", "thermal_comfort_score", "Top coolest", suffix="/100", color_scale=theme.COMFORT_SCALE))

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
        st.dataframe(coverage, hide_index=True)
        st.caption("Optical metrics only use scenes with ≥95% cloud-free pixels; partial coverage is never extrapolated.")


def view_bioinput(data_dir: Path) -> None:
    try:
        bundle, roi = load_trial(str(data_dir))
    except FileNotFoundError as exc:
        st.error(f"Trial data not found: {exc}")
        return

    with st.expander("Adjust economics (optional)"):
        c1, c2 = st.columns(2)
        bio_cost = c1.number_input("Bio-input cost (USD/ha)", min_value=0.0, value=float(roi.bio_input_cost_usd_ha), step=1.0)
        crop_price = c2.number_input("Crop price override (USD/ton, 0 = protocol)", min_value=0.0, value=0.0, step=5.0)
    roi = rc.evaluate_trial_roi(
        bundle,
        override_bio_cost_usd_ha=bio_cost,
        override_crop_price_usd_ton=crop_price if crop_price > 0 else None,
    )

    theme.render_kpis(
        [
            {"label": "Synthetic NPK saved", "value": f"{roi.synthetic_npk_offset_pct:.1f}%", "delta": f"{roi.synthetic_npk_offset_kg_ha:.0f} kg/ha", "tone": "up", "spanish": "Fertilizante sintético ahorrado"},
            {"label": "Fertilizer savings", "value": f"${roi.fertilizer_cost_savings_usd_ha:,.0f}/ha", "delta": "input cost avoided", "tone": "up", "spanish": "Ahorro en fertilizante"},
            {"label": "Yield lift", "value": f"{roi.mean_yield_delta_pct:.1f}%", "delta": f"{roi.mean_yield_delta_ton_ha:+.2f} t/ha", "tone": "up", "spanish": "Aumento de rendimiento"},
            {"label": "Net margin", "value": f"${roi.net_margin_delta_usd_ha:,.0f}/ha", "delta": f"ROI {roi.bio_input_roi_pct:.0f}%", "tone": "up", "spanish": "Margen neto por hectárea"},
        ]
    )

    best = roi.replicate_economics.sort_values("net_margin_delta_usd_ha", ascending=False).iloc[0]
    st.markdown(
        theme.banner(
            "Today's field decision",
            f"Keep the InnovaTech Bio protocol: every matched replicate pays back. The strongest response is "
            f"<strong>{best['crop']}</strong> at <strong>+${best['net_margin_delta_usd_ha']:,.0f}/ha</strong> "
            f"(NPK −{roi.synthetic_npk_offset_pct:.1f}%, yield +{best['delta_yield_pct']:.1f}%). "
            f"Stress resilience: {roi.stress_resilience_rating.replace('_', ' ').lower()}.",
            "Mantenga el protocolo: cada repetición genera margen positivo.",
            tone="cool",
        ),
        unsafe_allow_html=True,
    )

    st.markdown(theme.section("Trial zones", "65% map · 35% net margin ranking"), unsafe_allow_html=True)
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        fig = polygon_map(
            bundle.zones_gdf,
            "yield_ton_ha",
            "Trial yield (t/ha)",
            colorscale=theme.YIELD_SCALE,
            hover_data={"yield_ton_ha": ":.2f", "treatment": True, "crop": True, "replicate": True},
        )
        if fig is not None:
            chart(fig)
        else:
            st.info("No spatial boundaries matched the trial zones.")
    with rank_col:
        chart(ranked_bar(roi.replicate_economics, "treated_zone_id", "net_margin_delta_usd_ha", "Net margin by replicate", suffix=" USD/ha", color_scale=theme.COMFORT_SCALE))

    with st.expander("Replicate economics audit"):
        st.dataframe(roi.replicate_economics, hide_index=True)
    with st.expander("Zone AUC & yield detail"):
        st.dataframe(bundle.zones_df, hide_index=True)
    with st.expander("Rejected optical scenes (≥95% cloud gate)"):
        st.dataframe(bundle.scenes_rejected, hide_index=True) if not bundle.scenes_rejected.empty else st.success("No scenes rejected.")
    with st.expander("Downloads"):
        st.download_button("Trial metrics (CSV)", bundle.zones_df.to_csv(index=False).encode(), "innovatech_bio_trial_metrics.csv", "text/csv")
        st.download_button("ROI summary (JSON)", json.dumps(roi.to_dict(), indent=2).encode(), "innovatech_bio_roi_summary.json", "application/json")


def view_pasture(data_dir: Path, pasture: Any, thermal: Any | None) -> None:
    summary = pasture.paddocks_summary
    if summary.empty:
        st.warning("No paddocks passed the scene gate.")
        return

    ready = int((summary["rotation_status"] == "READY_FOR_ROTATION").sum())
    over = int((summary["rotation_status"] == "OVERGRAZED").sum())
    coolest = thermal.paddocks.sort_values("thermal_comfort_score", ascending=False).iloc[0] if thermal is not None else None

    theme.render_kpis(
        [
            {
                "label": "Herd heat stress",
                "value": thermal.current_level.replace("_", " ").title() if thermal else "n/a",
                "delta": f"THI {thermal.current_thi:.0f} now" if thermal else None,
                "tone": "down" if thermal and thermal.current_level in ("MODERATE_STRESS", "SEVERE_STRESS") else "neutral",
                "hint": f"peak {thermal.peak_thi:.0f} in 7 days" if thermal else "",
                "spanish": "Estrés térmico del ganado",
            },
            {
                "label": "Coolest paddock",
                "value": str(coolest["paddock_id"]) if coolest is not None else "n/a",
                "delta": f"{coolest['cooling_advantage_c']:+.1f} °C" if coolest is not None else None,
                "tone": "up",
                "hint": f"{coolest['thermal_comfort_score']:.0f}/100 comfort" if coolest is not None else "",
                "spanish": "Potrero más fresco",
            },
            {"label": "Ready to graze", "value": f"{ready}/{len(summary)}", "delta": "rotation-ready", "tone": "up", "spanish": "Listos para pastoreo"},
            {"label": "Overgrazed", "value": str(over), "delta": "rest required" if over else "none", "tone": "down" if over else "neutral", "spanish": "Sobre-pastoreados"},
        ]
    )

    if thermal is not None and thermal.heat_wave and not thermal.refuges.empty:
        top = thermal.refuges.iloc[0]
        st.markdown(
            theme.banner(
                "Today's field decision",
                f"Open <strong>{top['paddock_id']}</strong> first: comfort <strong>{top['thermal_comfort_score']:.0f}/100</strong>, "
                f"about <strong>{top['cooling_advantage_c']:+.1f} °C</strong> versus the ranch mean, "
                f"{top['grazeable_dm_kg_ha']:,.0f} kg DM/ha grazeable. Peak THI reaches {thermal.peak_thi:.0f} "
                f"({thermal.peak_level.replace('_', ' ').lower()}).",
                "Abra primero el potrero más fresco; el pico de THI llega en los próximos días.",
                tone="critical" if thermal.peak_level == "SEVERE_STRESS" else "watch",
            ),
            unsafe_allow_html=True,
        )
    elif thermal is not None:
        st.markdown(
            theme.banner(
                "Today's field decision",
                "No THI ≥ 72 in the 7-day forecast. Follow the normal rest period and re-check the strip tomorrow.",
                "Sin estrés térmico previsto; mantenga el descanso normal.",
                tone="info",
            ),
            unsafe_allow_html=True,
        )

    st.markdown(theme.section("Paddock canvas", "switch layer · 65% map · 35% ranking"), unsafe_allow_html=True)
    layer = st.segmented_control(
        "Map layer",
        options=["Thermal Comfort 0–100", "Tree Shade %", "Pasture Moisture NDMI", "Grazeable Biomass"],
        default="Thermal Comfort 0–100",
        label_visibility="collapsed",
    )
    if thermal is None:
        layer = "Grazeable Biomass"

    field_specs = {
        "Thermal Comfort 0–100": ("thermal_comfort_score", theme.COMFORT_SCALE, "Comfort 0–100", "/100"),
        "Tree Shade %": ("shade_pct", theme.SHADE_SCALE, "Tree shade %", "%"),
        "Pasture Moisture NDMI": ("latest_ndmi", theme.MOISTURE_SCALE, "NDMI moisture", ""),
        "Grazeable Biomass": ("grazeable_dm_kg_ha", theme.BIOMASS_SCALE, "Grazeable DM", " kg/ha"),
    }
    value_col, scale, label, suffix = field_specs[layer]

    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        gdf = thermal.paddocks if thermal is not None else pasture.paddocks_gdf
        if value_col in gdf.columns:
            fig = polygon_map(
                gdf,
                value_col,
                f"{label} · cyan/emerald = cooler",
                colorscale=scale,
                hover_data={value_col: ":.2f", "rotation_status": True, "treatment": True},
            )
            if fig is not None:
                chart(fig)
        else:
            st.info(f"No {label} layer for this data source.")
    with rank_col:
        if value_col in (thermal.paddocks.columns if thermal is not None else pasture.paddocks_gdf.columns):
            gdf = thermal.paddocks if thermal is not None else pasture.paddocks_gdf
            ranked = gdf.dropna(subset=[value_col]).sort_values(value_col, ascending=False).head(6)
            chart(ranked_bar(ranked, "paddock_id", value_col, f"Top {label}", suffix=suffix, color_scale=scale, decimals=0 if suffix in ("%", "/100") else 1))

    if thermal is not None:
        st.markdown(theme.section("7-day heat stress forecast", "THI 72 / 79 / 89 thresholds"), unsafe_allow_html=True)
        forecast = thermal.forecast.copy()
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=forecast["date"],
                y=forecast["thi"],
                mode="lines+markers",
                line=dict(color=theme.PALETTE["emerald"], width=3),
                marker=dict(
                    size=10,
                    color=[theme.SEVERITY_COLORS[level] for level in forecast["thi_level"]],
                    line=dict(color="#0B1117", width=1),
                ),
                hovertemplate="%{x}<br>THI %{y:.1f}<extra></extra>",
            )
        )
        for threshold, text, color in (
            (thm.THI_COMFORT, "72 mild", theme.PALETTE["amber"]),
            (thm.THI_MODERATE, "79 moderate", "#F97316"),
            (thm.THI_SEVERE, "89 severe", theme.PALETTE["coral"]),
        ):
            fig.add_hline(y=threshold, line_dash="dash", line_color=color, annotation_text=text, annotation_font_color=color)
        fig.update_layout(title="Daily peak THI", yaxis_title="THI", xaxis_title="")
        theme.apply_layout(fig, height=300)
        chart(fig)

    with st.expander("Paddock audit table"):
        st.dataframe(summary, hide_index=True)
    with st.expander("Inoculated vs. untreated (forage)"):
        st.dataframe(pasture.treatment_comparison, hide_index=True)
    if thermal is not None:
        with st.expander("Thermal audit table"):
            cols = ["paddock_id", "treatment", "shade_pct", "twi_p95", "lst_c", "latest_ndmi", "thermal_comfort_score", "cooling_advantage_c", "missing_layers", "rotation_status"]
            st.dataframe(thermal.paddocks[[c for c in cols if c in thermal.paddocks.columns]], hide_index=True)
        with st.expander("Inoculated vs. untreated (microclimate)"):
            st.dataframe(thermal.treatment_comparison, hide_index=True)
    with st.expander("Rejected optical scenes"):
        st.dataframe(pasture.timeseries_rejected, hide_index=True)
    with st.expander("Downloads"):
        st.download_button("Paddock summary (CSV)", summary.to_csv(index=False).encode(), "innovatech_bio_pasture_summary.csv", "text/csv")
        if thermal is not None:
            st.download_button("Thermal comfort (CSV)", thermal.paddocks.drop(columns=["geometry"], errors="ignore").to_csv(index=False).encode(), "innovatech_bio_thermal_comfort.csv", "text/csv")


def view_orchard(data_dir: Path) -> None:
    try:
        bundle = load_orchard(str(data_dir))
    except FileNotFoundError as exc:
        st.error(f"Orchard data not found: {exc}")
        return

    alerts = bundle.alerts_df
    critical = int((alerts["severity"] == "CRITICAL").sum()) if not alerts.empty else 0
    watch = int((alerts["severity"] == "WATCH").sum()) if not alerts.empty else 0
    lowest = alerts.sort_values("z_ndre").iloc[0] if not alerts.empty else None

    theme.render_kpis(
        [
            {"label": "Critical alerts", "value": str(critical), "delta": "scout < 48 h" if critical else "none", "tone": "down" if critical else "neutral", "spanish": "Alertas críticas"},
            {"label": "Watch alerts", "value": str(watch), "delta": "scout < 7 days" if watch else "none", "tone": "neutral", "spanish": "En observación"},
            {"label": "Units monitored", "value": str(len(bundle.unit_diagnostics)), "delta": "blocks + crowns", "tone": "neutral", "spanish": "Unidades monitoreadas"},
            {"label": "Lowest NDRE Z", "value": f"{lowest['z_ndre']:.1f}" if lowest is not None else "n/a", "delta": str(lowest["unit_id"]) if lowest is not None else None, "tone": "down" if lowest is not None else "neutral", "spanish": "Z de NDRE más bajo"},
        ]
    )

    if critical and lowest is not None:
        st.markdown(
            theme.banner(
                "Today's field decision",
                f"Scout <strong>{lowest['unit_id']}</strong> within 48 hours. NDRE is {lowest['z_ndre']:.1f} standard "
                f"deviations below its own baseline and NDWI is {lowest['ndwi']:.2f}; confirm the water/root driver, "
                "then apply a targeted soil consortium plus foliar biostimulant.",
                "Inspeccione la unidad crítica en 48 horas y confirme la causa antes de intervenir.",
                tone="critical",
            ),
            unsafe_allow_html=True,
        )
    elif watch:
        st.markdown(
            theme.banner(
                "Today's field decision",
                "Schedule preventive scouting this week for the WATCH units and plan a bio drench before symptoms escalate.",
                "Programe inspección preventiva esta semana.",
                tone="watch",
            ),
            unsafe_allow_html=True,
        )
    else:
        st.markdown(theme.banner("Today's field decision", "No early-warning alerts. Keep the current monitoring cadence.", "Sin alertas tempranas.", tone="cool"), unsafe_allow_html=True)

    st.markdown(theme.section("Early-warning canvas", "65% map · 35% NDRE anomaly ranking"), unsafe_allow_html=True)
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        if not alerts.empty:
            pins = gpd.GeoDataFrame(alerts, geometry=gpd.points_from_xy(alerts["lon"], alerts["lat"]), crs="EPSG:4326")
            fig = point_map(
                pins,
                "severity",
                "Georeferenced alert pins",
                color_map=theme.SEVERITY_COLORS,
                hover_data={"z_ndre": ":.2f", "delta_ndre": ":.2f", "ndwi": ":.2f"},
            )
            chart(fig)
        else:
            st.success("No alerts in the current acquisition window.")
    with rank_col:
        if not bundle.unit_diagnostics.empty:
            diagnostics = bundle.unit_diagnostics.copy()
            chart(ranked_bar(diagnostics.sort_values("z_ndre").head(8), "unit_id", "z_ndre", "Lowest NDRE Z-score", suffix=" Z", color_scale=theme.COMFORT_SCALE))
    if not alerts.empty:
        st.markdown(theme.section("Active alerts", "click an expander for the full audit"), unsafe_allow_html=True)
        st.dataframe(
            alerts[["unit_id", "unit_type", "crop_variety", "severity", "primary_trigger", "z_ndre", "delta_ndre", "canopy_thinning_pct", "recommended_intervention"]],
            hide_index=True,
        )

    with st.expander("Unit diagnostics (all units, including NONE)"):
        st.dataframe(bundle.unit_diagnostics, hide_index=True)
    with st.expander("Rejected optical scenes (≥95% cloud gate)"):
        st.dataframe(bundle.rejected_timeseries, hide_index=True)
    with st.expander("Downloads"):
        if not alerts.empty:
            st.download_button("Alerts (GeoJSON)", json.dumps(bundle.alerts_geojson(), indent=2).encode(), "innovatech_bio_orchard_alerts.geojson", "application/geo+json")
            st.download_button("Alerts (CSV)", alerts.to_csv(index=False).encode(), "innovatech_bio_orchard_alerts.csv", "text/csv")


def view_drone() -> None:
    demo = load_drone_demo()
    stack = demo["stack"]
    topo = demo["topo"]
    metrics = topo.metrics

    k = st.segmented_control("Zones (k)", options=[3, 4, 5], default=3, label_visibility="collapsed")
    k = int(k or 3)
    prescription = vp.build_vrt_prescription(stack, topo, k=k, export_formats=("csv",))
    zones = prescription.zones_gdf
    high_zone = zones.sort_values("rate_l_ha", ascending=False).iloc[0]

    theme.render_kpis(
        [
            {"label": "Stands detected", "value": f"{metrics['stand_count']}", "delta": "canopy objects", "tone": "neutral", "spanish": "Estratos detectados"},
            {"label": "Canopy gap", "value": f"{metrics['gap_fraction_pct']:.0f}%", "delta": "field area", "tone": "down" if metrics["gap_fraction_pct"] > 30 else "up", "spanish": "Brecha de dosel"},
            {"label": "Mean canopy height", "value": f"{metrics['mean_canopy_height_m']:.1f} m", "delta": "CHM = DSM − DTM", "tone": "neutral", "spanish": "Altura media del dosel"},
            {"label": "Mean TWI", "value": f"{metrics['mean_twi']:.1f}", "delta": "wetness index", "tone": "neutral", "spanish": "Índice de humedad topográfica"},
        ]
    )

    st.markdown(
        theme.banner(
            "Today's field decision",
            f"Apply the highest biological rate (<strong>{high_zone['rate_l_ha']:.0f} L/ha</strong>) to "
            f"<strong>{high_zone['zone_id']}</strong> ({high_zone['area_ha']:.2f} ha, vigor {high_zone['vigor_idx']:.2f}). "
            "Lower-vigor zones respond most; keep the maintenance rate on the healthiest zone.",
            "Aplique la dosis más alta en la zona de menor vigor; mantenga la dosis de mantenimiento en la mejor zona.",
            tone="info",
        ),
        unsafe_allow_html=True,
    )

    st.markdown(theme.section("Drone canvas", "switch layer · 65% map · 35% zone ranking"), unsafe_allow_html=True)
    layer = st.segmented_control(
        "Drone layer",
        options=["Canopy Height", "NDVI", "TWI", "Prescription Rate"],
        default="Canopy Height",
        label_visibility="collapsed",
    )
    map_col, rank_col = st.columns([0.65, 0.35])
    with map_col:
        if layer == "Prescription Rate":
            fig = polygon_map(
                zones,
                "rate_l_ha",
                "Prescription rate (L/ha)",
                colorscale=theme.RATE_SCALE,
                hover_data={"rate_l_ha": ":.1f", "area_ha": ":.2f", "vigor_idx": ":.2f"},
            )
            if fig is not None:
                chart(fig)
        else:
            arrays = {
                "Canopy Height": (topo.chm, theme.SHADE_SCALE, "Canopy height (m)"),
                "NDVI": (stack.arrays["ndvi"], theme.COMFORT_SCALE, "NDVI"),
                "TWI": (topo.twi, theme.MOISTURE_SCALE, "Topographic Wetness Index"),
            }
            array, scale, title = arrays[layer]
            fig = px.imshow(np.asarray(array), color_continuous_scale=scale, origin="upper")
            fig.update_layout(title=title, coloraxis_colorbar=dict(thickness=9, len=0.7, outlinewidth=0))
            theme.apply_layout(fig, height=430)
            chart(fig)
    with rank_col:
        chart(ranked_bar(zones, "zone_id", "rate_l_ha", f"Zone bio-rate ranking (k={k})", suffix=" L/ha", color_scale=theme.RATE_SCALE, decimals=0))

    with st.expander("Management zone audit"):
        st.dataframe(zones.drop(columns=["geometry"], errors="ignore"), hide_index=True)
    with st.expander("Topography & stand metrics"):
        st.dataframe(pd.DataFrame([metrics]), hide_index=True)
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
        st.caption(
            "ISO-XML carries the task, product, and per-zone rates. Geometry is exchanged through the "
            "GeoPackage/Shapefile because full ISO 11783-10 polygons use a separate binary format."
        )
    with st.expander("CRS & raster metadata"):
        st.json(
            {
                "analysis_crs": stack.crs,
                "storage_crs": "EPSG:4326",
                "pixel_size_m": [round(v, 3) for v in stack.resolution_m],
                "grid_shape": list(stack.shape),
                "valid_field_pixels": int(stack.mask.sum()),
                "demo_data": "Synthetic rasters generated at runtime",
            }
        )


def view_report(trial: Any, roi: Any, pasture: Any, orchard: Any, thermal: Any | None) -> None:
    alerts = orchard.alerts_df
    critical = int((alerts["severity"] == "CRITICAL").sum()) if not alerts.empty else 0
    theme.render_kpis(
        [
            {"label": "Pillars covered", "value": "4/4", "delta": "trial · pasture · orchard · drone", "tone": "up", "spanish": "Pilares cubiertos"},
            {"label": "Bio net margin", "value": f"${roi.net_margin_delta_usd_ha:,.0f}/ha", "delta": f"ROI {roi.bio_input_roi_pct:.0f}%", "tone": "up", "spanish": "Margen neto"},
            {"label": "Peak herd THI", "value": f"{thermal.peak_thi:.0f}" if thermal else "n/a", "delta": thermal.peak_level.replace("_", " ").title() if thermal else "unavailable", "tone": "down" if thermal else "neutral", "spanish": "THI máximo"},
            {"label": "Critical orchard alerts", "value": str(critical), "delta": "scout now" if critical else "none", "tone": "down" if critical else "neutral", "spanish": "Alertas críticas"},
        ]
    )
    report = build_suite_report(trial, roi, pasture, orchard, thermal)
    st.download_button("Download grower report (Markdown)", report.encode(), "innovatech_bio_suite_report.md", "text/markdown")
    with st.container(border=True):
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
            lines.append(
                f"- {row['severity']} · {row['unit_id']} ({row['primary_trigger']}): {row['recommended_intervention']}"
            )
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
    return "\n".join(lines).replace("\n", "  \n")


# ---------------------------------------------------------------------------
# Header, data source, tabs
# ---------------------------------------------------------------------------
head_left, head_mid, head_right = st.columns([0.46, 0.24, 0.30], vertical_alignment="center")
with head_left:
    st.markdown(theme.topbar_html(), unsafe_allow_html=True)
with head_mid:
    source = st.radio(
        "Data source",
        ["Sample Fixtures", "Runtime Data"],
        horizontal=True,
        label_visibility="collapsed",
    )
pill_slot = head_right.empty()

runtime_dir = str(FIXTURES)
if source == "Runtime Data":
    runtime_dir = st.text_input("Runtime folder", value=str(FIXTURES), help="Folder with the same filenames as examples/fixtures/.")
data_dir = Path(runtime_dir).expanduser().resolve() if source == "Runtime Data" else FIXTURES

try:
    trial_bundle, roi = load_trial(str(data_dir))
    pasture = load_pasture(str(data_dir))
    orchard = load_orchard(str(data_dir))
    thermal = load_thermal(str(data_dir))
except FileNotFoundError as exc:
    st.error(f"Could not load data from {data_dir}: {exc}")
    st.stop()

quality_pills: list[tuple[str, str]] = [
    ("≥95% cloud-free gate", "emerald"),
    ("EPSG:4326 storage", "cyan"),
    (f"Trial {trial_bundle.coverage_badge.covered_units}/{trial_bundle.coverage_badge.total_units}", "emerald" if trial_bundle.coverage_badge.is_complete else "amber"),
    (f"Pasture {pasture.coverage_badge.covered_units}/{pasture.coverage_badge.total_units}", "emerald" if pasture.coverage_badge.is_complete else "amber"),
    (f"Orchard {orchard.coverage_badge.covered_units}/{orchard.coverage_badge.total_units}", "emerald" if orchard.coverage_badge.is_complete else "amber"),
]
if thermal is not None:
    quality_pills.append((f"LST {thermal.badges['lst'].covered_units}/{thermal.badges['lst'].total_units}", "amber" if not thermal.badges["lst"].is_complete else "emerald"))
pill_slot.markdown(pill_html(quality_pills), unsafe_allow_html=True)

with st.sidebar:
    st.markdown("### 🌱 InnovaTech Bio")
    st.caption("Microbial biofertilizers & biological inoculants")
    st.divider()
    st.markdown("**Workspace**")
    st.caption("4 pillars · coverage-aware metrics · plain-language decisions.")
    st.markdown(theme.pill("≥95% cloud gate") + theme.pill("Local UTM metrics", "cyan"), unsafe_allow_html=True)
    st.divider()
    st.markdown("**Guardrails**")
    st.caption("Partial sensor coverage is badged and never extrapolated. Synthetic drone rasters are demo-only.")

tabs = st.tabs(["Overview", "Bio-Input ROI", "Pasture & Livestock", "Orchard Alerts", "Drone & VRT", "Suite Report"])

with tabs[0]:
    view_overview(trial_bundle, roi, pasture, thermal, orchard)
with tabs[1]:
    view_bioinput(data_dir)
with tabs[2]:
    view_pasture(data_dir, pasture, thermal)
with tabs[3]:
    view_orchard(data_dir)
with tabs[4]:
    view_drone()
with tabs[5]:
    view_report(trial_bundle, roi, pasture, orchard, thermal)
