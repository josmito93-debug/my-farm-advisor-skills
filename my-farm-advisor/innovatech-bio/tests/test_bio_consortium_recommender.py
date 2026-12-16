"""Unit tests for Biological Consortium Recommender per VRT Zone."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DRONE_SRC = ROOT / "drone-analytics-pipeline" / "src"
if str(DRONE_SRC) not in sys.path:
    sys.path.insert(0, str(DRONE_SRC))

import bio_consortium_recommender as bcr  # noqa: E402


class TestBioConsortiumRecommender(unittest.TestCase):
    def test_distinct_profiles_and_priorities(self) -> None:
        df = pd.DataFrame(
            [
                {"zone_id": "Z1", "rate_l_ha": 40.0, "vigor_idx": 0.35, "twi": 6.0},
                {"zone_id": "Z2", "rate_l_ha": 30.0, "vigor_idx": 0.55, "twi": 9.5},
                {"zone_id": "Z3", "rate_l_ha": 25.0, "vigor_idx": 0.58, "twi": 6.2},
                {"zone_id": "Z4", "rate_l_ha": 15.0, "vigor_idx": 0.78, "twi": 5.5},
            ]
        )
        out = bcr.recommend_consortium_for_zones(df, cssi=72.0)
        self.assertEqual(out.loc[0, "consortium_profile"], "stress-resilience")
        self.assertEqual(out.loc[0, "priority"], "HIGH")
        self.assertEqual(out.loc[1, "consortium_profile"], "root-protection")
        self.assertEqual(out.loc[1, "priority"], "HIGH")
        self.assertEqual(out.loc[2, "consortium_profile"], "nutrient-mobilizing")
        self.assertEqual(out.loc[2, "priority"], "MEDIUM")
        self.assertEqual(out.loc[3, "consortium_profile"], "maintenance")
        self.assertEqual(out.loc[3, "priority"], "LOW")

    def test_missing_data_noted_and_rate_bounded(self) -> None:
        df = pd.DataFrame([{"zone_id": "Z1", "rate_l_ha": 58.0, "vigor_idx": 0.30}])
        out = bcr.recommend_consortium_for_zones(df, max_rate_l_ha=60.0)
        self.assertEqual(float(out.loc[0, "recommended_rate_l_ha"]), 60.0)
        self.assertIn("TWI unavailable", str(out.loc[0, "rationale"]))
        self.assertIn("CSSI unavailable", str(out.loc[0, "rationale"]))

    def test_reads_vrt_mean_twi_column_and_persists_in_csv_export(self) -> None:
        df = pd.DataFrame([{"zone_id": "Z1", "rate_l_ha": 25.0, "vigor_idx": 0.60, "mean_twi": 9.4}])
        out = bcr.recommend_consortium_for_zones(df, cssi=74.0)
        self.assertEqual(out.loc[0, "consortium_profile"], "root-protection")
        self.assertNotIn("TWI unavailable", str(out.loc[0, "rationale"]))
        self.assertNotIn("CSSI unavailable", str(out.loc[0, "rationale"]))


if __name__ == "__main__":
    unittest.main()
