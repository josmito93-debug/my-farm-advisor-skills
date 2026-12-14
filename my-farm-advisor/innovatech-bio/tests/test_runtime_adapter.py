"""Tests for the real runtime data adapter (mock runtime + optional live check)."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import from_bounds
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import os

from core import runtime_adapter as ra


def _write_raster(path: Path, array: np.ndarray, crs: str, bounds: tuple[float, float, float, float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    height, width = array.shape
    transform = from_bounds(*bounds, width, height)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=np.nan,
    ) as dst:
        dst.write(array.astype("float32"), 1)


def build_mock_runtime(base: Path) -> Path:
    root = base / "data-pipeline"
    farm = root / "growers" / "test-grower" / "farms" / "test-farm"
    (farm / "boundary").mkdir(parents=True, exist_ok=True)
    (farm / "derived" / "tables").mkdir(parents=True, exist_ok=True)
    (root / "growers" / "test-grower").mkdir(parents=True, exist_ok=True)

    (root / "growers" / "test-grower" / "grower.json").write_text(json.dumps({"display_name": "Test Grower"}))
    (farm / "farm.json").write_text(json.dumps({"display_name": "Test Farm", "state": "IL"}))

    fields = gpd.GeoDataFrame(
        {
            "field_id": ["test-f1", "test-f2"],
            "state_fips": ["17", "17"],
            "county_name": ["Iroquois", "Iroquois"],
            "area_acres": [100.0, 120.0],
        },
        geometry=[
            Polygon([(-87.85, 40.76), (-87.848, 40.76), (-87.848, 40.762), (-87.85, 40.762)]),
            Polygon([(-87.848, 40.76), (-87.846, 40.76), (-87.846, 40.762), (-87.848, 40.762)]),
        ],
        crs="EPSG:4326",
    )
    fields.to_file(farm / "boundary" / "field_boundaries.geojson", driver="GeoJSON")

    # Weather: a hot June window plus a cool spring day.
    rows = []
    for date in pd.date_range("2024-06-15", periods=9, freq="D"):
        for fid in ("test-f1", "test-f2"):
            rows.append(
                {
                    "field_id": fid,
                    "lat": 40.761,
                    "lon": -87.849,
                    "date": date.strftime("%Y-%m-%d"),
                    "T2M": 30.0,
                    "T2M_MAX": 35.0,
                    "T2M_MIN": 24.0,
                    "PRECTOTCORR": 0.0,
                    "ALLSKY_SFC_SW_DWN": 20.0,
                    "RH2M": 62.0,
                    "WS10M": 3.0,
                }
            )
    pd.DataFrame(rows).to_csv(farm / "derived" / "tables" / "test_farm_weather_2021_2025.csv", index=False)

    pd.DataFrame(
        [
            {"field_id": "test-f1", "avg_om_pct": 3.1, "avg_ph": 6.4, "total_aws_inches": 1.8, "avg_cec": 18.0, "dominant_soil": "Drummer", "drainage_class": "Well drained", "erosion_risk": "low"}
        ]
    ).to_csv(farm / "derived" / "tables" / "test_farm_ssurgo_summary.csv", index=False)

    pd.DataFrame(
        [
            {"field_id": fid, "year": 2023, "crop_code": 1, "crop_name": "Corn", "pixel_count": 100, "pct": 100.0, "crop_source": "cdl"}
            for fid in ("test-f1", "test-f2")
        ]
    ).to_csv(farm / "derived" / "tables" / "test_farm_cdl_2019_2023_full_composition.csv", index=False)

    # NDVI for f1: three accepted scenes + one cloudy scene (rejected).
    scene_specs = [
        ("2024-06-01", 2.0, 0.45),
        ("2024-07-01", 2.0, 0.78),
        ("2024-08-01", 3.0, 0.66),
        ("2024-08-15", 88.0, 0.60),
    ]
    scenes = []
    bounds = (-87.85, 40.76, -87.848, 40.762)
    for date, cloud, value in scene_specs:
        stamp = date.replace("-", "")
        tif = farm / "fields" / "test-f1" / "satellite" / "sentinel" / f"sentinel_{stamp}" / f"sentinel_{stamp}_ndvi.tif"
        _write_raster(tif, np.full((8, 8), value), "EPSG:4326", bounds)
        scenes.append(
            {
                "scene_date": date,
                "cloud_cover": cloud,
                "ndvi_tif": str(tif.relative_to(root)),
            }
        )
    manifest = {"dataset_name": "sentinel", "years": [{"year": 2024, "scenes": scenes}]}
    manifest_path = farm / "fields" / "test-f1" / "satellite" / "sentinel" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest))

    # DEM for f1 (UTM 16N).
    dem_path = farm / "fields" / "test-f1" / "terrain" / "dem" / "dem_clipped.tif"
    yy, xx = np.mgrid[0:30, 0:30]
    dem = (200.0 + 2.0 * xx + 1.0 * yy).astype("float32")
    _write_raster(dem_path, dem, "EPSG:32616", (428000, 4512000, 428600, 4512600))
    return root


class TestRuntimeAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = build_mock_runtime(Path(cls._tmp.name))
        cls.bundle = ra.load_grower("test-grower", cls.root)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_discovery_and_boundaries(self) -> None:
        growers = ra.discover_growers(self.root)
        self.assertEqual([g["grower_slug"] for g in growers], ["test-grower"])
        self.assertEqual(len(self.bundle.fields), 2)
        self.assertEqual(self.bundle.fields.crs.to_epsg(), 4326)
        self.assertTrue((self.bundle.fields["area_ha"] > 0).all())

    def test_cloud_gate_and_vegetation_coverage(self) -> None:
        self.assertEqual(self.bundle.cloud_stats["total_scenes"], 4)
        self.assertEqual(self.bundle.cloud_stats["accepted_scenes"], 3)
        self.assertEqual(self.bundle.cloud_stats["rejected_scenes"], 1)
        self.assertEqual(self.bundle.coverage["vegetation"].covered_units, 1)
        self.assertEqual(self.bundle.coverage["vegetation"].total_units, 2)
        self.assertEqual(self.bundle.coverage["soil"].covered_units, 1)
        self.assertEqual(self.bundle.coverage["dem"].covered_units, 1)
        f1 = self.bundle.fields.set_index("field_id").loc["test-f1"]
        self.assertAlmostEqual(float(f1["latest_ndvi"]), 0.66, places=2)
        self.assertGreater(float(f1["twi_p95"]), 0.0)
        # The overlay raster must come from an accepted scene, never the cloudy 08-15 scene.
        latest = self.bundle.latest_ndvi_paths["test-f1"]
        self.assertIn("20240801", latest.name)

    def test_suite_builds_all_pillars(self) -> None:
        suite = ra.build_suite(self.bundle)
        self.assertEqual(len(suite.trial.zones_df), 2)
        self.assertGreaterEqual(suite.roi.matched_replicates, 1)
        self.assertFalse(pd.isna(suite.roi.net_margin_delta_usd_ha))
        self.assertEqual(len(suite.pasture.paddocks_summary), 1)
        self.assertIsNotNone(suite.thermal)
        self.assertTrue(suite.thermal.heat_wave)
        self.assertIsNotNone(suite.orchard)
        self.assertEqual(set(suite.coverage), {"soil", "vegetation", "dem", "weather"})

    def test_drone_stack_uses_real_geometry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            context = ra.build_drone_stack(self.bundle, "test-f1", tmp)
            self.assertTrue(context["real_dem"])
            self.assertTrue(context["real_ndvi"])
            stack = context["stack"]
            self.assertEqual(stack.crs, "EPSG:32616")
            self.assertGreater(int(stack.mask.sum()), 0)


class TestLiveRuntime(unittest.TestCase):
    @unittest.skipUnless(
        (Path(os.environ.get("DATA_PIPELINE_DATA_ROOT", Path.home() / "my-farm-advisor-runtime")) / "data-pipeline" / "growers").is_dir(),
        "runtime data root not available",
    )
    def test_live_il_grower_contract(self) -> None:
        root = Path(os.environ.get("DATA_PIPELINE_DATA_ROOT", Path.home() / "my-farm-advisor-runtime"))
        bundle = ra.load_grower("il-grower", root)
        self.assertEqual(len(bundle.fields), 10)
        self.assertEqual(bundle.coverage["soil"].covered_units, 3)
        self.assertEqual(bundle.coverage["vegetation"].covered_units, 3)
        self.assertEqual(bundle.coverage["dem"].covered_units, 3)
        suite = ra.build_suite(bundle)
        self.assertEqual(len(suite.pasture.paddocks_summary), 3)
        self.assertIsNotNone(suite.thermal)


if __name__ == "__main__":
    unittest.main()
