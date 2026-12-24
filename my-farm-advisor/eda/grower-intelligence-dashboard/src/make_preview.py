#!/usr/bin/env python3
"""Render a lightweight PNG preview of the grower dashboard.

The preview is a static matplotlib contact sheet used in the README. It is not
the dashboard itself; it shows the same data package and the same metrics.

    export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime
    PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
    "${PY}" my-farm-advisor/eda/grower-intelligence-dashboard/src/make_preview.py \
        --grower-slug il-grower \
        --output my-farm-advisor/eda/grower-intelligence-dashboard/examples/output/dashboard_preview_il-grower.png
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import grower_data as gd
import metrics as m
import theme


def build_preview(bundle: gd.GrowerBundle, output: Path) -> Path:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.edgecolor": "#cfd8cc",
            "axes.labelcolor": theme.PALETTE["ink"],
            "text.color": theme.PALETTE["ink"],
            "xtick.color": theme.PALETTE["muted"],
            "ytick.color": theme.PALETTE["muted"],
        }
    )
    figure = plt.figure(figsize=(14, 9.2), facecolor=theme.PALETTE["paper"])
    grid = figure.add_gridspec(2, 2, hspace=0.42, wspace=0.24, left=0.06, right=0.97, top=0.86, bottom=0.08)

    k = bundle.kpis
    figure.suptitle(
        f"Row Crop Intelligence Dashboard · {k['display_name']} ({k['state']})",
        x=0.06,
        y=0.965,
        ha="left",
        fontsize=18,
        fontweight="bold",
        color=theme.PALETTE["ink"],
    )
    figure.text(
        0.06,
        0.925,
        f"{k['county']} County · {k['fields']} fields · {k['total_acres']:,.1f} acres · "
        f"latest CDL {k['latest_cdl_year']} · {k['corn_share']:.1f}% corn / {k['soy_share']:.1f}% soybeans",
        ha="left",
        fontsize=10,
        color=theme.PALETTE["muted"],
    )

    # 1. Crop composition by year.
    ax = figure.add_subplot(grid[0, 0])
    composition = bundle.crop_history.copy()
    pivot = composition.pivot_table(index="year", columns="crop_name", values="share", aggfunc="sum").fillna(0)
    bottom = np.zeros(len(pivot))
    for crop in pivot.columns:
        values = pivot[crop].to_numpy()
        ax.bar(
            pivot.index.astype(str),
            values,
            bottom=bottom,
            label=crop,
            color=theme.CROP_COLORS.get(crop, theme.PALETTE["muted"]),
            edgecolor="white",
            linewidth=0.6,
        )
        bottom += values
    ax.set_ylim(0, 1.02)
    ax.set_ylabel("Area share")
    ax.set_title("Crop composition by CDL year")
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=3, frameon=False, fontsize=8)
    ax.grid(axis="y", color="#e6ebe4", linewidth=0.8)
    ax.set_axisbelow(True)

    # 2. GDD accumulation by year.
    ax = figure.add_subplot(grid[0, 1])
    daily = m.add_weather_metrics(bundle.weather)
    season = daily[(daily["doy"] >= m.SEASON_START_DOY) & (daily["doy"] <= m.SEASON_END_DOY)]
    gdd = season.groupby(["year", "doy"], as_index=False)["gdd"].mean()
    gdd["gdd_cum"] = gdd.groupby("year")["gdd"].cumsum()
    colors = ["#1b7f3b", "#0f766e", "#b7791f", "#c05621", "#6d4c9f"]
    for index, (year, group) in enumerate(gdd.groupby("year")):
        ax.plot(group["doy"], group["gdd_cum"], label=str(year), color=colors[index % len(colors)], linewidth=1.8)
    ax.set_title("Growing-degree-day accumulation (Apr 1–Sep 30)")
    ax.set_xlabel("Day of year")
    ax.set_ylabel("Cumulative GDD")
    ax.legend(loc="upper left", frameon=False, fontsize=8)
    ax.grid(color="#e6ebe4", linewidth=0.8)
    ax.set_axisbelow(True)

    # 3. CSSI by field.
    ax = figure.add_subplot(grid[1, 0])
    cssi = bundle.field_metrics.dropna(subset=["cssi"]).sort_values("cssi")
    bars = ax.barh(
        cssi["field_key"],
        cssi["cssi"],
        color=plt.cm.RdYlGn(cssi["cssi"] / 100.0),
        edgecolor="white",
        linewidth=0.5,
    )
    ax.axvline(50, color=theme.PALETTE["muted"], linestyle=":", linewidth=1)
    ax.axvline(70, color=theme.PALETTE["green"], linestyle=":", linewidth=1)
    ax.set_xlim(0, 100)
    ax.set_xlabel("CSSI /100")
    ax.set_title("Cropping System Sustainability Index")
    ax.tick_params(axis="y", labelsize=7)
    ax.grid(axis="x", color="#e6ebe4", linewidth=0.8)
    ax.set_axisbelow(True)
    for bar, value in zip(bars, cssi["cssi"]):
        ax.text(value + 1.5, bar.get_y() + bar.get_height() / 2, f"{value:.0f}", va="center", fontsize=7)

    # 4. Real field boundaries: county-scale locator + largest-field inset.
    ax = figure.add_subplot(grid[1, 1])
    geo = bundle.fields.copy()
    geo["cssi"] = geo["field_key"].map(
        bundle.field_metrics.set_index("field_key")["cssi"]
    )
    geo.plot(
        ax=ax,
        facecolor="#d9e1d8",
        edgecolor=theme.PALETTE["green"],
        linewidth=1.4,
        alpha=0.9,
    )
    scatter = ax.scatter(
        geo["centroid_lon"],
        geo["centroid_lat"],
        c=geo["cssi"],
        cmap="RdYlGn",
        vmin=0,
        vmax=100,
        s=np.clip(geo["area_acres"] / 3.0, 18, 260),
        edgecolor="white",
        linewidth=0.8,
        zorder=5,
    )
    ax.set_title("Real field boundaries: county locator + largest-field inset")
    ax.set_ylabel("Latitude")
    ax.tick_params(labelsize=7)
    ax.text(
        0.02,
        0.97,
        "Dots sized by acres, colored by CSSI (green = higher)",
        transform=ax.transAxes,
        fontsize=6.5,
        color=theme.PALETTE["muted"],
        va="top",
    )

    inset = ax.inset_axes([0.60, 0.02, 0.36, 0.36])
    largest = geo.nlargest(1, "area_acres")
    largest.plot(
        column="cssi",
        cmap="RdYlGn",
        vmin=0,
        vmax=100,
        linewidth=1.0,
        edgecolor="white",
        ax=inset,
    )
    inset.set_title("Largest field, true shape", fontsize=7, pad=2)
    inset.set_axis_off()

    figure.text(
        0.06,
        0.025,
        "Static preview from the same runtime data package as the Streamlit app. "
        "Soil and NDVI coverage are partial and shown explicitly in the app.",
        ha="left",
        fontsize=8,
        color=theme.PALETTE["muted"],
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output, dpi=150, facecolor=figure.get_facecolor(), bbox_inches="tight")
    plt.close(figure)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grower-slug", default="il-grower")
    parser.add_argument("--data-root", default=None)
    parser.add_argument(
        "--output",
        default="my-farm-advisor/eda/grower-intelligence-dashboard/examples/output/dashboard_preview_il-grower.png",
    )
    args = parser.parse_args()
    root = gd.resolve_pipeline_root(args.data_root)
    bundle = gd.load_grower(args.grower_slug, root)
    output = build_preview(bundle, Path(args.output).expanduser().resolve())
    print(f"wrote {output} ({output.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
