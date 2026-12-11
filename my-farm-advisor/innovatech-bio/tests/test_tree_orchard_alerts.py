"""Unit tests for Phase 3 Pillar 3: Tree & Orchard Early-Warning Alerts."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PILLAR3_SRC = ROOT / "tree-orchard-alerts" / "src"
for p in (ROOT, PILLAR3_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import orchard_alerts as oa


class TestTreeOrchardAlerts(unittest.TestCase):
    def setUp(self) -> None:
        self.fix = ROOT / "examples" / "fixtures"
        self.bundle = oa.evaluate_orchard_alerts(
            self.fix / "orchard_blocks_sample.geojson",
            self.fix / "orchard_timeseries_sample.csv",
        )

    def test_scene_gate_and_coverage(self) -> None:
        # 6 units * 6 dates = 36 rows; one date (2025-06-30, 91.0% cloud-free) rejected for all 6
        self.assertEqual(self.bundle.scene_gate.total_scenes, 36)
        self.assertEqual(self.bundle.scene_gate.accepted_scenes, 30)
        self.assertEqual(self.bundle.scene_gate.rejected_scenes, 6)
        self.assertTrue(self.bundle.coverage_badge.is_complete)

    def test_severity_classification_and_pins(self) -> None:
        df = self.bundle.alerts_df
        self.assertEqual(len(df), 3)
        by_unit = df.set_index("unit_id")

        self.assertEqual(by_unit.loc["ORCH-CRN-102", "severity"], "CRITICAL")
        self.assertLessEqual(float(by_unit.loc["ORCH-CRN-102", "z_ndre"]), -2.5)
        self.assertIn("consortium", by_unit.loc["ORCH-CRN-102", "recommended_intervention"].lower())

        self.assertEqual(by_unit.loc["ORCH-BLK-02", "severity"], "WATCH")
        self.assertEqual(by_unit.loc["ORCH-CRN-103", "severity"], "LOW")

        # Healthy units must not emit alerts
        self.assertNotIn("ORCH-BLK-01", by_unit.index)
        self.assertNotIn("ORCH-CRN-101", by_unit.index)
        self.assertNotIn("ORCH-CRN-104", by_unit.index)

    def test_geojson_pins_are_georeferenced(self) -> None:
        gj = self.bundle.alerts_geojson()
        self.assertEqual(len(gj["features"]), 3)
        for feature in gj["features"]:
            self.assertEqual(feature["geometry"]["type"], "Point")
            lon, lat = feature["geometry"]["coordinates"]
            self.assertTrue(-180 <= lon <= 180)
            self.assertTrue(-90 <= lat <= 90)
            self.assertIn(feature["properties"]["severity"], {"LOW", "WATCH", "CRITICAL"})


if __name__ == "__main__":
    unittest.main()
