"""Tests for unified Final Project + InnovaTech Bio data joins and exports."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import data_inspector as di_table
from core import final_project_adapter as fp_ad
from core import runtime_adapter as ra
from tests.test_runtime_adapter import build_mock_runtime


class TestUnifiedData(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls._tmp.name)
        cls.root = build_mock_runtime(tmp / "rt")
        cls.bundle = ra.load_grower("test-grower", cls.root)
        cls.suite = ra.build_suite(cls.bundle)

        fp_dir = tmp / "fp" / "test-grower"
        fp_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(
            [
                {
                    "field_key": "test-f1",
                    "display_name": "Field 1",
                    "cssi": 74.8,
                    "cssi_class": "Strong",
                    "soil_health_score": 81.2,
                    "soil_health_class": "Good",
                    "soil_available": True,
                    "ndvi_available": True,
                    "ndvi_season_mean": 0.62,
                    "mean_gdd": 1850.0,
                },
                {
                    "field_key": "test-f2",
                    "display_name": "Field 2",
                    "cssi": 68.0,
                    "cssi_class": "Moderate",
                    "soil_health_score": None,
                    "soil_health_class": "Not available",
                    "soil_available": False,
                    "ndvi_available": False,
                    "ndvi_season_mean": None,
                    "mean_gdd": 1840.0,
                },
            ]
        ).to_csv(fp_dir / "field_metrics.csv", index=False)
        (fp_dir / "kpi_summary.json").write_text(json.dumps({"kpis": {"fields": 2}, "coverage": {}}))
        cls.fp = fp_ad.load_final_project("test-grower", output_root=tmp / "fp")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_unified_master_table_and_geojson(self) -> None:
        master = di_table.build_master_table(
            self.suite.trial,
            self.suite.roi,
            self.suite.pasture,
            self.suite.thermal,
            self.suite.orchard,
            runtime_bundle=self.bundle,
            final_project=self.fp,
        )
        self.assertEqual(len(master), 2)
        self.assertIn("cssi", master.columns)
        self.assertIn("soil_health_score", master.columns)
        self.assertIn("thermal_comfort_score", master.columns)
        # test-f2 has no soil_health_score -> must remain NaN
        f2 = master[master["unit_id"] == "test-f2"].iloc[0]
        self.assertTrue(pd.isna(f2["soil_health_score"]))

        gj = json.loads(di_table.build_unified_geojson(master, runtime_bundle=self.bundle).decode("utf-8"))
        self.assertEqual(len(gj["features"]), 2)
        self.assertEqual(gj["features"][0]["properties"]["geometry_kind"], "zone")

        kpi = json.loads(
            di_table.build_kpi_summary_json(
                self.suite.trial,
                self.suite.roi,
                self.suite.pasture,
                self.suite.thermal,
                self.suite.orchard,
                master,
                runtime_bundle=self.bundle,
                final_project=self.fp,
            )
        )
        self.assertTrue(kpi["final_project"]["available"])
        self.assertEqual(kpi["final_project"]["soil_coverage"], "1/2")


if __name__ == "__main__":
    unittest.main()
