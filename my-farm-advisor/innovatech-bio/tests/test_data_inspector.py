"""Tests for consolidated multi-pillar data inspector and export helpers."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import data_inspector as di_table
from core import runtime_adapter as ra
from tests.test_runtime_adapter import build_mock_runtime


class TestDataInspector(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = build_mock_runtime(Path(cls._tmp.name))
        cls.bundle = ra.load_grower("test-grower", cls.root)
        cls.suite = ra.build_suite(cls.bundle)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_master_table_preserves_all_fields_and_nans(self) -> None:
        master = di_table.build_master_table(
            self.suite.trial,
            self.suite.roi,
            self.suite.pasture,
            self.suite.thermal,
            self.suite.orchard,
            runtime_bundle=self.bundle,
        )
        self.assertEqual(len(master), 2)
        self.assertIn("unit_id", master.columns)
        self.assertIn("thermal_comfort_score", master.columns)
        self.assertIn("yield_ton_ha", master.columns)
        # test-f2 has no NDVI/DEM, so thermal_comfort_score must remain NaN (not extrapolated).
        cov = di_table.compute_column_coverage(master).set_index("Metric")
        self.assertEqual(int(cov.loc["thermal_comfort_score", "Covered"]), 1)
        self.assertEqual(int(cov.loc["thermal_comfort_score", "Total"]), 2)

    def test_kpi_summary_json_is_valid(self) -> None:
        master = di_table.build_master_table(
            self.suite.trial,
            self.suite.roi,
            self.suite.pasture,
            self.suite.thermal,
            self.suite.orchard,
            runtime_bundle=self.bundle,
        )
        raw = di_table.build_kpi_summary_json(
            self.suite.trial,
            self.suite.roi,
            self.suite.pasture,
            self.suite.thermal,
            self.suite.orchard,
            master,
            runtime_bundle=self.bundle,
        )
        parsed = json.loads(raw)
        self.assertEqual(parsed["mode"], "runtime")
        self.assertEqual(parsed["total_units"], 2)
        self.assertIn("bio_input_roi", parsed)
        self.assertIn("coverage_badges", parsed)


if __name__ == "__main__":
    unittest.main()
