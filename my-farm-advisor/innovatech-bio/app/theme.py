"""InnovaTech Bio AgriTech design system for Streamlit + Plotly.

Dark-slate interface, semantic color tokens, hero KPI cards, coverage pills,
decision banners, and a unified Plotly layout helper.
"""

from __future__ import annotations

from typing import Any, Iterable

import plotly.graph_objects as go


PALETTE: dict[str, str] = {
    "bg": "#0B1117",
    "surface": "#131C26",
    "surface_alt": "#0E1620",
    "border": "rgba(255,255,255,0.08)",
    "text": "#E6EDF3",
    "muted": "#8FA3B5",
    "emerald": "#10B981",
    "cyan": "#06B6D4",
    "amber": "#F59E0B",
    "coral": "#EF4444",
    "violet": "#8B5CF6",
}

# Continuous scales: low (warm/coral) -> high (cool/cyan).
COMFORT_SCALE = [[0.0, PALETTE["coral"]], [0.35, PALETTE["amber"]], [0.65, PALETTE["emerald"]], [1.0, PALETTE["cyan"]]]
SHADE_SCALE = [[0.0, PALETTE["coral"]], [0.5, PALETTE["amber"]], [1.0, PALETTE["emerald"]]]
MOISTURE_SCALE = [[0.0, PALETTE["bg"]], [0.5, PALETTE["emerald"]], [1.0, PALETTE["cyan"]]]
BIOMASS_SCALE = [[0.0, PALETTE["coral"]], [0.5, PALETTE["amber"]], [1.0, PALETTE["emerald"]]]
YIELD_SCALE = [[0.0, PALETTE["amber"]], [1.0, PALETTE["emerald"]]]
RATE_SCALE = [[0.0, PALETTE["cyan"]], [0.5, PALETTE["emerald"]], [1.0, PALETTE["amber"]]]

SEVERITY_COLORS = {
    "CRITICAL": PALETTE["coral"],
    "WATCH": PALETTE["amber"],
    "LOW": PALETTE["cyan"],
    "COMFORT": PALETTE["emerald"],
    "MILD_STRESS": PALETTE["amber"],
    "MODERATE_STRESS": "#F97316",
    "SEVERE_STRESS": PALETTE["coral"],
    "READY_FOR_ROTATION": PALETTE["emerald"],
    "RECOVERING": PALETTE["amber"],
    "OVERGRAZED": PALETTE["coral"],
}

FONT_STACK = (
    "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, "
    "'Helvetica Neue', Arial, sans-serif"
)


CSS = f"""
<style>
:root {{
  --itb-bg: {PALETTE['bg']};
  --itb-surface: {PALETTE['surface']};
  --itb-border: {PALETTE['border']};
  --itb-text: {PALETTE['text']};
  --itb-muted: {PALETTE['muted']};
  --itb-emerald: {PALETTE['emerald']};
  --itb-cyan: {PALETTE['cyan']};
  --itb-amber: {PALETTE['amber']};
  --itb-coral: {PALETTE['coral']};
}}

html, body, .stApp {{
  background:
    radial-gradient(1100px 500px at 12% -10%, rgba(16,185,129,0.10), transparent 60%),
    radial-gradient(900px 420px at 95% 0%, rgba(6,182,212,0.08), transparent 55%),
    var(--itb-bg);
  color: var(--itb-text);
  font-family: {FONT_STACK};
}}
.block-container {{ padding-top: 1.1rem; padding-bottom: 2.2rem; max-width: 1560px; }}
h1, h2, h3, h4, h5 {{ color: #F5F9FC; letter-spacing: -0.02em; }}
p, li, span, label, div {{ color: var(--itb-text); }}
a {{ color: var(--itb-cyan); }}

[data-testid="stSidebar"] {{
  background: {PALETTE['surface_alt']};
  border-right: 1px solid var(--itb-border);
}}
[data-testid="stSidebar"] * {{ color: #C7D5E2; }}
[data-testid="stSidebar"] h3 {{ color: #FFFFFF; }}

/* Tabs as a pill bar */
.stTabs [data-baseweb="tab-list"] {{
  gap: 6px; background: {PALETTE['surface_alt']}; padding: 6px;
  border-radius: 12px; border: 1px solid var(--itb-border);
}}
.stTabs [data-baseweb="tab"] {{
  border-radius: 8px; color: var(--itb-muted); font-weight: 600;
  padding: 8px 14px;
}}
.stTabs [data-baseweb="tab"]:hover {{ color: #FFFFFF; background: rgba(255,255,255,0.04); }}
.stTabs [aria-selected="true"] {{ background: #1B2735; color: #FFFFFF; }}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {{ display: none; }}

/* Cards, expanders, tables */
[data-testid="stPlotlyChart"] {{
  background: {PALETTE['surface']};
  border: 1px solid var(--itb-border);
  border-radius: 12px;
  padding: 8px 10px 4px 10px;
  box-shadow: 0 1px 2px rgba(0,0,0,0.25);
}}
[data-testid="stDataFrame"] {{
  border: 1px solid var(--itb-border); border-radius: 12px; overflow: hidden;
  background: {PALETTE['surface']};
}}
[data-testid="stExpander"] {{
  background: {PALETTE['surface']};
  border: 1px solid var(--itb-border) !important;
  border-radius: 12px !important;
}}
[data-testid="stExpander"] summary {{ color: #DCE7F1; font-weight: 600; }}
[data-testid="stVerticalBlockBorderWrapper"] {{
  background: {PALETTE['surface']};
  border: 1px solid var(--itb-border);
  border-radius: 12px;
}}

/* Inputs */
[data-baseweb="input"] input, [data-baseweb="select"] div, textarea {{
  background: {PALETTE['surface']} !important; color: var(--itb-text) !important;
  border-color: var(--itb-border) !important;
}}
[data-testid="stNumberInput"] input {{ color: var(--itb-text) !important; }}

/* Buttons */
.stButton > button, .stDownloadButton > button {{
  background: {PALETTE['emerald']}; color: #04140D; border: 0;
  border-radius: 10px; font-weight: 700; padding: 0.45rem 0.9rem;
}}
.stButton > button:hover, .stDownloadButton > button:hover {{
  background: #34D399; color: #04140D;
}}
.stDownloadButton > button {{ background: #1B2735; color: #DCE7F1; border: 1px solid var(--itb-border); }}
.stDownloadButton > button:hover {{ background: #243244; color: #FFFFFF; }}

/* Data-source toggle */
[data-testid="stRadio"] > div {{ gap: 6px; }}
[data-testid="stRadio"] label {{
  background: {PALETTE['surface']}; border: 1px solid var(--itb-border);
  border-radius: 999px; padding: 4px 12px; font-size: 0.8rem;
}}
[data-testid="stRadio"] label:has(input:checked) {{
  background: rgba(16,185,129,0.16); border-color: rgba(16,185,129,0.45);
  color: #A7F3D0;
}}

/* Segmented control as layer pills */
[data-testid="stSegmentedControl"] button {{
  background: {PALETTE['surface']}; color: var(--itb-muted);
  border: 1px solid var(--itb-border); border-radius: 999px; font-size: 0.8rem;
}}
[data-testid="stSegmentedControl"] button[aria-checked="true"] {{
  background: rgba(6,182,212,0.16); color: #A5F3FC; border-color: rgba(6,182,212,0.45);
}}

/* Custom components */
.itb-topbar {{
  display: flex; align-items: center; gap: 14px;
  padding: 12px 16px; border-radius: 14px;
  background: linear-gradient(120deg, rgba(19,28,38,0.95), rgba(14,22,32,0.95));
  border: 1px solid var(--itb-border);
}}
.itb-mark {{
  width: 38px; height: 38px; border-radius: 11px; flex: 0 0 38px;
  background: linear-gradient(135deg, {PALETTE['emerald']}, {PALETTE['cyan']});
  display: flex; align-items: center; justify-content: center;
  font-weight: 800; color: #04140D; font-size: 0.95rem;
}}
.itb-brand {{ font-size: 1.06rem; font-weight: 750; color: #FFFFFF; line-height: 1.15; }}
.itb-brand small {{ display: block; font-size: 0.72rem; font-weight: 500; color: var(--itb-muted); margin-top: 2px; }}
.itb-pill {{
  display: inline-flex; align-items: center; gap: 6px;
  padding: 4px 10px; margin: 2px 4px 2px 0; border-radius: 999px;
  font-size: 0.72rem; font-weight: 650; white-space: nowrap;
  background: rgba(16,185,129,0.12); color: #A7F3D0;
  border: 1px solid rgba(16,185,129,0.35);
}}
.itb-pill.cyan {{ background: rgba(6,182,212,0.12); color: #A5F3FC; border-color: rgba(6,182,212,0.35); }}
.itb-pill.amber {{ background: rgba(245,158,11,0.12); color: #FDE68A; border-color: rgba(245,158,11,0.35); }}
.itb-pill.coral {{ background: rgba(239,68,68,0.12); color: #FECACA; border-color: rgba(239,68,68,0.35); }}
.itb-pill.muted {{ background: rgba(255,255,255,0.05); color: #A9BAC9; border-color: var(--itb-border); }}

.itb-kpi {{
  background: {PALETTE['surface']};
  border: 1px solid var(--itb-border);
  border-radius: 12px; padding: 14px 16px 12px 16px; height: 100%;
  box-shadow: 0 1px 2px rgba(0,0,0,0.22);
}}
.itb-kpi-label {{ font-size: 0.76rem; font-weight: 650; color: var(--itb-muted); text-transform: uppercase; letter-spacing: 0.04em; }}
.itb-kpi-es {{ display: block; text-transform: none; letter-spacing: 0; font-weight: 500; font-size: 0.7rem; color: #6F8496; margin-top: 2px; }}
.itb-kpi-value {{ font-size: 1.72rem; font-weight: 780; color: #FFFFFF; line-height: 1.15; margin-top: 6px; }}
.itb-kpi-hint {{ font-size: 0.74rem; color: var(--itb-muted); margin-top: 4px; }}
.itb-delta {{
  display: inline-block; margin-top: 6px; padding: 2px 8px; border-radius: 999px;
  font-size: 0.72rem; font-weight: 700;
}}
.itb-delta.up {{ background: rgba(16,185,129,0.15); color: #6EE7B7; }}
.itb-delta.down {{ background: rgba(239,68,68,0.15); color: #FCA5A5; }}
.itb-delta.neutral {{ background: rgba(6,182,212,0.15); color: #A5F3FC; }}

.itb-decision {{
  border-radius: 12px; padding: 13px 16px; margin: 6px 0 14px 0;
  border: 1px solid var(--itb-border); border-left: 5px solid var(--itb-emerald);
  background: linear-gradient(100deg, rgba(16,185,129,0.10), rgba(19,28,38,0.96) 55%);
}}
.itb-decision.watch {{ border-left-color: var(--itb-amber); background: linear-gradient(100deg, rgba(245,158,11,0.10), rgba(19,28,38,0.96) 55%); }}
.itb-decision.critical {{ border-left-color: var(--itb-coral); background: linear-gradient(100deg, rgba(239,68,68,0.10), rgba(19,28,38,0.96) 55%); }}
.itb-decision.info {{ border-left-color: var(--itb-cyan); background: linear-gradient(100deg, rgba(6,182,212,0.10), rgba(19,28,38,0.96) 55%); }}
.itb-decision-title {{ font-size: 0.74rem; font-weight: 750; letter-spacing: 0.06em; text-transform: uppercase; color: var(--itb-muted); }}
.itb-decision-body {{ font-size: 0.95rem; font-weight: 550; color: #F2F7FB; margin-top: 4px; line-height: 1.45; }}
.itb-decision-es {{ font-size: 0.78rem; color: var(--itb-muted); margin-top: 4px; }}

.itb-section {{ display: flex; align-items: baseline; justify-content: space-between; margin: 10px 0 6px 0; }}
.itb-section h3 {{ margin: 0; font-size: 1.02rem; }}
.itb-section span {{ font-size: 0.76rem; color: var(--itb-muted); }}
.itb-note {{ font-size: 0.76rem; color: var(--itb-muted); }}
</style>
"""


def apply_layout(
    figure: go.Figure,
    height: int = 420,
    show_legend: bool = False,
    margin: dict[str, int] | None = None,
) -> go.Figure:
    """Apply the unified dark-slate Plotly layout."""
    figure.update_layout(
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT_STACK, color=PALETTE["text"], size=12),
        title=dict(font=dict(size=14, color="#F5F9FC")),
        margin=margin or dict(l=10, r=14, t=44, b=10),
        showlegend=show_legend,
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=PALETTE["muted"], size=11),
            orientation="h",
            yanchor="bottom",
            y=1.02,
            x=0,
        ),
        hoverlabel=dict(
            bgcolor=PALETTE["surface"],
            bordercolor=PALETTE["border"],
            font=dict(color=PALETTE["text"], size=12),
        ),
        xaxis=dict(gridcolor="rgba(255,255,255,0.06)", zeroline=False, linecolor="rgba(255,255,255,0.10)"),
        yaxis=dict(gridcolor="rgba(255,255,255,0.06)", zeroline=False, linecolor="rgba(255,255,255,0.10)"),
    )
    return figure


def kpi_card(
    label: str,
    value: str,
    hint: str = "",
    delta: str | None = None,
    tone: str = "neutral",
    spanish: str = "",
) -> str:
    """Return HTML for one hero KPI card."""
    delta_html = f'<span class="itb-delta {tone}">{delta}</span>' if delta else ""
    spanish_html = f'<span class="itb-kpi-es">{spanish}</span>' if spanish else ""
    hint_html = f'<div class="itb-kpi-hint">{hint}</div>' if hint else ""
    return (
        '<div class="itb-kpi">'
        f'<div class="itb-kpi-label">{label}{spanish_html}</div>'
        f'<div class="itb-kpi-value">{value}</div>'
        f"{delta_html}{hint_html}"
        "</div>"
    )


def render_kpis(cards: Iterable[dict[str, Any]]) -> None:
    """Render four (or fewer) hero KPI cards in equal columns."""
    import streamlit as st

    cards = list(cards)
    columns = st.columns(len(cards))
    for column, card in zip(columns, cards):
        with column:
            st.markdown(
                kpi_card(
                    label=card.get("label", ""),
                    value=card.get("value", "n/a"),
                    hint=card.get("hint", ""),
                    delta=card.get("delta"),
                    tone=card.get("tone", "neutral"),
                    spanish=card.get("spanish", ""),
                ),
                unsafe_allow_html=True,
            )


def banner(title: str, body: str, spanish: str = "", tone: str = "info") -> str:
    """Return HTML for the 'Today's field decision' banner."""
    spanish_html = f'<div class="itb-decision-es">{spanish}</div>' if spanish else ""
    return (
        f'<div class="itb-decision {tone}">'
        f'<div class="itb-decision-title">{title}</div>'
        f'<div class="itb-decision-body">{body}</div>'
        f"{spanish_html}</div>"
    )


def section(title: str, note: str = "") -> str:
    note_html = f"<span>{note}</span>" if note else ""
    return f'<div class="itb-section"><h3>{title}</h3>{note_html}</div>'


def pill(text: str, tone: str = "emerald") -> str:
    return f'<span class="itb-pill {tone}">{text}</span>'


def coverage_tone(status: str) -> str:
    return {
        "COMPLETE": "emerald",
        "PARTIAL": "amber",
        "UNAVAILABLE": "coral",
        "DEMO": "cyan",
    }.get(status, "muted")


def topbar_html(subtitle: str = "Precision Intelligence Suite") -> str:
    return (
        '<div class="itb-topbar">'
        '<div class="itb-mark">IB</div>'
        "<div>"
        '<div class="itb-brand">InnovaTech Bio<small>'
        f"{subtitle} · Biofertilizers, pastures, orchards & drone VRT"
        "</small></div>"
        "</div></div>"
    )
