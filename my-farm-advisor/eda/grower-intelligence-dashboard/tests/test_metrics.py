#!/usr/bin/env python3
"""Unit tests for pure grower-intelligence metrics."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import metrics as m  # noqa: E402


class WeatherMetricTests(unittest.TestCase):
    def setUp(self) -> None:
        dates = pd.date_range("2023-04-01", periods=10, freq="D")
        self.weather = pd.DataFrame(
            {
                "field_id": ["field-a"] * 10,
                "date": dates,
                "T2M": [20.0] * 10,
                "T2M_MAX": [30.0] * 10,
                "T2M_MIN": [10.0] * 10,
                "PRECTOTCORR": [0.0, 0.0, 0.0, 30.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            }
        )

    def test_daily_gdd(self) -> None:
        frame = m.add_weather_metrics(self.weather)
        self.assertTrue((frame["gdd"] == 10.0).all())
        self.assertEqual(frame["doy"].iloc[0], 91)

    def test_seasonal_aggregation(self) -> None:
        seasonal = m.seasonal_weather(self.weather)
        self.assertEqual(len(seasonal), 1)
        row = seasonal.iloc[0]
        self.assertEqual(row["field_key"], "field-a")
        self.assertEqual(row["year"], 2023)
        self.assertEqual(row["days"], 10)
        self.assertAlmostEqual(row["gdd_total"], 100.0)
        self.assertAlmostEqual(row["precip_mm"], 30.0)
        self.assertEqual(row["heavy_rain_days"], 1)
        self.assertEqual(row["dry_spell_max_days"], 6)

    def test_dry_spell_resets(self) -> None:
        self.assertEqual(m.dry_spell_max([0.0, 0.0, 2.0, 0.0]), 2)
        self.assertEqual(m.dry_spell_max([]), 0)


class CropMetricTests(unittest.TestCase):
    def test_evenness(self) -> None:
        self.assertEqual(m.shannon_evenness(["Corn"]), 0.0)
        self.assertAlmostEqual(m.shannon_evenness(["Corn", "Soybeans"]), 1.0)
        self.assertLess(m.shannon_evenness(["Corn", "Corn", "Soybeans"]), 1.0)

    def test_cssi_continuous_corn(self) -> None:
        self.assertEqual(m.cssi_from_sequence(["Corn"] * 5), 0.0)

    def test_cssi_alternating(self) -> None:
        score = m.cssi_from_sequence(["Corn", "Soybeans", "Corn", "Soybeans", "Corn"])
        self.assertGreater(score, 70.0)
        self.assertLessEqual(score, 100.0)

    def test_cssi_perennial(self) -> None:
        self.assertIsNone(m.cssi_from_sequence(["Grass/Pasture"] * 5))

    def test_cssi_class(self) -> None:
        self.assertEqual(m.cssi_class(80), "Strong")
        self.assertEqual(m.cssi_class(60), "Moderate")
        self.assertEqual(m.cssi_class(20), "Low")
        self.assertEqual(m.cssi_class(None), "Perennial / not scored")

    def test_crop_composition(self) -> None:
        cdl = pd.DataFrame(
            {
                "field_id": ["OSM_1", "OSM_1", "OSM_1"],
                "year": [2023, 2023, 2023],
                "crop_name": ["Corn", "Soybeans", "Other"],
                "pixel_count": [70, 30, 10],
                "pct": [0.7, 0.3, 0.1],
            }
        )
        composition = m.crop_composition(cdl)
        self.assertEqual(set(composition["field_key"]), {"osm-1"})
        self.assertAlmostEqual(composition["share"].sum(), 1.0)
        corn = composition[composition["crop_name"] == "Corn"].iloc[0]
        self.assertAlmostEqual(corn["share"], 49 / 59, places=4)


class SoilMetricTests(unittest.TestCase):
    def test_high_quality_soil(self) -> None:
        score = m.soil_health_score(
            {
                "avg_om_pct": 4.0,
                "total_aws_inches": 3.0,
                "avg_ph": 6.5,
                "avg_cec": 30.0,
                "erosion_risk": "low",
                "drainage_class": "well drained",
            }
        )
        self.assertGreater(score, 90.0)

    def test_missing_soil(self) -> None:
        self.assertIsNone(m.soil_health_score({}))

    def test_soil_class(self) -> None:
        self.assertEqual(m.soil_health_class(80), "Strong")
        self.assertEqual(m.soil_health_class(60), "Moderate")
        self.assertEqual(m.soil_health_class(20), "Constrained")
        self.assertEqual(m.soil_health_class(None), "Not available")


class NdviMetricTests(unittest.TestCase):
    def test_ndvi_summary(self) -> None:
        scenes = pd.DataFrame(
            {
                "field_key": ["field-a"] * 4,
                "year": [2023] * 4,
                "date": pd.to_datetime(["2023-06-01", "2023-07-01", "2023-08-01", "2023-09-01"]),
                "mean": [0.30, 0.75, 0.55, 0.40],
                "coverage": [0.9, 0.9, 0.9, 0.9],
                "low_coverage": [False, False, False, False],
            }
        )
        summary = m.summarize_ndvi_scenes(scenes)
        self.assertEqual(len(summary), 1)
        row = summary.iloc[0]
        self.assertAlmostEqual(row["ndvi_peak"], 0.75)
        self.assertEqual(row["ndvi_dip_count"], 2)
        self.assertEqual(row["ndvi_usable_scenes"], 4)

    def test_ndvi_low_coverage_excluded(self) -> None:
        scenes = pd.DataFrame(
            {
                "field_key": ["field-a", "field-a"],
                "year": [2023, 2023],
                "date": pd.to_datetime(["2023-06-01", "2023-07-01"]),
                "mean": [0.1, 0.8],
                "coverage": [0.05, 0.9],
                "low_coverage": [True, False],
            }
        )
        summary = m.summarize_ndvi_scenes(scenes)
        self.assertAlmostEqual(summary.iloc[0]["ndvi_peak"], 0.8)
        self.assertEqual(summary.iloc[0]["ndvi_low_coverage_scenes"], 1)

    def test_empty_ndvi(self) -> None:
        summary = m.summarize_ndvi_scenes(pd.DataFrame())
        self.assertTrue(summary.empty)
        self.assertIn("ndvi_peak", summary.columns)


if __name__ == "__main__":
    unittest.main()
