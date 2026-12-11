"""Unit tests for Phase 3 Pillar 4: Drone Analytics & VRT Prescription Pipeline."""

from __future__ import annotations

import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PILLAR4_SRC = ROOT / "drone-analytics-pipeline" / "src"
for p in (ROOT, PILLAR4_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import drone_ingest as di
import micro_topography as mt
import vrt_prescription as vp
from core import fixture_factory as ff


class TestDroneAnalyticsPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmp.name)
        cls.raster_paths = ff.create_synthetic_drone_rasters(cls.tmp / "rasters", size=40)
        cls.stack = di.load_drone_stack(cls.raster_paths)
        cls.topo = mt.analyze_micro_topography(
            cls.stack.arrays["dsm"],
            cls.stack.arrays["dtm"],
            cls.stack.arrays.get("ndvi"),
            cls.stack.mask,
            cls.stack.resolution_m,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_stack_projected_to_local_utm(self) -> None:
        self.assertEqual(self.stack.crs, "EPSG:32616")
        self.assertEqual(self.stack.arrays["dsm"].shape, self.stack.arrays["dtm"].shape)
        self.assertEqual(self.stack.arrays["ndvi"].shape, self.stack.arrays["dsm"].shape)
        self.assertGreater(int(self.stack.mask.sum()), 0)

    def test_chm_and_topography_metrics(self) -> None:
        chm = self.topo.chm
        self.assertGreaterEqual(float(chm.min()), 0.0)
        self.assertGreater(float(chm.mean()), 0.1)
        self.assertTrue((self.topo.slope_deg >= 0).all())
        self.assertTrue((self.topo.slope_deg <= 90).all())
        metrics = self.topo.metrics
        self.assertGreater(metrics["stand_count"], 0)
        self.assertGreaterEqual(metrics["gap_fraction_pct"], 0.0)
        self.assertLessEqual(metrics["gap_fraction_pct"], 100.0)
        self.assertIn("mean_twi", metrics)
        self.assertIn("mean_slope_deg", metrics)

    def test_kmeans_zones_and_rate_inversion(self) -> None:
        prescription = vp.build_vrt_prescription(self.stack, self.topo, k=3, export_formats=("csv",))
        self.assertEqual(prescription.metrics["k"], 3)
        self.assertEqual(len(prescription.zones_gdf), 3)
        self.assertTrue((prescription.zones_gdf["rate_l_ha"] <= 25.0).all())
        self.assertTrue((prescription.zones_gdf["rate_l_ha"] >= 10.0).all())

        # Lowest-vigor zone must receive the highest bio rate
        lowest = prescription.zones_gdf.sort_values("vigor_idx").iloc[0]
        highest_rate = prescription.zones_gdf["rate_l_ha"].max()
        self.assertAlmostEqual(float(lowest["rate_l_ha"]), float(highest_rate), places=1)

    def test_gpkg_shapefile_and_iso_xml_exports(self) -> None:
        out = self.tmp / "exports"
        prescription = vp.build_vrt_prescription(self.stack, self.topo, k=4, output_dir=out)
        paths = prescription.export_paths
        for fmt in ("gpkg", "shp", "isoxml", "csv", "metadata"):
            self.assertIn(fmt, paths)
            self.assertTrue(paths[fmt].exists(), fmt)

        xml_text = paths["isoxml"].read_text(encoding="utf-8")
        root = ET.fromstring(xml_text)
        self.assertEqual(root.tag, "ISO11783_TaskData")
        self.assertIsNotNone(root.find("TSK/PZN"))
        self.assertEqual(len(root.findall("TSK/PDV")), 4)
        self.assertIn("ISO11783_TaskData", xml_text)

    def test_invalid_k_rejected(self) -> None:
        with self.assertRaises(ValueError):
            vp.build_vrt_prescription(self.stack, self.topo, k=6)


if __name__ == "__main__":
    unittest.main()
