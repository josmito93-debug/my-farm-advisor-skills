"""Unit tests for Phase 2 Pillar 2: Livestock & Pasture Management (Potreros)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PILLAR2_SRC = ROOT / "pasture-livestock-monitor" / "src"
for p in (ROOT, PILLAR2_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import pasture_metrics as pm


class TestPastureLivestockMonitor(unittest.TestCase):
    def setUp(self) -> None:
        self.fixtures_dir = ROOT / "examples" / "fixtures"
        self.paddocks_path = self.fixtures_dir / "pasture_paddocks_sample.geojson"
        self.ts_path = self.fixtures_dir / "pasture_timeseries_sample.csv"

    def test_forage_biomass_and_carrying_capacity_formulas(self) -> None:
        # Brachiaria at EVI=0.60, NDMI=0.30:
        # total_dm = 5200*0.60 + 1800*0.30 - 350 = 3120 + 540 - 350 = 3310.0 kg DM/ha
        # grazeable_dm = (3310 - 1400) * 0.65 = 1241.5 kg DM/ha
        bm = pm.estimate_forage_biomass_kg_dm_ha(0.60, 0.30, "Brachiaria brizantha")
        self.assertAlmostEqual(bm["total_dm_kg_ha"], 3310.0, places=1)
        self.assertAlmostEqual(bm["grazeable_dm_kg_ha"], 1241.5, places=1)

        # Carrying capacity for 4-day occupation at 13.5 kg DM/UGG/day = 1241.5 / 54.0 = 22.99 UGG/ha
        cap = pm.compute_carrying_capacity_ugg_ha(bm["grazeable_dm_kg_ha"], occupation_days=4.0)
        self.assertAlmostEqual(cap, 22.99, places=2)

    def test_evaluate_pasture_paddocks_and_alerts(self) -> None:
        bundle = pm.evaluate_pasture_paddocks(self.paddocks_path, self.ts_path)
        self.assertTrue(bundle.coverage_badge.is_complete)
        self.assertEqual(len(bundle.paddocks_summary), 6)
        # 6 paddocks * 5 dates = 30 scenes; 1 date (2025-07-20, 89.4% cloud-free) rejected across all 6 paddocks -> 24 accepted
        self.assertEqual(bundle.scene_gate.total_scenes, 30)
        self.assertEqual(bundle.scene_gate.accepted_scenes, 24)
        self.assertEqual(bundle.scene_gate.rejected_scenes, 6)

        by_id = bundle.paddocks_summary.set_index("paddock_id")
        self.assertEqual(by_id.loc["PAD-01", "rotation_status"], "READY_FOR_ROTATION")
        self.assertEqual(by_id.loc["PAD-02", "rotation_status"], "RECOVERING")
        self.assertEqual(by_id.loc["PAD-03", "rotation_status"], "READY_FOR_ROTATION")
        self.assertEqual(by_id.loc["PAD-04", "rotation_status"], "OVERGRAZED")

        # Inoculated paddocks must show higher mean forage biomass and recovery rate than untreated paddocks
        comp = bundle.treatment_comparison.set_index("treatment")
        self.assertGreater(
            float(comp.loc["innovatech_inoculated", "mean_total_dm_kg_ha"]),
            float(comp.loc["untreated", "mean_total_dm_kg_ha"]),
        )
        self.assertGreater(
            float(comp.loc["innovatech_inoculated", "mean_recovery_rate_kg_dm_ha_day"]),
            float(comp.loc["untreated", "mean_recovery_rate_kg_dm_ha_day"]),
        )


if __name__ == "__main__":
    unittest.main()
