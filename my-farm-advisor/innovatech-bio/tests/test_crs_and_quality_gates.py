"""Unit tests for Phase 1 CRS governance, optical scene quality gates, and fixture factory."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import crs_governance as crs_gov
from core import fixture_factory as ff
from core import quality_gates as qg


class TestCrsGovernance(unittest.TestCase):
    def test_utm_epsg_northern_and_southern_hemispheres(self) -> None:
        # Illinois (Iroquois County: lon -87.84, lat 40.76) -> UTM Zone 16N (32616)
        self.assertEqual(crs_gov.utm_epsg_for(-87.84, 40.76), 32616)
        # Iowa (Kossuth County: lon -94.20, lat 43.20) -> UTM Zone 15N (32615)
        self.assertEqual(crs_gov.utm_epsg_for(-94.20, 43.20), 32615)
        # Nebraska (York County: lon -97.60, lat 40.87) -> UTM Zone 14N (32614)
        self.assertEqual(crs_gov.utm_epsg_for(-97.60, 40.87), 32614)
        # Andean / Southern Hemisphere (Ecuador/Peru: lon -78.5, lat -1.5) -> UTM Zone 17S (32717)
        self.assertEqual(crs_gov.utm_epsg_for(-78.5, -1.5), 32717)
        # Colombian Andes (Caldas: lon -75.51, lat 5.07) -> UTM Zone 18N (32618)
        self.assertEqual(crs_gov.utm_epsg_for(-75.51, 5.07), 32618)

    def test_reject_non_4326_storage_crs(self) -> None:
        poly = Polygon([(500000, 4500000), (501000, 4500000), (501000, 4501000), (500000, 4501000)])
        gdf_utm = gpd.GeoDataFrame({"id": ["A"]}, geometry=[poly], crs="EPSG:32616")
        with self.assertRaises(ValueError):
            crs_gov.assert_storage_crs(gdf_utm)

    def test_metric_area_accuracy_against_known_utm_square(self) -> None:
        # Create an exact 500m x 400m rectangle in EPSG:32616 (200,000 m2 = 20.0 ha)
        poly_utm = Polygon([(428000, 4512000), (428500, 4512000), (428500, 4512400), (428000, 4512400)])
        gdf_4326 = gpd.GeoDataFrame({"id": ["Z1"]}, geometry=[poly_utm], crs="EPSG:32616").to_crs(epsg=4326)
        enriched = crs_gov.enrich_with_metric_geometry(gdf_4326)
        self.assertEqual(int(enriched.loc[0, "utm_epsg"]), 32616)
        self.assertAlmostEqual(float(enriched.loc[0, "area_ha"]), 20.0, delta=0.05)

    def test_per_feature_utm_across_il_ia_ne(self) -> None:
        il_utm = Polygon([(428000, 4512000), (428500, 4512000), (428500, 4512400), (428000, 4512400)])
        ne_utm = Polygon([(618000, 4524000), (618500, 4524000), (618500, 4524400), (618000, 4524400)])
        il_4326 = gpd.GeoSeries([il_utm], crs="EPSG:32616").to_crs("EPSG:4326").iloc[0]
        ne_4326 = gpd.GeoSeries([ne_utm], crs="EPSG:32614").to_crs("EPSG:4326").iloc[0]
        both = gpd.GeoDataFrame({"id": ["IL", "NE"]}, geometry=[il_4326, ne_4326], crs="EPSG:4326")
        enriched = crs_gov.enrich_with_metric_geometry(both)
        self.assertEqual(int(enriched.loc[0, "utm_epsg"]), 32616)
        self.assertEqual(int(enriched.loc[1, "utm_epsg"]), 32614)
        self.assertAlmostEqual(float(enriched.loc[0, "area_ha"]), 20.0, delta=0.05)
        self.assertAlmostEqual(float(enriched.loc[1, "area_ha"]), 20.0, delta=0.05)


class TestQualityGates(unittest.TestCase):
    def test_optical_cloud_gate_boundary_95_percent(self) -> None:
        scenes = pd.DataFrame(
            [
                {"paddock_id": "P1", "date": "2025-07-01", "ndvi": 0.62, "cloud_free_pct": 94.9},
                {"paddock_id": "P1", "date": "2025-07-10", "ndvi": 0.68, "cloud_free_pct": 95.0},
                {"paddock_id": "P1", "date": "2025-07-20", "ndvi": 0.74, "cloud_free_pct": 99.2},
            ]
        )
        res = qg.apply_optical_cloud_gate(scenes, id_col="paddock_id")
        self.assertEqual(res.total_scenes, 3)
        self.assertEqual(res.accepted_scenes, 2)
        self.assertEqual(res.rejected_scenes, 1)
        self.assertEqual(res.rejection_ledger[0]["date"], "2025-07-01")
        self.assertEqual(list(res.accepted["date"]), ["2025-07-10", "2025-07-20"])

    def test_coverage_badge_never_extrapolates_partial_coverage(self) -> None:
        partial = qg.build_coverage_badge(
            domain="Drone VRT",
            covered_ids=["F1", "F2"],
            total_ids=["F1", "F2", "F3", "F4", "F5"],
            unit_label="fields",
        )
        self.assertFalse(partial.is_complete)
        self.assertEqual(partial.status_level, "PARTIAL")
        self.assertEqual(partial.coverage_pct, 40.0)
        self.assertIn("do not extrapolate as farm-wide average", partial.format_badge())

        complete = qg.build_coverage_badge(
            domain="Bio Trial Zones",
            covered_ids=["Z1", "Z2", "Z3", "Z4"],
            total_ids=["Z1", "Z2", "Z3", "Z4"],
            unit_label="zones",
        )
        self.assertTrue(complete.is_complete)
        self.assertEqual(complete.status_level, "COMPLETE")


class TestFixtureFactory(unittest.TestCase):
    def test_committed_fixtures_exist_and_under_100kb(self) -> None:
        paths = ff.write_committed_fixtures()
        total_bytes = sum(p.stat().st_size for p in paths.values())
        self.assertLess(total_bytes, 100_000)
        for p in paths.values():
            self.assertTrue(p.exists())

    def test_synthetic_drone_rasters_in_tempdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            files = ff.create_synthetic_drone_rasters(Path(tmp), size=32)
            for key in ("dtm", "dsm", "ndvi", "ndre", "gndvi", "rgb"):
                self.assertTrue(files[key].exists())


if __name__ == "__main__":
    unittest.main()
