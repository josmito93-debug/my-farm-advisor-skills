#!/usr/bin/env python3
"""Shared palette, Plotly template, and KPI card markup for the dashboard."""

from __future__ import annotations

from typing import Any

PALETTE = {
    "ink": "#14251d",
    "muted": "#5d6f65",
    "paper": "#f7f8f3",
    "panel": "#ffffff",
    "line": "#d9e1d8",
    "green": "#1b7f3b",
    "green_light": "#d8efdc",
    "teal": "#0f766e",
    "gold": "#b7791f",
    "orange": "#c05621",
    "red": "#b42318",
    "blue": "#2563eb",
    "purple": "#6d4c9f",
}

CROP_COLORS = {
    "Corn": "#e0a526",
    "Soybeans": "#2f8f46",
    "Grass/Pasture": "#7aa66a",
    "Forest": "#386641",
    "Open Water": "#4d8fc3",
    "Fallow/Idle": "#b9a88f",
    "Wheat": "#c98b3a",
    "Alfalfa": "#5f9e6e",
    "Other": "#9aa59c",
    "Unclassified / CDL not available": "#c9cec9",
}

METRIC_CHOICES = {
    "Area (acres)": ("area_acres", "Acres", "Viridis"),
    "Corn share, latest CDL": ("corn_share_latest", "Share", "YlOrBr"),
    "Cropping System Sustainability Index": ("cssi", "CSSI 0-100", "RdYlGn"),
    "Mean seasonal GDD": ("mean_gdd", "GDD", "YlOrRd"),
    "Mean seasonal precipitation": ("mean_precip", "mm", "Blues"),
    "Mean heat-stress days": ("mean_heat_days", "Days", "OrRd"),
    "Soil organic matter": ("avg_om_pct", "OM %", "YlGn"),
    "Soil health score": ("soil_health_score", "Score 0-100", "YlGn"),
    "Peak NDVI": ("ndvi_peak_mean", "NDVI", "Greens"),
}

CSS = f"""
<style>
  .block-container {{ padding-top: 2.0rem; padding-bottom: 3rem; max-width: 1500px; }}
  .gia-hero {{
      background: linear-gradient(135deg, {PALETTE['ink']} 0%, #244d38 62%, #3f6f4f 100%);
      color: #f7fbf5; border-radius: 18px; padding: 1.35rem 1.6rem 1.2rem 1.6rem;
      margin-bottom: 1.0rem; box-shadow: 0 12px 28px rgba(20, 37, 29, 0.16);
  }}
  .gia-hero h1 {{ margin: 0; font-size: 1.72rem; letter-spacing: -0.02em; }}
  .gia-hero p {{ margin: 0.35rem 0 0 0; color: #cfe2d2; font-size: 0.95rem; }}
  .gia-badges {{ margin-top: 0.7rem; display: flex; flex-wrap: wrap; gap: 0.4rem; }}
  .gia-badge {{
      display: inline-block; padding: 0.18rem 0.58rem; border-radius: 999px;
      background: rgba(255,255,255,0.13); border: 1px solid rgba(255,255,255,0.25);
      color: #eef7ec; font-size: 0.76rem; letter-spacing: 0.01em;
  }}
  .gia-badge.warn {{ background: rgba(224,165,38,0.18); border-color: rgba(224,165,38,0.45); color: #ffe9b0; }}
  .gia-kpi {{
      background: {PALETTE['panel']}; border: 1px solid {PALETTE['line']};
      border-radius: 14px; padding: 0.9rem 1.0rem 0.85rem 1.0rem; height: 100%;
      box-shadow: 0 3px 10px rgba(20, 37, 29, 0.05);
  }}
  .gia-kpi .label {{ color: {PALETTE['muted']}; font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.07em; }}
  .gia-kpi .value {{ color: {PALETTE['ink']}; font-size: 1.55rem; font-weight: 700; line-height: 1.18; margin-top: 0.25rem; }}
  .gia-kpi .sub {{ color: {PALETTE['muted']}; font-size: 0.78rem; margin-top: 0.22rem; }}
  .gia-kpi .accent {{ height: 4px; border-radius: 999px; margin-bottom: 0.55rem; }}
  .gia-note {{
      background: {PALETTE['green_light']}; border-left: 4px solid {PALETTE['green']};
      border-radius: 8px; padding: 0.75rem 0.95rem; color: {PALETTE['ink']}; font-size: 0.9rem;
  }}
  .gia-warn {{
      background: #fdf4df; border-left: 4px solid {PALETTE['gold']};
      border-radius: 8px; padding: 0.75rem 0.95rem; color: {PALETTE['ink']}; font-size: 0.9rem;
  }}
  .gia-section {{ margin-top: 0.6rem; margin-bottom: 0.2rem; color: {PALETTE['ink']}; font-size: 1.05rem; font-weight: 650; }}
  .gia-caption {{ color: {PALETTE['muted']}; font-size: 0.82rem; }}
  div[data-testid="stMetricValue"] {{ color: {PALETTE['ink']}; }}
  .stTabs [data-baseweb="tab-list"] {{ gap: 0.25rem; }}
  .stTabs [data-baseweb="tab"] {{ padding: 0.55rem 0.9rem; }}
  footer {{ visibility: hidden; }}
</style>
"""


def kpi_card(
    label: str,
    value: str,
    sub: str = "",
    accent: str = PALETTE["green"],
    help_text: str = "",
) -> str:
    title = f' title="{help_text}"' if help_text else ""
    return f"""
    <div class="gia-kpi"{title}>
      <div class="accent" style="background:{accent}"></div>
      <div class="label">{label}</div>
      <div class="value">{value}</div>
      <div class="sub">{sub}</div>
    </div>
    """


def badge(text: str, warn: bool = False) -> str:
    return f'<span class="gia-badge{" warn" if warn else ""}">{text}</span>'


def plotly_template() -> dict[str, Any]:
    return {
        "layout": {
            "colorway": [
                PALETTE["green"],
                PALETTE["gold"],
                PALETTE["teal"],
                PALETTE["orange"],
                PALETTE["blue"],
                PALETTE["purple"],
            ],
            "font": {"family": "Inter, system-ui, -apple-system, Segoe UI, sans-serif", "color": PALETTE["ink"]},
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
            "margin": {"l": 42, "r": 22, "t": 52, "b": 42},
            "xaxis": {"gridcolor": "#e6ebe4", "zerolinecolor": "#cfd8cc"},
            "yaxis": {"gridcolor": "#e6ebe4", "zerolinecolor": "#cfd8cc"},
            "legend": {"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "left", "x": 0},
        }
    }


def style_figure(figure: Any, height: int = 420, title: str | None = None) -> Any:
    figure.update_layout(template=plotly_template(), height=height)
    if title:
        figure.update_layout(title={"text": title, "x": 0.01, "xanchor": "left", "font": {"size": 17}})
    return figure
