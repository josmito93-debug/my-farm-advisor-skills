"""Tests for Streamlit-free Final Project Plotly figure builders."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import final_project_charts as fpc


class TestFinalProjectCharts(unittest.TestCase):
    def test_gdd_cumulative_and_fallback(self) -> None:
        daily = pd.DataFrame(
            [
                {"field_id": "f1", "date": "2024-05-01", "gdd": 10.0, "tmax": 25.0},
                {"field_id": "f1", "date": "2024-05-02", "gdd": 12.0, "tmax": 33.0},
                {"field_id": "f1", "date": "2025-05-01", "gdd": 11.0, "tmax": 26.0},
            ]
        )
        fig, status = fpc.gdd_cumulative_figure(daily, unit_id="f1")
        self.assertEqual(status, "ok")
        self.assertIsNotNone(fig)
        self.assertEqual(len(fig.data), 2)

        fig_empty, status_empty = fpc.gdd_cumulative_figure(pd.DataFrame(), unit_id="f1")
        self.assertIsNone(fig_empty)
        self.assertEqual(status_empty, "no_data")

        seasonal = pd.DataFrame([{"unit_id": "f1", "year": 2024, "gdd_total": 1800.0, "precip_mm": 520.0, "heat_days": 12}])
        fig_tot, status_tot = fpc.gdd_totals_figure(seasonal, unit_id="f1")
        self.assertEqual(status_tot, "partial")
        self.assertIsNotNone(fig_tot)

        fig_p, st_p = fpc.precip_year_figure(seasonal, unit_id="f1")
        self.assertEqual(st_p, "ok")
        self.assertIsNotNone(fig_p)

        fig_h, st_h = fpc.stress_days_figure(seasonal, unit_id="f1", metric="heat_days")
        self.assertEqual(st_h, "ok")
        self.assertIsNotNone(fig_h)

    def test_crop_soil_and_ndvi_charts(self) -> None:
        crop = pd.DataFrame(
            [
                {"unit_id": "f1", "year": 2023, "crop_name": "Corn", "share": 0.8},
                {"unit_id": "f1", "year": 2023, "crop_name": "Soybeans", "share": 0.2},
            ]
        )
        fig_c, st_c = fpc.crop_composition_figure(crop, unit_id="f1")
        self.assertEqual(st_c, "ok")
        self.assertIsNotNone(fig_c)

        fig_r, st_r = fpc.rotation_heatmap_figure(crop)
        self.assertEqual(st_r, "ok")
        self.assertIsNotNone(fig_r)

        fm = pd.DataFrame(
            [
                {"unit_id": "f1", "cssi": 75.0, "soil_health_score": 82.0, "avg_om_pct": 4.1, "total_aws_inches": 8.5, "area_acres": 120.0},
                {"unit_id": "f2", "cssi": 60.0, "soil_health_score": None, "avg_om_pct": None, "total_aws_inches": None, "area_acres": 80.0},
            ]
        )
        fig_cssi, st_cssi = fpc.cssi_figure(fm)
        self.assertEqual(st_cssi, "ok")
        self.assertIsNotNone(fig_cssi)

        fig_soil, st_soil = fpc.soil_health_figure(fm)
        self.assertEqual(st_soil, "partial")
        self.assertEqual(len(fig_soil.data[0].y), 1)

        fig_om, st_om = fpc.om_awc_scatter_figure(fm)
        self.assertEqual(st_om, "partial")
        self.assertIsNotNone(fig_om)

        scenes = pd.DataFrame(
            [
                {"unit_id": "f1", "year": 2024, "date": "2024-06-01", "mean": 0.65, "p25": 0.58, "p75": 0.72, "low_coverage": False},
                {"unit_id": "f1", "year": 2024, "date": "2024-06-15", "mean": 0.20, "p25": 0.15, "p75": 0.25, "low_coverage": True},
            ]
        )
        fig_ndvi, st_ndvi = fpc.ndvi_storyline_figure(scenes, "f1", 2024)
        self.assertEqual(st_ndvi, "ok")
        self.assertGreaterEqual(len(fig_ndvi.data), 3)


if __name__ == "__main__":
    unittest.main()
