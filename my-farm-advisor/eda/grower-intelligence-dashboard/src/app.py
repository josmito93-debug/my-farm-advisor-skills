#!/usr/bin/env python3
"""Streamlit dashboard for grower-level row-crop intelligence.

Run from the repository root:

    export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime
    PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
    "${PY}" -m streamlit run \
        my-farm-advisor/eda/grower-intelligence-dashboard/src/app.py

The app reads runtime artifacts directly; the builder is optional and is used
for reproducible exports and the written interpretation.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import grower_data as gd
import metrics as m
import report as rp
import theme

st.set_page_config(
    page_title="Row Crop Intelligence Dashboard",
    page_icon="🌾",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(theme.CSS, unsafe_allow_html=True)


def fmt(value: Any, digits: int = 1, suffix: str = "") -> str:
    try:
        if value is None or pd.isna(value):
            return "n/a"
        return f"{float(value):,.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return str(value)


@st.cache_resource(show_spinner=False)
def cached_growers(root: str) -> list[dict[str, Any]]:
    return gd.discover_growers(Path(root))


@st.cache_resource(show_spinner=False)
def cached_bundle(root: str, slug: str, start_year: int, end_year: int) -> gd.GrowerBundle:
    return gd.load_grower(
        slug,
        Path(root),
        start_year=start_year,
        end_year=end_year,
        include_ndvi=True,
    )


def resolve_root() -> Path | None:
    try:
        return gd.resolve_pipeline_root()
    except SystemExit as exc:
        st.error(str(exc))
        st.code(
            "export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime\n"
            "PY=\"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python\"\n"
            "\"${PY}\" -m streamlit run "
            "my-farm-advisor/eda/grower-intelligence-dashboard/src/app.py",
            language="bash",
        )
        return None


def hero(bundle: gd.GrowerBundle) -> None:
    k = bundle.kpis
    coverage_badges = [
        theme.badge(f"Soil {k['soil_fields']}/{k['fields']}", warn=k["soil_fields"] < k["fields"]),
        theme.badge(f"NDVI {k['ndvi_fields']}/{k['fields']}", warn=k["ndvi_fields"] < k["fields"]),
        theme.badge(f"CDL {', '.join(str(year) for year in k['cdl_years'])}"),
        theme.badge(f"Weather {', '.join(str(year) for year in k['weather_years'])}"),
    ]
    st.markdown(
        f"""
        <div class="gia-hero">
          <h1>🌾 {k['display_name']} · Row Crop Intelligence</h1>
          <p>{k['county']} County, {k['state']} · {k['fields']} fields across {k['farms']} farm(s)
             · {fmt(k['total_acres'], 1)} acres · latest CDL {k['latest_cdl_year']}</p>
          <div class="gia-badges">{''.join(coverage_badges)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def kpi_row(bundle: gd.GrowerBundle) -> None:
    k = bundle.kpis
    cards = [
        ("Total acres", fmt(k["total_acres"], 1), f"{k['fields']} fields · {k['farms']} farm(s)", theme.PALETTE["green"]),
        ("Latest crop mix", f"{fmt(k['corn_share'], 1)}% corn", f"{fmt(k['soy_share'], 1)}% soybeans · CDL {k['latest_cdl_year']}", theme.PALETTE["gold"]),
        ("Mean seasonal GDD", fmt(k["mean_gdd"], 0), "Apr 1–Sep 30 · base 10 °C, Tmax cap 30 °C", theme.PALETTE["orange"]),
        ("Mean seasonal precipitation", fmt(k["mean_precip"], 0, " mm"), "Apr 1–Sep 30 · NASA POWER reanalysis", theme.PALETTE["blue"]),
        ("Heat-stress days", fmt(k["mean_heat_days"], 1), "Days with Tmax ≥ 32 °C", theme.PALETTE["red"]),
        ("Cropping System Sustainability Index", fmt(k["mean_cssi"], 1), f"Mean CSSI /100 · {k['continuous_corn_fields']} continuous-corn field(s)", theme.PALETTE["teal"]),
        ("Continuous corn", str(k["continuous_corn_fields"]), "Corn in all five CDL years 2019–2023", theme.PALETTE["purple"]),
        ("Coverage", f"Soil {k['soil_fields']}/{k['fields']}", f"NDVI {k['ndvi_fields']}/{k['fields']} · partial metrics are diagnostic", theme.PALETTE["muted"]),
    ]
    for row in (cards[:4], cards[4:]):
        columns = st.columns(4)
        for column, (label, value, sub, accent) in zip(columns, row):
            with column:
                st.markdown(
                    theme.kpi_card(label, value, sub, accent=accent),
                    unsafe_allow_html=True,
                )


def overview_tab(bundle: gd.GrowerBundle) -> None:
    kpi_row(bundle)
    st.markdown("<div class='gia-section'>Field portfolio</div>", unsafe_allow_html=True)
    left, right = st.columns([1.45, 1.0])

    fields = bundle.field_metrics.copy()
    display = fields[
        [
            "display_name",
            "field_key",
            "area_acres",
            "dominant_crop_latest",
            "corn_share_latest",
            "cssi",
            "soil_available",
            "ndvi_available",
        ]
    ].sort_values("area_acres", ascending=False)
    display = display.rename(
        columns={
            "display_name": "Field",
            "field_key": "Field ID",
            "area_acres": "Acres",
            "dominant_crop_latest": "Latest crop",
            "corn_share_latest": "Corn share",
            "cssi": "CSSI",
            "soil_available": "Soil",
            "ndvi_available": "NDVI",
        }
    )
    display["Corn share"] = display["Corn share"].map(lambda value: fmt(value * 100, 1, "%"))
    display["CSSI"] = display["CSSI"].map(lambda value: fmt(value, 1))
    display["Acres"] = display["Acres"].map(lambda value: fmt(value, 1))
    display["Soil"] = display["Soil"].map(lambda value: "✓" if value else "—")
    display["NDVI"] = display["NDVI"].map(lambda value: "✓" if value else "—")
    with left:
        st.dataframe(display, hide_index=True, height=390, width="stretch")
        st.caption("CSSI is a rotation screening indicator; soil and NDVI coverage is field-specific.")

    with right:
        st.markdown("<div class='gia-section'>Data coverage</div>", unsafe_allow_html=True)
        coverage = rp.coverage_table(bundle)
        st.dataframe(coverage, hide_index=True, width="stretch")
        st.markdown(
            "<div class='gia-note'>Coverage is shown explicitly. Soil and canopy metrics are not "
            "grower-wide averages when only a subset of fields is covered.</div>",
            unsafe_allow_html=True,
        )
        if bundle.warnings:
            for warning in bundle.warnings:
                st.markdown(f"<div class='gia-warn'>{warning}</div>", unsafe_allow_html=True)

    st.markdown("<div class='gia-section'>Field size distribution</div>", unsafe_allow_html=True)
    size = fields.sort_values("area_acres", ascending=True)
    figure = px.bar(
        size,
        x="area_acres",
        y="display_name",
        orientation="h",
        color="dominant_crop_latest",
        color_discrete_map=theme.CROP_COLORS,
        labels={"area_acres": "Acres", "display_name": "", "dominant_crop_latest": "Latest crop"},
        hover_data={"field_key": True, "area_acres": ":.1f"},
    )
    theme.style_figure(figure, height=max(330, 26 * len(size)), title="Acres by field")
    st.plotly_chart(figure, width="stretch")


def map_tab(bundle: gd.GrowerBundle, metric_key: str, metric_label: str, colorscale: str) -> None:
    fields = bundle.field_metrics.copy()
    if st.session_state.get("row_crops_only"):
        fields = fields[fields["row_crop_field"]]

    if metric_key not in fields.columns or fields[metric_key].notna().sum() == 0:
        st.markdown(
            f"<div class='gia-warn'>No values are available for <b>{metric_label}</b> in this grower. "
            "Choose another map metric; coverage gaps are expected for soil and NDVI.</div>",
            unsafe_allow_html=True,
        )
        return

    fields = fields[fields[metric_key].notna()].copy()
    geo = bundle.fields[["field_key", "geometry"]].merge(
        fields[["field_key"]], on="field_key", how="inner"
    )
    geojson = json.loads(geo.to_json())

    lat = fields["centroid_lat"].astype(float)
    lon = fields["centroid_lon"].astype(float)
    span = max(float(lat.max() - lat.min()), float(lon.max() - lon.min()))
    zoom = 12 if span < 0.05 else 11 if span < 0.12 else 10 if span < 0.25 else 9 if span < 0.5 else 8 if span < 1.0 else 7

    hover_data = {
        "field_key": True,
        "area_acres": ":.1f",
        "dominant_crop_latest": True,
        "cssi": ":.1f",
        "mean_precip": ":.0f",
        "mean_heat_days": ":.1f",
    }
    figure = px.choropleth_map(
        fields,
        geojson=geojson,
        locations="field_key",
        featureidkey="properties.field_key",
        color=metric_key,
        color_continuous_scale=colorscale,
        hover_name="display_name",
        hover_data=hover_data,
        labels={metric_key: metric_label, "area_acres": "Acres", "field_key": "Field ID"},
        center={"lat": float(lat.mean()), "lon": float(lon.mean())},
        zoom=zoom,
        map_style="open-street-map",
        opacity=0.78,
    )
    theme.style_figure(figure, height=620, title=f"{metric_label} by field")
    figure.update_layout(
        margin={"l": 0, "r": 0, "t": 54, "b": 0},
        coloraxis_colorbar={"title": metric_label, "thickness": 14},
    )
    st.plotly_chart(figure, width="stretch")
    st.caption(
        "Boundaries are real OpenStreetMap field polygons joined to runtime metrics. "
        "Fields without a value for the selected metric are omitted. "
        "Pan and zoom; hover for field identity and context."
    )

    table_columns = [
        "display_name",
        "field_key",
        "area_acres",
        metric_key,
        "dominant_crop_latest",
        "mean_gdd",
        "mean_precip",
        "mean_heat_days",
    ]
    table_columns = list(dict.fromkeys(table_columns))
    table = fields[table_columns].sort_values(metric_key, ascending=False)
    table = table.rename(
        columns={
            "display_name": "Field",
            "field_key": "Field ID",
            "area_acres": "Acres",
            metric_key: metric_label,
            "dominant_crop_latest": "Latest crop",
            "mean_gdd": "GDD",
            "mean_precip": "Precip mm",
            "mean_heat_days": "Heat days",
        }
    )
    st.dataframe(table, hide_index=True, width="stretch")


def crop_system_tab(bundle: gd.GrowerBundle) -> None:
    composition = bundle.crop_history.copy()
    if composition.empty:
        st.info("No CDL crop composition is available for this grower.")
        return

    left, right = st.columns(2)
    with left:
        figure = px.bar(
            composition,
            x="year",
            y="share",
            color="crop_name",
            color_discrete_map=theme.CROP_COLORS,
            labels={"year": "CDL year", "share": "Area share", "crop_name": "Crop"},
            text_auto=".0%",
        )
        theme.style_figure(figure, height=390, title="Crop composition by CDL year")
        figure.update_yaxes(tickformat=".0%", range=[0, 1.02])
        st.plotly_chart(figure, width="stretch")

    with right:
        cssi = bundle.field_metrics.dropna(subset=["cssi"]).sort_values("cssi")
        if cssi.empty:
            st.info("No row-crop field has a CSSI score.")
        else:
            figure = px.bar(
                cssi,
                x="cssi",
                y="field_key",
                orientation="h",
                color="cssi",
                color_continuous_scale="RdYlGn",
                range_color=[0, 100],
                labels={"cssi": "CSSI /100", "field_key": ""},
                hover_data={"area_acres": ":.1f", "max_corn_run": True, "soybean_years": True},
            )
            theme.style_figure(figure, height=390, title="Cropping System Sustainability Index")
            figure.update_layout(coloraxis_showscale=False)
            figure.add_vline(x=50, line_dash="dot", line_color=theme.PALETTE["muted"])
            figure.add_vline(x=70, line_dash="dot", line_color=theme.PALETTE["green"])
            st.plotly_chart(figure, width="stretch")

    st.markdown("<div class='gia-section'>Rotation matrix, 2019–2023</div>", unsafe_allow_html=True)
    labels = m.dominant_crop_by_year(bundle.cdl)
    if labels.empty:
        st.info("No CDL labels are available for the rotation matrix.")
        return
    pivot = labels.pivot(index="field_key", columns="year", values="crop_name")
    crops = sorted({str(value) for value in pivot.to_numpy().ravel() if pd.notna(value)})
    code = {crop: index for index, crop in enumerate(crops)}
    z = pivot.map(lambda value: code.get(str(value), np.nan)).to_numpy(dtype=float)
    colors = [theme.CROP_COLORS.get(crop, theme.PALETTE["muted"]) for crop in crops]
    colorscale = []
    if len(crops) == 1:
        colorscale = [[0.0, colors[0]], [1.0, colors[0]]]
    else:
        for index, color in enumerate(colors):
            colorscale.append([index / (len(crops) - 1), color])
    text = pivot.fillna("n/a").astype(str).to_numpy()
    figure = go.Figure(
        data=go.Heatmap(
            z=z,
            x=[str(year) for year in pivot.columns],
            y=pivot.index.tolist(),
            text=text,
            texttemplate="%{text}",
            hovertemplate="Field %{y}<br>Year %{x}<br>Crop %{text}<extra></extra>",
            colorscale=colorscale,
            showscale=False,
            xgap=3,
            ygap=3,
        )
    )
    theme.style_figure(figure, height=max(320, 28 * len(pivot)), title="Dominant CDL crop by field and year")
    figure.update_layout(margin={"l": 120, "r": 20, "t": 54, "b": 36})
    st.plotly_chart(figure, width="stretch")

    table = bundle.field_metrics[
        [
            "field_key",
            "rotation_sequence",
            "crop_diversity",
            "corn_years",
            "soybean_years",
            "max_corn_run",
            "cssi",
            "cssi_class",
            "predicted_next_crop",
        ]
    ].sort_values("cssi", ascending=False)
    st.dataframe(table, hide_index=True, width="stretch")
    st.caption(
        "CSSI = 40% rotation evenness + 30% legume frequency + 30% corn-run avoidance. "
        "It is a transparent screening indicator, not a carbon or soil-health certification."
    )


def weather_tab(bundle: gd.GrowerBundle, start_year: int, end_year: int) -> None:
    daily = m.add_weather_metrics(bundle.weather)
    daily = daily[(daily["year"] >= start_year) & (daily["year"] <= end_year)]
    season = bundle.seasonal[
        (bundle.seasonal["year"] >= start_year) & (bundle.seasonal["year"] <= end_year)
    ].copy()

    if daily.empty or season.empty:
        st.info("No weather data are available for the selected years.")
        return

    st.markdown("<div class='gia-section'>Cumulative growing-degree days</div>", unsafe_allow_html=True)
    gdd = (
        daily[(daily["doy"] >= m.SEASON_START_DOY) & (daily["doy"] <= m.SEASON_END_DOY)]
        .groupby(["year", "doy"], as_index=False)["gdd"]
        .mean()
    )
    gdd["gdd_cum"] = gdd.groupby("year")["gdd"].cumsum()
    figure = px.line(
        gdd,
        x="doy",
        y="gdd_cum",
        color="year",
        labels={"doy": "Day of year", "gdd_cum": "Cumulative GDD", "year": "Year"},
        markers=False,
    )
    theme.style_figure(figure, height=380, title="GDD accumulation, April 1–September 30")
    figure.add_hline(
        y=float(gdd.groupby("year")["gdd_cum"].max().mean()),
        line_dash="dot",
        line_color=theme.PALETTE["muted"],
        annotation_text="Mean season total",
        annotation_position="bottom right",
    )
    st.plotly_chart(figure, width="stretch")

    left, right = st.columns(2)
    with left:
        precip = season.groupby("year", as_index=False)["precip_mm"].mean()
        figure = px.bar(
            precip,
            x="year",
            y="precip_mm",
            labels={"year": "Year", "precip_mm": "Seasonal precipitation (mm)"},
            text_auto=".0f",
        )
        theme.style_figure(figure, height=350, title="Growing-season precipitation by year")
        figure.add_hline(
            y=float(precip["precip_mm"].mean()),
            line_dash="dot",
            line_color=theme.PALETTE["blue"],
            annotation_text="Period mean",
            annotation_position="top left",
        )
        st.plotly_chart(figure, width="stretch")

    with right:
        heat = season.groupby("year", as_index=False)["heat_days"].mean()
        figure = px.bar(
            heat,
            x="year",
            y="heat_days",
            labels={"year": "Year", "heat_days": "Heat-stress days"},
            text_auto=".1f",
            color_discrete_sequence=[theme.PALETTE["orange"]],
        )
        theme.style_figure(figure, height=350, title="Heat-stress days (Tmax ≥ 32 °C)")
        st.plotly_chart(figure, width="stretch")

    left, right = st.columns(2)
    with left:
        wet = season.groupby("year", as_index=False).agg(
            heavy_rain_days=("heavy_rain_days", "mean"),
            dry_spell_max_days=("dry_spell_max_days", "mean"),
        )
        figure = go.Figure()
        figure.add_bar(x=wet["year"], y=wet["heavy_rain_days"], name="Heavy-rain days")
        figure.add_scatter(
            x=wet["year"],
            y=wet["dry_spell_max_days"],
            name="Longest dry spell (days)",
            mode="lines+markers",
            yaxis="y2",
        )
        figure.update_layout(
            yaxis={"title": "Heavy-rain days (≥ 25 mm)"},
            yaxis2={"title": "Dry-spell days (< 1 mm)", "overlaying": "y", "side": "right", "showgrid": False},
            legend={"orientation": "h", "y": 1.1, "x": 0},
        )
        theme.style_figure(figure, height=350, title="Rainfall extremes by year")
        st.plotly_chart(figure, width="stretch")

    with right:
        figure = px.box(
            season,
            x="year",
            y="gdd_total",
            color="year",
            labels={"year": "Year", "gdd_total": "Seasonal GDD"},
            points="all",
        )
        theme.style_figure(figure, height=350, title="Field-to-field GDD spread")
        figure.update_layout(showlegend=False)
        st.plotly_chart(figure, width="stretch")

    table = (
        season.groupby("year", as_index=False)
        .agg(
            fields=("field_key", "nunique"),
            mean_gdd=("gdd_total", "mean"),
            mean_precip_mm=("precip_mm", "mean"),
            mean_heat_days=("heat_days", "mean"),
            mean_heavy_rain_days=("heavy_rain_days", "mean"),
            mean_dry_spell_days=("dry_spell_max_days", "mean"),
        )
        .round(1)
    )
    st.dataframe(table, hide_index=True, width="stretch")
    st.caption(
        "Weather is gridded NASA POWER reanalysis sampled at field centroids, not an on-farm sensor. "
        "Seasonal totals are April 1–September 30; annual totals are not shown as seasonal values."
    )


def soil_canopy_tab(bundle: gd.GrowerBundle, start_year: int, end_year: int) -> None:
    k = bundle.kpis
    if k["soil_fields"] == 0:
        st.markdown(
            "<div class='gia-warn'>No SSURGO soil summaries are available for this grower. "
            "The soil health score cannot be computed. This is a coverage gap, not evidence "
            "that the soils are poor.</div>",
            unsafe_allow_html=True,
        )
    else:
        soil = bundle.field_metrics[bundle.field_metrics["soil_available"]].copy()
        left, right = st.columns([1.05, 1.0])
        with left:
            figure = px.scatter(
                soil,
                x="avg_om_pct",
                y="total_aws_inches",
                size="area_acres",
                color="soil_health_score",
                color_continuous_scale="YlGn",
                hover_name="display_name",
                hover_data={
                    "field_key": True,
                    "avg_ph": ":.2f",
                    "avg_cec": ":.1f",
                    "dominant_soil": True,
                    "drainage_class": True,
                    "erosion_risk": True,
                },
                labels={
                    "avg_om_pct": "Organic matter (%)",
                    "total_aws_inches": "Available water capacity (in)",
                    "soil_health_score": "Soil health score",
                },
            )
            theme.style_figure(figure, height=390, title="Soil organic matter vs available water capacity")
            st.plotly_chart(figure, width="stretch")
        with right:
            figure = px.bar(
                soil.sort_values("soil_health_score"),
                x="soil_health_score",
                y="field_key",
                orientation="h",
                color="soil_health_score",
                color_continuous_scale="YlGn",
                range_color=[0, 100],
                labels={"soil_health_score": "Soil health score /100", "field_key": ""},
            )
            theme.style_figure(figure, height=390, title="Soil health score, covered fields only")
            figure.update_layout(coloraxis_showscale=False)
            st.plotly_chart(figure, width="stretch")

        soil_table = soil[
            [
                "field_key",
                "area_acres",
                "avg_om_pct",
                "total_aws_inches",
                "avg_ph",
                "avg_cec",
                "dominant_soil",
                "drainage_class",
                "erosion_risk",
                "soil_health_score",
                "soil_health_class",
            ]
        ].sort_values("soil_health_score", ascending=False)
        st.dataframe(soil_table, hide_index=True, width="stretch")
        st.caption(
            f"Soil coverage is {k['soil_fields']}/{k['fields']} fields. "
            "The score is a transparent diagnostic, not a laboratory soil-health test or a grower-wide average."
        )

    st.markdown("<div class='gia-section'>Canopy vigor and stress screening</div>", unsafe_allow_html=True)
    if k["ndvi_fields"] == 0:
        st.markdown(
            "<div class='gia-warn'>No Sentinel NDVI summaries are available for this grower, "
            "so canopy vigor/stress cannot be screened from imagery.</div>",
            unsafe_allow_html=True,
        )
        return

    ndvi = bundle.ndvi_scenes.copy()
    ndvi = ndvi[(ndvi["year"] >= start_year) & (ndvi["year"] <= end_year)]
    if ndvi.empty:
        st.info("No NDVI scenes are available for the selected years.")
        return
    latest_year = int(ndvi["year"].max())
    year_scenes = ndvi[ndvi["year"] == latest_year].copy()
    usable = year_scenes[~year_scenes["low_coverage"].fillna(False)].copy()

    left, right = st.columns(2)
    with left:
        if usable.empty:
            st.info("All scenes for the latest NDVI year are low-coverage.")
        else:
            grouped = usable.groupby("date", as_index=False).agg(
                mean=("mean", "mean"),
                p25=("p25", "mean"),
                p75=("p75", "mean"),
            )
            figure = go.Figure()
            figure.add_scatter(
                x=grouped["date"],
                y=grouped["p75"],
                mode="lines",
                line={"width": 0},
                showlegend=False,
                hoverinfo="skip",
            )
            figure.add_scatter(
                x=grouped["date"],
                y=grouped["p25"],
                mode="lines",
                line={"width": 0},
                fill="tonexty",
                fillcolor="rgba(27,127,59,0.18)",
                name="p25–p75",
            )
            figure.add_scatter(
                x=grouped["date"],
                y=grouped["mean"],
                mode="lines+markers",
                name="Field mean",
                line={"color": theme.PALETTE["green"], "width": 2.5},
            )
            theme.style_figure(figure, height=390, title=f"Sentinel NDVI, {latest_year}")
            figure.update_yaxes(range=[0, 1], title="NDVI")
            st.plotly_chart(figure, width="stretch")
    with right:
        ndvi_fields = bundle.field_metrics[bundle.field_metrics["ndvi_available"]].copy()
        figure = px.bar(
            ndvi_fields.sort_values("ndvi_peak_mean"),
            x="ndvi_peak_mean",
            y="field_key",
            orientation="h",
            color="canopy_vigor",
            color_discrete_map={"High": theme.PALETTE["green"], "Moderate": theme.PALETTE["gold"], "Low": theme.PALETTE["red"]},
            labels={"ndvi_peak_mean": "Mean peak NDVI", "field_key": ""},
            hover_data={"ndvi_years": True, "ndvi_dip_count": True, "area_acres": ":.1f"},
        )
        theme.style_figure(figure, height=390, title="Peak NDVI by covered field")
        figure.update_xaxes(range=[0, 1])
        st.plotly_chart(figure, width="stretch")

    ndvi_table = bundle.field_metrics[bundle.field_metrics["ndvi_available"]][
        [
            "field_key",
            "area_acres",
            "ndvi_years",
            "ndvi_peak_mean",
            "ndvi_season_mean",
            "ndvi_cumulative_mean",
            "ndvi_dip_count",
            "canopy_vigor",
        ]
    ].sort_values("ndvi_peak_mean", ascending=False)
    st.dataframe(ndvi_table, hide_index=True, width="stretch")
    st.caption(
        f"NDVI coverage is {k['ndvi_fields']}/{k['fields']} fields. Low-coverage scenes are excluded. "
        "Canopy vigor is a screening signal, not a yield estimate or a diagnosis."
    )


def interpretation_tab(bundle: gd.GrowerBundle) -> None:
    findings = rp.build_findings(bundle)
    actions = rp.build_actions(bundle)
    left, right = st.columns(2)
    with left:
        st.markdown("<div class='gia-section'>What stands out</div>", unsafe_allow_html=True)
        for finding in findings:
            st.markdown(f"- {finding}")
    with right:
        st.markdown("<div class='gia-section'>Actionable takeaways</div>", unsafe_allow_html=True)
        for action in actions:
            st.markdown(f"- {action}")

    st.markdown("<div class='gia-section'>Coverage</div>", unsafe_allow_html=True)
    st.dataframe(rp.coverage_table(bundle), hide_index=True, width="stretch")

    st.markdown("<div class='gia-section'>Caveats</div>", unsafe_allow_html=True)
    st.markdown(
        "- Soil and canopy metrics are coverage-aware; they are not grower-wide averages when coverage is partial.\n"
        "- CSSI is a transparent cropping-system indicator, not a carbon, soil-health, or sustainability certification.\n"
        "- Weather is gridded reanalysis, CDL is a 30 m classification, and OSM boundaries are volunteer-mapped.\n"
        "- CDL covers 2019–2023; 2024–2025 crop labels are unavailable."
    )

    text = rp.build_interpretation(bundle)
    st.download_button(
        "Download interpretation.md",
        data=text,
        file_name=f"{bundle.slug}_interpretation.md",
        mime="text/markdown",
    )
    with st.expander("Preview generated interpretation"):
        st.markdown(text)


def main() -> None:
    root = resolve_root()
    if root is None:
        return

    try:
        growers = cached_growers(str(root))
    except SystemExit as exc:
        st.error(str(exc))
        return

    labels = {grower["slug"]: f"{grower['display_name']} ({grower['state'] or 'US'})" for grower in growers}
    with st.sidebar:
        st.markdown("## Grower selector")
        slug = st.selectbox(
            "Grower",
            options=[grower["slug"] for grower in growers],
            format_func=lambda value: labels.get(value, value),
        )
        years = st.slider("Analysis years", 2021, 2025, (2021, 2025), step=1)
        st.markdown("---")

    try:
        with st.spinner("Loading grower data, weather, crop history, soil, and NDVI…"):
            bundle = cached_bundle(str(root), slug, years[0], years[1])
    except Exception as exc:  # noqa: BLE001 - surface runtime failures in the app
        st.error(f"Could not load {slug}: {exc}")
        return

    available_metrics = {
        label: choice
        for label, choice in theme.METRIC_CHOICES.items()
        if choice[0] in bundle.field_metrics.columns
        and bundle.field_metrics[choice[0]].notna().any()
    }
    with st.sidebar:
        map_label = st.selectbox("Map metric", options=list(available_metrics), index=0)
        metric_key, metric_label, colorscale = available_metrics[map_label]
        st.checkbox("Row-crop fields only", key="row_crops_only", value=False)
        st.markdown("---")
        st.markdown("### Coverage")
        k = bundle.kpis
        soil_badge = theme.badge(
            f"Soil {k['soil_fields']}/{k['fields']}",
            warn=k["soil_fields"] < k["fields"],
        )
        ndvi_badge = theme.badge(
            f"NDVI {k['ndvi_fields']}/{k['fields']}",
            warn=k["ndvi_fields"] < k["fields"],
        )
        st.markdown(f"{soil_badge} {ndvi_badge}", unsafe_allow_html=True)
        if st.button("Reload runtime data"):
            cached_growers.clear()
            cached_bundle.clear()
            st.rerun()
        st.caption(f"Runtime: `{root}`")

    hero(bundle)
    tabs = st.tabs(
        [
            "Overview",
            "Field Map",
            "Crop System",
            "Weather & Climate",
            "Soil & Canopy",
            "Interpretation",
        ]
    )
    with tabs[0]:
        overview_tab(bundle)
    with tabs[1]:
        map_tab(bundle, metric_key, metric_label, colorscale)
    with tabs[2]:
        crop_system_tab(bundle)
    with tabs[3]:
        weather_tab(bundle, years[0], years[1])
    with tabs[4]:
        soil_canopy_tab(bundle, years[0], years[1])
    with tabs[5]:
        interpretation_tab(bundle)


if __name__ == "__main__":
    main()
