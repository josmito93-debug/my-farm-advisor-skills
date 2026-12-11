"""Unit tests for Phase 2 Pillar 1: Biofertilizer Trial & ROI Intelligence."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PILLAR1_SRC = ROOT / "bio-input-intelligence" / "src"
for p in (ROOT, PILLAR1_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import roi_calculator as rc
import yield_eval as ye


class TestBioInputIntelligence(unittest.TestCase):
    def setUp(self) -> None:
        self.fixtures_dir = ROOT / "examples" / "fixtures"
        self.json_path = self.fixtures_dir / "yield_comparison_sample.json"
        self.geojson_path = self.fixtures_dir / "trial_zones_sample.geojson"

    def test_load_yield_comparison_cloud_gate_and_spatial_join(self) -> None:
        bundle = ye.load_yield_comparison(self.json_path, self.geojson_path)
        self.assertEqual(bundle.trial_id, "ITB-2025-MULTI-001")
        # 4 zones total, all 4 matched to EPSG:4326 boundaries
        self.assertEqual(len(bundle.zones_df), 4)
        self.assertEqual(len(bundle.zones_gdf), 4)
        self.assertTrue(bundle.coverage_badge.is_complete)
        # 2 scenes on 2025-07-02 had cloud_free_pct = 88.0 (< 95%) and must be rejected
        self.assertEqual(bundle.scene_gate.total_scenes, 18)
        self.assertEqual(bundle.scene_gate.accepted_scenes, 16)
        self.assertEqual(bundle.scene_gate.rejected_scenes, 2)
        # Check UTM area calculation was attached
        self.assertIn("area_ha", bundle.zones_gdf.columns)
        self.assertTrue((bundle.zones_gdf["area_ha"] > 0).all())

    def test_hand_checked_npk_offset_and_roi_math(self) -> None:
        bundle = ye.load_yield_comparison(self.json_path, self.geojson_path)
        roi = rc.evaluate_trial_roi(bundle)
        # Baseline NPK = 180 + 70 + 90 = 340 kg/ha
        # Treated NPK = 135 + 52.5 + 75 = 262.5 kg/ha
        # Offset = 77.5 kg/ha -> 77.5 / 340 = 22.79%
        self.assertAlmostEqual(roi.baseline_npk_total_kg_ha, 340.0, places=2)
        self.assertAlmostEqual(roi.treated_npk_total_kg_ha, 262.5, places=2)
        self.assertAlmostEqual(roi.synthetic_npk_offset_kg_ha, 77.5, places=2)
        self.assertAlmostEqual(roi.synthetic_npk_offset_pct, 22.79, places=2)

        # Fertilizer cost savings:
        # N: (180 - 135) * 1.20 = 54.00
        # P2O5: (70 - 52.5) * 1.35 = 23.625
        # K2O: (90 - 75) * 0.85 = 12.75
        # Total = 90.375 -> 90.38 USD/ha
        self.assertAlmostEqual(roi.fertilizer_cost_savings_usd_ha, 90.38, places=2)

        # Replicate 1 (corn): delta_yield = 12.90 - 11.65 = 1.25 t/ha * 210 = 262.50 USD/ha
        # Net margin rep 1 = 262.50 + 90.38 - 45.00 = 307.88 USD/ha
        rep1 = roi.replicate_economics.iloc[0]
        self.assertAlmostEqual(float(rep1["delta_yield_ton_ha"]), 1.25, places=2)
        self.assertAlmostEqual(float(rep1["net_margin_delta_usd_ha"]), 307.88, places=2)
        self.assertEqual(roi.stress_resilience_rating, "HIGH_STRESS_BUFFERING")


if __name__ == "__main__":
    unittest.main()
