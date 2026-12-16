"""Tests for map framing, satellite basemap layers, and 4326 raster overlays."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import geopandas as gpd
import numpy as np
from rasterio.transform import from_origin
from shapely.geometry import Point, box

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import map_helpers as mh


def _mercator_y(lat: float) -> float:
    return math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0))


def _all_in_view(gdf: gpd.GeoDataFrame, view: dict, width_px: int = 760, height_px: int = 430) -> bool:
    minx, miny, maxx, maxy = gdf.to_crs("EPSG:4326").total_bounds
    world = 256.0 * (2 ** view["zoom"])
    cx = (view["center"]["lon"] + 180.0) / 360.0 * world
    cy = (1.0 - _mercator_y(view["center"]["lat"]) / (2.0 * math.pi)) * world
    for lon in (minx, maxx):
        for lat in (miny, maxy):
            px = (lon + 180.0) / 360.0 * world
            py = (1.0 - _mercator_y(lat) / (2.0 * math.pi)) * world
            if abs(px - cx) > width_px / 2.0 + 1e-6 or abs(py - cy) > height_px / 2.0 + 1e-6:
                return False
    return True


class TestMapFraming(unittest.TestCase):
    def test_regional_fields_fit_inside_viewport(self) -> None:
        il = gpd.GeoDataFrame(
            {"id": ["a", "b", "c"]},
            geometry=[
                box(-88.06, 40.49, -88.04, 40.51),
                box(-87.72, 40.75, -87.70, 40.77),
                box(-87.53, 40.98, -87.51, 41.00),
            ],
            crs="EPSG:4326",
        )
        view = mh.fit_map_view(il)
        self.assertLessEqual(view["zoom"], 10)
        self.assertTrue(_all_in_view(il, view))

    def test_smaller_extent_gets_higher_zoom(self) -> None:
        single = gpd.GeoDataFrame(
            {"id": ["a"]},
            geometry=[box(-87.80, 40.50, -87.795, 40.503)],
            crs="EPSG:4326",
        )
        regional = gpd.GeoDataFrame(
            {"id": ["a", "b"]},
            geometry=[box(-87.85, 40.50, -87.84, 40.51), box(-87.60, 40.80, -87.59, 40.81)],
            crs="EPSG:4326",
        )
        self.assertGreater(mh.fit_map_view(single)["zoom"], mh.fit_map_view(regional)["zoom"])
        self.assertTrue(_all_in_view(single, mh.fit_map_view(single)))

    def test_single_point_is_supported(self) -> None:
        gdf = gpd.GeoDataFrame({"id": ["p"]}, geometry=[Point(-87.76, 40.75)], crs="EPSG:4326")
        view = mh.fit_map_view(gdf)
        self.assertAlmostEqual(view["center"]["lon"], -87.76, places=4)
        self.assertAlmostEqual(view["center"]["lat"], 40.75, places=4)
        self.assertGreaterEqual(view["zoom"], 12)
        self.assertLessEqual(view["zoom"], mh._MAX_ZOOM)

    def test_empty_gdf_returns_world_fallback(self) -> None:
        empty = gpd.GeoDataFrame({"id": []}, geometry=[], crs="EPSG:4326")
        view = mh.fit_map_view(empty)
        self.assertEqual(view["zoom"], 2)


class TestOverlays(unittest.TestCase):
    def test_satellite_layer_uses_esri_imagery(self) -> None:
        layers = mh.satellite_layers()
        self.assertEqual(len(layers), 1)
        self.assertEqual(layers[0]["sourcetype"], "raster")
        self.assertIn("World_Imagery", layers[0]["source"][0])
        self.assertIn("Esri", layers[0]["sourceattribution"])

    def test_ndvi_overlay_respects_mask_and_bounds(self) -> None:
        array = np.array([[0.2, 0.8], [0.6, 0.9]], dtype="float32")
        mask = np.array([[True, False], [True, True]])
        bounds = (-87.85, 40.76, -87.84, 40.77)
        layer = mh.ndvi_image_layer(array, bounds, mask=mask)
        self.assertIsNotNone(layer)
        self.assertEqual(layer["sourcetype"], "image")
        self.assertTrue(layer["source"].startswith("data:image/png;base64,"))
        coords = layer["coordinates"]
        self.assertEqual(coords[0], [-87.85, 40.77])
        self.assertEqual(coords[1], [-87.84, 40.77])
        self.assertEqual(coords[2], [-87.84, 40.76])
        self.assertEqual(coords[3], [-87.85, 40.76])
        # Decode the PNG and verify the masked-out pixel is fully transparent.
        import base64
        import io

        from PIL import Image

        raw = base64.b64decode(layer["source"].split(",", 1)[1])
        image = Image.open(io.BytesIO(raw)).convert("RGBA")
        width, height = image.size
        masked_pixel = image.getpixel((int(width * 0.75), int(height * 0.25)))
        valid_pixel = image.getpixel((int(width * 0.25), int(height * 0.25)))
        self.assertEqual(masked_pixel[3], 0)
        self.assertGreater(valid_pixel[3], 0)

    def test_ndvi_overlay_returns_none_without_valid_pixels(self) -> None:
        array = np.full((4, 4), np.nan, dtype="float32")
        self.assertIsNone(mh.ndvi_image_layer(array, (-87.85, 40.76, -87.84, 40.77)))
        array = np.full((4, 4), 0.5, dtype="float32")
        self.assertIsNone(mh.ndvi_image_layer(array, (-87.85, 40.76, -87.84, 40.77), mask=np.zeros((4, 4), dtype=bool)))

    def test_raster_bounds_reproject_utm_to_4326(self) -> None:
        transform = from_origin(428000.0, 4512600.0, 10.0, 10.0)
        bounds = mh.raster_bounds_4326("EPSG:32616", transform, (30, 30))
        minx, miny, maxx, maxy = bounds
        self.assertTrue(-89.0 < minx < maxx < -86.0)
        self.assertTrue(40.0 < miny < maxy < 41.5)

    def test_boundary_lines_include_ring_closure(self) -> None:
        gdf = gpd.GeoDataFrame({"id": ["a"]}, geometry=[box(-87.85, 40.76, -87.84, 40.77)], crs="EPSG:4326")
        lons, lats = mh.boundary_lines(gdf)
        self.assertEqual(len(lons), len(lats))
        self.assertIsNone(lons[-1])
        self.assertEqual(sum(1 for lon in lons if lon is not None), 5)

    def test_polygon_map_includes_missing_coverage_and_boundary_traces(self) -> None:
        gdf = gpd.GeoDataFrame(
            {"unit_id": ["f1", "f2"], "soil_health_score": [82.0, None]},
            geometry=[box(-87.85, 40.76, -87.84, 40.77), box(-87.84, 40.76, -87.83, 40.77)],
            crs="EPSG:4326",
        )
        fig = mh.polygon_map(gdf, "soil_health_score", "Soil Health")
        self.assertIsNotNone(fig)
        trace_names = [t.name for t in fig.data]
        self.assertIn("No coverage", trace_names)
        self.assertIn("Field boundary", trace_names)

    def test_i18n_en_es_key_parity(self) -> None:
        from core import i18n as tr

        en_keys = set(tr._STRINGS["en"].keys())
        es_keys = set(tr._STRINGS["es"].keys())
        self.assertEqual(en_keys, es_keys)


if __name__ == "__main__":
    unittest.main()
