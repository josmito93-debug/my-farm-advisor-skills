#!/usr/bin/env python3
"""Run the InnovaTech Bio drone VRT demo end to end on synthetic rasters.

Usage:
    PY="${DATA_PIPELINE_DATA_ROOT:-$HOME/my-farm-advisor-runtime}/data-pipeline/.venv/bin/python"
    "${PY}" my-farm-advisor/innovatech-bio/drone-analytics-pipeline/src/run_vrt_demo.py \
        --output-dir my-farm-advisor/innovatech-bio/examples/output/vrt_demo
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

import drone_ingest as di
import micro_topography as mt
import vrt_prescription as vp

SUITE_DIR = Path(__file__).resolve().parents[2]
if str(SUITE_DIR) not in sys.path:
    sys.path.insert(0, str(SUITE_DIR))

from core import fixture_factory as ff  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, help="Folder for GPKG/SHP/ISO-XML exports.")
    parser.add_argument("--k", type=int, default=3, choices=(3, 4, 5), help="Number of management zones.")
    parser.add_argument("--size", type=int, default=56, help="Synthetic raster size in pixels.")
    args = parser.parse_args(argv)

    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="innovatech-bio-demo-") as tmp:
        rasters = ff.create_synthetic_drone_rasters(Path(tmp) / "rasters", size=args.size)
        stack = di.load_drone_stack(rasters)
        topo = mt.analyze_micro_topography(
            stack.arrays["dsm"],
            stack.arrays["dtm"],
            stack.arrays.get("ndvi"),
            stack.mask,
            stack.resolution_m,
        )
        prescription = vp.build_vrt_prescription(
            stack, topo, k=args.k, output_dir=output_dir,
            export_formats=("gpkg", "shp", "isoxml", "csv"),
        )

    print(f"CRS: {stack.crs} | pixel: {stack.resolution_m[0]:.2f} m")
    for key, value in topo.metrics.items():
        print(f"  {key}: {value}")
    print(prescription.zones_gdf.drop(columns=["geometry"], errors="ignore").to_string(index=False))
    print(f"exports: {', '.join(sorted(p.name for p in prescription.export_paths.values()))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
