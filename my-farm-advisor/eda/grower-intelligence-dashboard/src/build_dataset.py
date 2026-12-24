#!/usr/bin/env python3
"""Build a portable grower intelligence data package from runtime artifacts.

The builder reads ``DATA_PIPELINE_DATA_ROOT`` (read-only) and writes CSV,
GeoJSON, JSON, and Markdown exports under ``--output-dir``. The Streamlit app
can either consume these exports or load the runtime directly.

Example
-------
    export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime
    PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
    "${PY}" my-farm-advisor/eda/grower-intelligence-dashboard/src/build_dataset.py \
        --grower-slug il-grower --grower-slug ia-grower --grower-slug ne-grower \
        --output-dir my-farm-advisor/eda/grower-intelligence-dashboard/examples/output
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

import grower_data as gd
import report as rp


def _clean_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _clean_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean_json(item) for item in value]
    if isinstance(value, float) and (pd.isna(value) or value in (float("inf"), float("-inf"))):
        return None
    if isinstance(value, (pd.Timestamp,)):
        return value.strftime("%Y-%m-%d")
    return value


def _round_numeric(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    for column in out.select_dtypes(include=["float", "float64"]).columns:
        out[column] = out[column].round(4)
    return out


def write_bundle(bundle: gd.GrowerBundle, output_dir: Path) -> dict[str, Path]:
    grower_dir = output_dir / bundle.slug
    grower_dir.mkdir(parents=True, exist_ok=True)

    metrics = _round_numeric(bundle.field_metrics)
    metrics.to_csv(grower_dir / "field_metrics.csv", index=False)
    bundle.seasonal.to_csv(grower_dir / "weather_seasonal.csv", index=False)
    bundle.crop_history.to_csv(grower_dir / "crop_history.csv", index=False)
    if not bundle.ndvi_scenes.empty:
        scenes = bundle.ndvi_scenes.copy()
        scenes["date"] = pd.to_datetime(scenes["date"]).dt.strftime("%Y-%m-%d")
        scenes = scenes.drop(columns=["path"], errors="ignore")
        scenes.to_csv(grower_dir / "ndvi_scenes.csv", index=False)
    if not bundle.ndvi_year_metrics.empty:
        bundle.ndvi_year_metrics.to_csv(grower_dir / "ndvi_year_metrics.csv", index=False)

    geojson_frame = bundle.fields.merge(
        metrics.drop(
            columns=[
                column
                for column in ("geometry", "farm_name", "grower_slug", "state", "county_name")
                if column in metrics.columns
            ]
        ),
        on="field_key",
        how="left",
        suffixes=("", "_metric"),
    )
    geojson_frame.to_file(grower_dir / "fields.geojson", driver="GeoJSON")

    kpi_payload = _clean_json(
        {
            "kpis": bundle.kpis,
            "coverage": bundle.coverage,
            "farms": bundle.farms,
            "warnings": bundle.warnings,
        }
    )
    (grower_dir / "kpi_summary.json").write_text(
        json.dumps(kpi_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (grower_dir / "interpretation.md").write_text(
        rp.build_interpretation(bundle), encoding="utf-8"
    )
    return {
        "field_metrics": grower_dir / "field_metrics.csv",
        "weather_seasonal": grower_dir / "weather_seasonal.csv",
        "crop_history": grower_dir / "crop_history.csv",
        "fields_geojson": grower_dir / "fields.geojson",
        "kpi_summary": grower_dir / "kpi_summary.json",
        "interpretation": grower_dir / "interpretation.md",
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-root",
        default=None,
        help="Runtime root; defaults to DATA_PIPELINE_DATA_ROOT.",
    )
    parser.add_argument(
        "--grower-slug",
        action="append",
        dest="grower_slugs",
        default=None,
        help="Grower slug to include; repeat for multiple growers (default: all).",
    )
    parser.add_argument(
        "--output-dir",
        default="examples/output",
        help="Directory for the portable data package (default: examples/output).",
    )
    parser.add_argument("--start-year", type=int, default=2021)
    parser.add_argument("--end-year", type=int, default=2025)
    parser.add_argument(
        "--skip-ndvi",
        action="store_true",
        help="Skip Sentinel NDVI raster processing (faster, but no canopy metrics).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    pipeline_root = gd.resolve_pipeline_root(args.data_root)
    available = [grower["slug"] for grower in gd.discover_growers(pipeline_root)]
    slugs = args.grower_slugs or available
    unknown = sorted(set(slugs).difference(available))
    if unknown:
        print(f"unknown grower slug(s): {', '.join(unknown)}", file=sys.stderr)
        print(f"available: {', '.join(available)}", file=sys.stderr)
        return 2

    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    bundles: list[gd.GrowerBundle] = []
    for slug in slugs:
        print(f"[build] {slug}", flush=True)
        bundle = gd.load_grower(
            slug,
            pipeline_root,
            start_year=args.start_year,
            end_year=args.end_year,
            include_ndvi=not args.skip_ndvi,
        )
        paths = write_bundle(bundle, output_dir)
        bundles.append(bundle)
        print(
            f"  fields={bundle.kpis['fields']} acres={bundle.kpis['total_acres']} "
            f"soil={bundle.kpis['soil_fields']} ndvi={bundle.kpis['ndvi_fields']} "
            f"-> {paths['field_metrics'].parent}",
            flush=True,
        )

    comparison = rp.grower_comparison(bundles)
    comparison.to_csv(output_dir / "kpi_summary_all_growers.csv", index=False)
    print(f"[build] wrote {output_dir / 'kpi_summary_all_growers.csv'}", flush=True)
    for _, row in comparison.iterrows():
        slug = row["grower_slug"]
        single_path = output_dir / f"kpi_summary_{slug}.csv"
        pd.DataFrame([row]).to_csv(single_path, index=False)
        print(f"[build] wrote {single_path}", flush=True)
    print(comparison.to_string(index=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
