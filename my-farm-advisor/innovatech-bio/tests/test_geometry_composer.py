"""Tests for UTM-first polygon composition and geometry_kind tagging."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import geometry_composer as gc


class TestGeometryComposer(unittest.TestCase):
    def setUp(self) -> None:
        # Bowtie (self-intersecting) polygon to verify make_valid repair
        bowtie = Polygon([(-87.85, 40.76), (-87.84, 40.77), (-87.85, 40.77), (-87.84, 40.76)])
        valid_box = Polygon([(-87.84, 40.76), (-87.83, 40.76), (-87.83, 40.77), (-87.84, 40.77)])
        self.gdf = gpd.GeoDataFrame(
            {"paddock_id": ["P1", "P2"], "thermal_comfort_score": [78.0, None]},
            geometry=[bowtie, valid_box],
            crs="EPSG:4326",
        )

    def test_validate_and_compose_paddocks_with_refuges(self) -> None:
        refuges = pd.DataFrame([{"paddock_id": "P1"}])
        out = gc.compose_paddocks(self.gdf, refuges_df=refuges, metric_col="thermal_comfort_score")
        self.assertTrue(out.geometry.is_valid.all())
        self.assertIn("refuge_zone", set(out["geometry_kind"]))
        p2 = out[(out["paddock_id"] == "P2") & (out["geometry_kind"] == "zone")].iloc[0]
        self.assertFalse(bool(p2["has_coverage"]))

    def test_alert_buffers_clipped_to_boundary(self) -> None:
        alerts = pd.DataFrame([{"unit_id": "P2", "severity": "CRITICAL", "lon": -87.835, "lat": 40.765}])
        buf = gc.compose_alert_buffers(alerts, boundary_gdf=self.gdf[self.gdf["paddock_id"] == "P2"])
        self.assertEqual(len(buf), 1)
        self.assertEqual(buf.iloc[0]["geometry_kind"], "alert_buffer")
        self.assertEqual(float(buf.iloc[0]["buffer_radius_m"]), 50.0)
        raw = json.loads(gc.to_geojson_bytes(buf).decode("utf-8"))
        self.assertEqual(len(raw["features"]), 1)
        self.assertTrue(bool(buf.iloc[0]["is_estimated"]))
        self.assertEqual(len(buf["feature_id"].unique()), 1)

    def test_per_feature_utm_area_across_states(self) -> None:
        il = Polygon([(-87.85, 40.76), (-87.84, 40.76), (-87.84, 40.77), (-87.85, 40.77)])
        ne = Polygon([(-97.60, 40.86), (-97.59, 40.86), (-97.59, 40.87), (-97.60, 40.87)])
        multi_state = gpd.GeoDataFrame(
            {"unit_id": ["IL-1", "NE-1"]},
            geometry=[il, ne],
            crs="EPSG:4326",
        )
        out = gc.compose_fields(multi_state, source_layer="multi_state")
        self.assertEqual(len(out["feature_id"].unique()), 2)
        self.assertFalse(bool(out["is_estimated"].any()))
        self.assertTrue((out["area_ha"] > 50.0).all())


if __name__ == "__main__":
    unittest.main()
