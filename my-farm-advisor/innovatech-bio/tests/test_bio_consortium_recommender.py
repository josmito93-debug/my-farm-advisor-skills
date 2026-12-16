"""Unit tests for Biological Consortium Recommender per VRT Zone."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import geopandas as gpd
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DRONE_SRC = ROOT / "drone-analytics-pipeline" / "src"
for p in (ROOT, DRONE_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import bio_consortium_recommender as bcr  # noqa: E402
import drone_ingest as di  # noqa: E402
import micro_topography as mt  # noqa: E402
import vrt_prescription as vp  # noqa: E402
from core import fixture_factory as ff  # noqa: E402


class TestBioConsortiumRecommender(unittest.TestCase):
    def test_distinct_profiles_and_priorities(self) -> None:
        df = pd.DataFrame(
            [
                {"zone_id": "Z1", "rate_l_ha": 40.0, "vigor_idx": 0.35, "mean_ndre": 0.25, "twi": 6.0},
                {"zone_id": "Z2", "rate_l_ha": 30.0, "vigor_idx": 0.55, "mean_ndre": 0.38, "twi": 9.5},
                {"zone_id": "Z3", "rate_l_ha": 25.0, "vigor_idx": 0.70, "mean_ndre": 0.28, "twi": 6.2},
                {"zone_id": "Z4", "rate_l_ha": 15.0, "vigor_idx": 0.78, "mean_ndre": 0.45, "twi": 5.5},
            ]
        )
        out = bcr.recommend_consortium_for_zones(df, cssi=72.0)
        self.assertEqual(out.loc[0, "consortium_profile"], "stress-resilience")
        self.assertEqual(out.loc[0, "priority"], "HIGH")
        self.assertEqual(out.loc[1, "consortium_profile"], "root-protection")
        self.assertEqual(out.loc[1, "priority"], "HIGH")
        self.assertEqual(out.loc[2, "consortium_profile"], "nutrient-mobilizing")
        self.assertEqual(out.loc[2, "priority"], "MEDIUM")
        self.assertIn("low NDRE", str(out.loc[2, "rationale"]))
        self.assertEqual(out.loc[3, "consortium_profile"], "maintenance")
        self.assertEqual(out.loc[3, "priority"], "LOW")

    def test_priority_ordering_and_heat_moisture_flags(self) -> None:
        df = pd.DataFrame(
            [
                {"zone_id": "Z_LOW", "rate_l_ha": 15.0, "vigor_idx": 0.80, "mean_ndre": 0.45, "mean_twi": 5.0},
                {"zone_id": "Z_MED", "rate_l_ha": 22.0, "vigor_idx": 0.55, "mean_ndre": 0.35, "mean_twi": 6.0},
                {"zone_id": "Z_HIGH", "rate_l_ha": 20.0, "vigor_idx": 0.70, "mean_ndre": 0.40, "mean_twi": 6.0, "moisture_stress": True},
            ]
        )
        rec = bcr.recommend_consortium_for_zones(df, cssi=70.0)
        ordered = bcr.sort_zones_by_priority(rec)
        self.assertEqual(ordered["priority"].tolist(), ["HIGH", "MEDIUM", "LOW"])
        self.assertEqual(ordered.loc[0, "zone_id"], "Z_HIGH")
        self.assertEqual(ordered.loc[0, "consortium_profile"], "stress-resilience")
        self.assertIn("moisture deficit active", str(ordered.loc[0, "rationale"]))

    def test_missing_data_handling_never_guesses_high_vigor(self) -> None:
        partial_df = pd.DataFrame([{"zone_id": "Z1", "rate_l_ha": 58.0, "vigor_idx": 0.30}])
        partial_out = bcr.recommend_consortium_for_zones(partial_df, max_rate_l_ha=60.0)
        self.assertEqual(float(partial_out.loc[0, "recommended_rate_l_ha"]), 60.0)
        self.assertIn("NDRE unavailable", str(partial_out.loc[0, "rationale"]))
        self.assertIn("TWI unavailable", str(partial_out.loc[0, "rationale"]))
        self.assertIn("CSSI unavailable", str(partial_out.loc[0, "rationale"]))

        empty_layers_df = pd.DataFrame([{"zone_id": "Z_NONE", "rate_l_ha": 24.0}])
        empty_out = bcr.recommend_consortium_for_zones(empty_layers_df)
        self.assertEqual(empty_out.loc[0, "priority"], "MEDIUM")
        self.assertEqual(float(empty_out.loc[0, "recommended_rate_l_ha"]), 24.0)
        self.assertIn("Baseline VRT rate preserved", str(empty_out.loc[0, "rationale"]))
        self.assertIn("vigor/NDVI unavailable", str(empty_out.loc[0, "rationale"]))

    def test_vrt_prescription_k3_to_5_and_export_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            paths = ff.create_synthetic_drone_rasters(tmp / "rasters")
            stack = di.load_drone_stack(paths)
            topo = mt.analyze_micro_topography(
                stack.arrays["dsm"], stack.arrays["dtm"], stack.arrays.get("ndvi"), stack.mask, stack.resolution_m
            )
            for k in (3, 4, 5):
                presc = vp.build_vrt_prescription(stack, topo, k=k, export_formats=())
                enriched = bcr.recommend_consortium_for_zones(presc.zones_gdf, cssi=68.0)
                self.assertEqual(len(enriched), k)
                presc.zones_gdf = enriched
                exported = vp.export_vrt_prescription(presc, tmp / f"out_{k}", formats=("csv", "gpkg"))
                csv_df = pd.read_csv(exported["csv"])
                gpkg_gdf = gpd.read_file(exported["gpkg"], layer="vrt_zones")
                for col in ("consortium_profile", "priority", "recommended_rate_l_ha", "rationale"):
                    self.assertIn(col, csv_df.columns)
                    self.assertIn(col, gpkg_gdf.columns)


if __name__ == "__main__":
    unittest.main()
