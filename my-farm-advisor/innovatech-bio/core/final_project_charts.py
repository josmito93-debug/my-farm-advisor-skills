"""Streamlit-free Plotly figure builders for Final Project (grower-intelligence-dashboard) charts.

Every builder returns ``(figure_or_none, status)`` where ``status`` is one of
``"ok"``, ``"partial"``, or ``"no_data"`` so callers can render explicit
``[PARTIAL]`` / ``[NO DATA]`` badges without fabricating missing curves.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

CROP_COLORS: dict[str, str] = {
    "Corn": "#e0a526",
    "Soybeans": "#2f8f46",
    "Grass/Pasture": "#7aa66a",
    "Forest": "#386641",
    "Open Water": "#4d8fc3",
    "Fallow/Idle": "#b9a88f",
    "Wheat": "#c98b3a",
    "Alfalfa": "#5f9e6e",
    "Other": "#9aa59c",
}

PALETTE: dict[str, str] = {
    "green": "#1b7f3b",
    "teal": "#0f766e",
    "gold": "#b7791f",
    "orange": "#c05621",
    "red": "#b42318",
    "blue": "#2563eb",
    "muted": "#5d6f65",
}


def _filter_unit(df: pd.DataFrame, unit_id: str | None) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    if unit_id is None or "unit_id" not in df.columns:
        return df.copy()
    return df[df["unit_id"].astype(str) == str(unit_id)].copy()


def gdd_cumulative_figure(
    weather_daily: pd.DataFrame,
    unit_id: str | None = None,
    season_months: tuple[int, int] = (4, 9),
    title: str = "Cumulative Growing-Degree Days (Apr 1 – Sep 30)",
) -> tuple[go.Figure | None, str]:
    """Multi-year cumulative GDD curves from real daily weather."""
    if weather_daily is None or weather_daily.empty or "gdd" not in weather_daily.columns:
        return None, "no_data"
    df = weather_daily.copy()
    if unit_id is not None and "field_id" in df.columns:
        df = df[df["field_id"].astype(str) == str(unit_id)]
    elif unit_id is not None and "unit_id" in df.columns:
        df = df[df["unit_id"].astype(str) == str(unit_id)]
    if df.empty:
        return None, "no_data"
    df["date"] = pd.to_datetime(df["date"])
    df["year"] = df["date"].dt.year
    df["month"] = df["date"].dt.month
    df["doy"] = df["date"].dt.day_of_year
    df = df[df["month"].between(season_months[0], season_months[1])]
    if df.empty:
        return None, "no_data"
    grouped = df.groupby(["year", "doy"], as_index=False)["gdd"].mean().sort_values(["year", "doy"])
    grouped["gdd_cum"] = grouped.groupby("year")["gdd"].cumsum()
    fig = px.line(
        grouped,
        x="doy",
        y="gdd_cum",
        color="year",
        title=title,
        labels={"doy": "Day of year", "gdd_cum": "Cumulative GDD", "year": "Year"},
    )
    mean_max = float(grouped.groupby("year")["gdd_cum"].max().mean())
    fig.add_hline(y=mean_max, line_dash="dot", line_color=PALETTE["muted"], annotation_text=f"Mean {mean_max:,.0f}")
    return fig, "ok"


def gdd_totals_figure(
    weather_seasonal: pd.DataFrame,
    unit_id: str | None = None,
    title: str = "Seasonal GDD Totals by Year [PARTIAL: seasonal aggregate]",
) -> tuple[go.Figure | None, str]:
    """Fallback bar chart of seasonal GDD totals when daily weather is unavailable."""
    sub = _filter_unit(weather_seasonal, unit_id)
    if sub.empty or "gdd_total" not in sub.columns or sub["gdd_total"].notna().sum() == 0:
        return None, "no_data"
    agg = sub.groupby("year", as_index=False)["gdd_total"].mean().sort_values("year")
    fig = px.bar(agg, x="year", y="gdd_total", title=title, labels={"year": "Year", "gdd_total": "GDD"})
    fig.update_traces(marker_color=PALETTE["orange"])
    mean_val = float(agg["gdd_total"].mean())
    fig.add_hline(y=mean_val, line_dash="dot", line_color=PALETTE["muted"], annotation_text=f"Mean {mean_val:,.0f}")
    return fig, "partial"


def precip_year_figure(
    weather_seasonal: pd.DataFrame,
    unit_id: str | None = None,
    title: str = "Seasonal Precipitation (mm)",
) -> tuple[go.Figure | None, str]:
    """Seasonal precipitation bars with multi-year mean reference line."""
    sub = _filter_unit(weather_seasonal, unit_id)
    if sub.empty or "precip_mm" not in sub.columns or sub["precip_mm"].notna().sum() == 0:
        return None, "no_data"
    agg = sub.groupby("year", as_index=False)["precip_mm"].mean().sort_values("year")
    fig = px.bar(agg, x="year", y="precip_mm", title=title, labels={"year": "Year", "precip_mm": "Precip (mm)"})
    fig.update_traces(marker_color=PALETTE["blue"])
    mean_val = float(agg["precip_mm"].mean())
    fig.add_hline(y=mean_val, line_dash="dot", line_color=PALETTE["muted"], annotation_text=f"Mean {mean_val:,.0f} mm")
    return fig, "ok"


def stress_days_figure(
    weather_seasonal: pd.DataFrame,
    unit_id: str | None = None,
    metric: str = "heat_days",
    title: str = "Heat-Stress Days (Tmax >= 32 °C)",
    y_label: str = "Days",
    color: str = "#b42318",
) -> tuple[go.Figure | None, str]:
    """Bar chart for heat_days, heavy_rain_days, or dry_spell_max_days."""
    sub = _filter_unit(weather_seasonal, unit_id)
    if sub.empty or metric not in sub.columns or sub[metric].notna().sum() == 0:
        return None, "no_data"
    agg = sub.groupby("year", as_index=False)[metric].mean().dropna(subset=[metric]).sort_values("year")
    if agg.empty:
        return None, "no_data"
    fig = px.bar(agg, x="year", y=metric, title=title, labels={"year": "Year", metric: y_label})
    fig.update_traces(marker_color=color)
    return fig, "ok"


def crop_composition_figure(
    crop_history: pd.DataFrame,
    unit_id: str | None = None,
    title: str = "Crop Composition by CDL Year",
) -> tuple[go.Figure | None, str]:
    """Stacked bar chart of CDL crop share by year."""
    sub = _filter_unit(crop_history, unit_id)
    if sub.empty or "crop_name" not in sub.columns or "share" not in sub.columns:
        return None, "no_data"
    agg = sub.groupby(["year", "crop_name"], as_index=False)["share"].mean()
    fig = px.bar(
        agg,
        x="year",
        y="share",
        color="crop_name",
        color_discrete_map=CROP_COLORS,
        title=title,
        labels={"year": "CDL Year", "share": "Area share", "crop_name": "Crop"},
        text_auto=".0%",
    )
    fig.update_yaxes(tickformat=".0%", range=[0, 1.05])
    return fig, "ok"


def rotation_heatmap_figure(
    crop_history: pd.DataFrame,
    title: str = "Dominant CDL Crop by Field & Year",
) -> tuple[go.Figure | None, str]:
    """Heatmap of dominant CDL crop across all fields and years."""
    if crop_history is None or crop_history.empty or "unit_id" not in crop_history.columns:
        return None, "no_data"
    dom = (
        crop_history.sort_values("share", ascending=False)
        .groupby(["unit_id", "year"], as_index=False)
        .first()
    )
    pivot = dom.pivot(index="unit_id", columns="year", values="crop_name")
    if pivot.empty:
        return None, "no_data"
    crops = sorted({str(v) for v in pivot.to_numpy().ravel() if pd.notna(v)})
    code = {c: i for i, c in enumerate(crops)}
    z = pivot.map(lambda v: code.get(str(v), np.nan)).to_numpy(dtype=float)
    colors = [CROP_COLORS.get(c, PALETTE["muted"]) for c in crops]
    colorscale = [[0.0, colors[0]], [1.0, colors[0]]] if len(crops) == 1 else [
        [i / (len(crops) - 1), col] for i, col in enumerate(colors)
    ]
    text = pivot.fillna("n/a").astype(str).to_numpy()
    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=[str(y) for y in pivot.columns],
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
    fig.update_layout(title=title, height=max(300, 26 * len(pivot)))
    return fig, "ok"


def ndvi_storyline_figure(
    ndvi_scenes: pd.DataFrame,
    unit_id: str,
    year: int,
    scenes_runtime: pd.DataFrame | None = None,
    weather_daily: pd.DataFrame | None = None,
    title: str | None = None,
) -> tuple[go.Figure | None, str]:
    """NDVI p25-p75 + mean storyline with optional runtime NDRE and real heat/dry-spell markers."""
    sub = _filter_unit(ndvi_scenes, unit_id)
    if sub.empty:
        return None, "no_data"
    sub["year"] = sub["year"].astype(int)
    sub = sub[sub["year"] == int(year)].copy()
    if sub.empty:
        return None, "no_data"
    sub["date"] = pd.to_datetime(sub["date"])
    sub = sub.sort_values("date")

    low_mask = sub["low_coverage"].fillna(False).astype(bool) if "low_coverage" in sub.columns else pd.Series(False, index=sub.index)
    usable = sub[~low_mask]
    low_cov = sub[low_mask]
    if usable.empty:
        return None, "no_data"

    fig = go.Figure()
    if "p75" in usable.columns and "p25" in usable.columns:
        fig.add_trace(go.Scatter(x=usable["date"], y=usable["p75"], mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip"))
        fig.add_trace(
            go.Scatter(
                x=usable["date"],
                y=usable["p25"],
                mode="lines",
                line=dict(width=0),
                fill="tonexty",
                fillcolor="rgba(27,127,59,0.18)",
                name="NDVI p25–p75",
            )
        )
    fig.add_trace(
        go.Scatter(
            x=usable["date"],
            y=usable["mean"],
            mode="lines+markers",
            name="NDVI mean",
            line=dict(color=PALETTE["green"], width=2.5),
        )
    )
    if not low_cov.empty:
        fig.add_trace(
            go.Scatter(
                x=low_cov["date"],
                y=low_cov["mean"],
                mode="markers",
                name="Low coverage (excluded)",
                marker=dict(symbol="circle-open", size=9, color=PALETTE["muted"]),
            )
        )

    if scenes_runtime is not None and not scenes_runtime.empty and "ndre" in scenes_runtime.columns:
        rt = scenes_runtime.copy()
        if "field_id" in rt.columns:
            rt = rt[rt["field_id"].astype(str) == str(unit_id)]
        rt["date"] = pd.to_datetime(rt["date"])
        rt = rt[rt["date"].dt.year == int(year)].dropna(subset=["ndre"]).sort_values("date")
        if not rt.empty:
            fig.add_trace(
                go.Scatter(
                    x=rt["date"],
                    y=rt["ndre"],
                    mode="lines+markers",
                    name="NDRE (runtime)",
                    line=dict(color=PALETTE["teal"], width=1.8, dash="dot"),
                )
            )

    if weather_daily is not None and not weather_daily.empty and "tmax" in weather_daily.columns:
        wd = weather_daily.copy()
        if "field_id" in wd.columns:
            wd = wd[wd["field_id"].astype(str) == str(unit_id)]
        wd["date"] = pd.to_datetime(wd["date"])
        wd = wd[wd["date"].dt.year == int(year)]
        heat_days = wd[wd["tmax"] >= 32.0]
        if not heat_days.empty:
            for dt in heat_days["date"].head(12):
                fig.add_vline(x=dt, line_width=1, line_dash="dot", line_color="rgba(180,35,24,0.35)")

    fig.update_layout(title=title or f"Sentinel NDVI Storyline · {unit_id} ({year})", yaxis=dict(range=[0, 1], title="Index"))
    return fig, "ok"


def ndvi_year_figure(
    ndvi_year_metrics: pd.DataFrame,
    unit_id: str | None = None,
    title: str = "Peak & Season-Mean NDVI by Year",
) -> tuple[go.Figure | None, str]:
    """Multi-year peak and season-mean NDVI trajectory."""
    sub = _filter_unit(ndvi_year_metrics, unit_id)
    if sub.empty or "ndvi_peak" not in sub.columns:
        return None, "no_data"
    agg = sub.groupby("year", as_index=False)[["ndvi_peak", "ndvi_season_mean"]].mean().sort_values("year")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=agg["year"], y=agg["ndvi_peak"], mode="lines+markers", name="Peak NDVI", line=dict(color=PALETTE["green"], width=2.5)))
    fig.add_trace(go.Scatter(x=agg["year"], y=agg["ndvi_season_mean"], mode="lines+markers", name="Season mean NDVI", line=dict(color=PALETTE["teal"], width=2, dash="dash")))
    fig.update_layout(title=title, yaxis=dict(range=[0, 1], title="NDVI"), xaxis=dict(dtick=1))
    return fig, "ok"


def cssi_figure(
    field_metrics: pd.DataFrame,
    title: str = "Cropping System Sustainability Index (CSSI)",
) -> tuple[go.Figure | None, str]:
    """Horizontal bar chart of CSSI across fields with 50/70 reference lines."""
    if field_metrics is None or field_metrics.empty or "cssi" not in field_metrics.columns:
        return None, "no_data"
    sub = field_metrics.dropna(subset=["cssi"]).sort_values("cssi")
    if sub.empty:
        return None, "no_data"
    fig = px.bar(
        sub,
        x="cssi",
        y="unit_id",
        orientation="h",
        color="cssi",
        color_continuous_scale="RdYlGn",
        range_color=[0, 100],
        title=title,
        labels={"cssi": "CSSI /100", "unit_id": ""},
    )
    fig.update_layout(coloraxis_showscale=False)
    fig.add_vline(x=50, line_dash="dot", line_color=PALETTE["muted"])
    fig.add_vline(x=70, line_dash="dot", line_color=PALETTE["green"])
    return fig, "ok"


def soil_health_figure(
    field_metrics: pd.DataFrame,
    title: str = "Soil Health Score (Covered Fields Only)",
) -> tuple[go.Figure | None, str]:
    """Horizontal bar chart of Soil Health Score for covered fields only."""
    if field_metrics is None or field_metrics.empty or "soil_health_score" not in field_metrics.columns:
        return None, "no_data"
    covered = field_metrics.dropna(subset=["soil_health_score"]).sort_values("soil_health_score")
    if covered.empty:
        return None, "no_data"
    status = "partial" if len(covered) < len(field_metrics) else "ok"
    fig = px.bar(
        covered,
        x="soil_health_score",
        y="unit_id",
        orientation="h",
        color="soil_health_score",
        color_continuous_scale="YlGn",
        range_color=[0, 100],
        title=title,
        labels={"soil_health_score": "Soil Health Score /100", "unit_id": ""},
    )
    fig.update_layout(coloraxis_showscale=False)
    return fig, status


def om_awc_scatter_figure(
    field_metrics: pd.DataFrame,
    title: str = "Soil Organic Matter vs. Available Water Capacity",
) -> tuple[go.Figure | None, str]:
    """Bubble scatter of OM% vs AWC (inches) for covered fields only."""
    if field_metrics is None or field_metrics.empty:
        return None, "no_data"
    needed = {"avg_om_pct", "total_aws_inches", "soil_health_score"}
    if not needed.issubset(field_metrics.columns):
        return None, "no_data"
    covered = field_metrics.dropna(subset=list(needed)).copy()
    if covered.empty:
        return None, "no_data"
    status = "partial" if len(covered) < len(field_metrics) else "ok"
    fig = px.scatter(
        covered,
        x="avg_om_pct",
        y="total_aws_inches",
        size="area_acres" if "area_acres" in covered.columns else None,
        color="soil_health_score",
        color_continuous_scale="YlGn",
        hover_name="display_name" if "display_name" in covered.columns else "unit_id",
        title=title,
        labels={"avg_om_pct": "Organic Matter (%)", "total_aws_inches": "Available Water Capacity (in)", "soil_health_score": "Soil Health"},
    )
    return fig, status


def soil_texture_figure(
    field_metrics: pd.DataFrame,
    title: str = "SSURGO Soil Texture (Sand / Silt / Clay %)",
) -> tuple[go.Figure | None, str]:
    """Stacked horizontal bar chart of Sand/Silt/Clay % for covered SSURGO fields."""
    if field_metrics is None or field_metrics.empty:
        return None, "no_data"
    if not {"avg_sand_pct", "avg_clay_pct"}.issubset(field_metrics.columns):
        return None, "no_data"
    covered = field_metrics.dropna(subset=["avg_sand_pct", "avg_clay_pct"]).copy()
    if covered.empty:
        return None, "no_data"
    covered["avg_silt_pct"] = (100.0 - covered["avg_sand_pct"] - covered["avg_clay_pct"]).clip(lower=0.0)
    long = covered.melt(
        id_vars=["unit_id"],
        value_vars=["avg_sand_pct", "avg_silt_pct", "avg_clay_pct"],
        var_name="Fraction",
        value_name="Percent",
    )
    long["Fraction"] = long["Fraction"].map({"avg_sand_pct": "Sand", "avg_silt_pct": "Silt", "avg_clay_pct": "Clay"})
    fig = px.bar(
        long,
        x="Percent",
        y="unit_id",
        color="Fraction",
        orientation="h",
        color_discrete_map={"Sand": "#e0a526", "Silt": "#9aa59c", "Clay": "#6d4c9f"},
        title=title,
        labels={"Percent": "% by weight", "unit_id": ""},
    )
    fig.update_xaxes(range=[0, 100])
    status = "partial" if len(covered) < len(field_metrics) else "ok"
    return fig, status


def soil_ph_cec_figure(
    field_metrics: pd.DataFrame,
    title: str = "Soil pH vs. CEC (Covered Fields Only)",
) -> tuple[go.Figure | None, str]:
    """Scatter of pH vs CEC with 6.0-7.0 optimal pH band highlighted."""
    if field_metrics is None or field_metrics.empty:
        return None, "no_data"
    if not {"avg_ph", "avg_cec"}.issubset(field_metrics.columns):
        return None, "no_data"
    covered = field_metrics.dropna(subset=["avg_ph", "avg_cec"]).copy()
    if covered.empty:
        return None, "no_data"
    fig = px.scatter(
        covered,
        x="avg_ph",
        y="avg_cec",
        hover_name="display_name" if "display_name" in covered.columns else "unit_id",
        title=title,
        labels={"avg_ph": "Soil pH", "avg_cec": "CEC (meq/100g)"},
    )
    fig.add_vrect(x0=6.0, x1=7.0, fillcolor="rgba(27,127,59,0.12)", line_width=0, annotation_text="Optimal pH 6.0–7.0")
    status = "partial" if len(covered) < len(field_metrics) else "ok"
    return fig, status
