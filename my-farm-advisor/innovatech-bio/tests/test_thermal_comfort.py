"""Unit tests for the Pillar 2 Herd Thermal Comfort & Microclimate Cooling Predictor."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PILLAR2_SRC = ROOT / "pasture-livestock-monitor" / "src"
for p in (ROOT, PILLAR2_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import pasture_metrics as pm
import thermal_comfort as tc


class TestThiFormulas(unittest.TestCase):
    def test_thi_value_and_thresholds(self) -> None:
        # (30 °C, 60% RH) -> (1.8*30+32) - [(0.55-0.33)*(54-26)] = 86 - 6.16 = 79.84
        self.assertAlmostEqual(tc.compute_thi(30.0, 60.0), 79.84, places=2)
        # (24 °C, 50% RH) -> 75.2 - [0.275 * 17.2] = 70.47 -> COMFORT
        self.assertAlmostEqual(tc.compute_thi(24.0, 50.0), 70.47, places=2)
        self.assertEqual(tc.classify_thi(71.99), "COMFORT")
        self.assertEqual(tc.classify_thi(72.0), "MILD_STRESS")
        self.assertEqual(tc.classify_thi(78.99), "MILD_STRESS")
        self.assertEqual(tc.classify_thi(79.0), "MODERATE_STRESS")
        self.assertEqual(tc.classify_thi(88.99), "MODERATE_STRESS")
        self.assertEqual(tc.classify_thi(89.0), "SEVERE_STRESS")


class TestThermalComfortScore(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fix = ROOT / "examples" / "fixtures"
        pasture = pm.evaluate_pasture_paddocks(
            cls.fix / "pasture_paddocks_sample.geojson",
            cls.fix / "pasture_timeseries_sample.csv",
        )
        cls.pasture = pasture
        cls.forecast = pd.read_csv(cls.fix / "pasture_heat_forecast_sample.csv")
        cls.bundle = tc.evaluate_thermal_comfort(pasture.paddocks_gdf, cls.forecast)

    def test_score_ranking_and_cooling_advantage(self) -> None:
        table = self.bundle.paddocks.set_index("paddock_id")
        ranked = table.sort_values("thermal_comfort_score", ascending=False).index.tolist()
        self.assertEqual(ranked, ["PAD-03", "PAD-01", "PAD-05", "PAD-06", "PAD-02", "PAD-04"])
        self.assertGreater(float(table.loc["PAD-03", "thermal_comfort_score"]), 80.0)
        self.assertLess(float(table.loc["PAD-04", "thermal_comfort_score"]), 20.0)
        self.assertGreater(float(table.loc["PAD-03", "cooling_advantage_c"]), 0.0)
        self.assertLess(float(table.loc["PAD-04", "cooling_advantage_c"]), 0.0)
        self.assertAlmostEqual(float(table["thermal_comfort_score"].max()), 83.4, places=1)

    def test_partial_lst_coverage_and_renormalization(self) -> None:
        lst_badge = self.bundle.badges["lst"]
        self.assertEqual(lst_badge.status_level, "PARTIAL")
        self.assertEqual((lst_badge.covered_units, lst_badge.total_units), (4, 6))

        table = self.bundle.paddocks.set_index("paddock_id")
        self.assertTrue(bool(table.loc["PAD-04", "is_partial"]))
        self.assertIn("lst", str(table.loc["PAD-04", "missing_layers"]))

        # Manual renormalization for PAD-04 (no LST): 40/30/20 weights over 0.9 total
        expected = (0.40 * 8.0 + 0.30 * 10.4 + 0.20 * 27.5) / 0.9
        self.assertAlmostEqual(float(table.loc["PAD-04", "thermal_comfort_score"]), round(expected, 1), places=1)

    def test_missing_shade_layer_renormalizes(self) -> None:
        paddocks = self.pasture.paddocks_gdf.copy()
        paddocks.loc[paddocks["paddock_id"] == "PAD-03", "shade_pct"] = None
        bundle = tc.evaluate_thermal_comfort(paddocks, self.forecast)
        row = bundle.paddocks.set_index("paddock_id").loc["PAD-03"]
        self.assertTrue(bool(row["is_partial"]))
        self.assertIn("shade", str(row["missing_layers"]))
        # Remaining weights 30/20/10 renormalize over 0.6
        expected = (0.30 * float(row["score_evap"]) + 0.20 * float(row["score_twi"]) + 0.10 * float(row["score_lst"])) / 0.6
        self.assertAlmostEqual(float(row["thermal_comfort_score"]), round(expected, 1), delta=0.2)

    def test_forecast_and_heat_refuge_ranking(self) -> None:
        self.assertTrue(self.bundle.heat_wave)
        self.assertEqual(self.bundle.heat_stress_days, 6)
        self.assertEqual(self.bundle.current_level, "COMFORT")
        self.assertEqual(self.bundle.peak_level, "SEVERE_STRESS")
        self.assertAlmostEqual(self.bundle.peak_thi, 89.3, places=1)

        refuges = self.bundle.refuges["paddock_id"].tolist()
        self.assertEqual(refuges, ["PAD-03", "PAD-01", "PAD-05"])
        self.assertNotIn("PAD-04", refuges)  # overgrazed, no grazeable forage
        self.assertTrue((self.bundle.refuges["rotation_priority"] == "Ready now").all())
        # Every refuge must clear the 70-point comfort threshold.
        self.assertTrue((self.bundle.refuges["thermal_comfort_score"] >= 70.0).all())

    def test_hourly_peak_thi_matches_daily_peak(self) -> None:
        daily = pd.read_csv(self.fix / "pasture_heat_forecast_sample.csv")
        hourly_rows = []
        for _, row in daily.iterrows():
            for hour in range(0, 24, 3):
                hourly_rows.append(
                    {
                        "timestamp": f"{row['date']}T{hour:02d}:00:00",
                        "temp_c": row["forecast_temp_c"],
                        "rh_pct": row["forecast_rh_pct"],
                    }
                )
        peaks = tc.daily_peak_thi(pd.DataFrame(hourly_rows))
        self.assertEqual(len(peaks), len(daily))
        self.assertAlmostEqual(float(peaks["peak_thi"].max()), 89.3, places=1)
        self.assertEqual(peaks.loc[peaks["peak_thi"].idxmax(), "thi_level"], "SEVERE_STRESS")

    def test_inoculated_paddocks_outperform_untreated(self) -> None:
        comp = self.bundle.treatment_comparison.set_index("treatment")
        self.assertGreater(
            float(comp.loc["innovatech_inoculated", "mean_comfort_score"]),
            float(comp.loc["untreated", "mean_comfort_score"]),
        )
        self.assertGreater(
            float(comp.loc["innovatech_inoculated", "mean_shade_pct"]),
            float(comp.loc["untreated", "mean_shade_pct"]),
        )

    def test_no_heat_event_returns_no_refuges(self) -> None:
        cool = pd.DataFrame(
            {
                "date": ["2025-08-02", "2025-08-03"],
                "forecast_temp_c": [20.0, 21.0],
                "forecast_rh_pct": [50.0, 50.0],
            }
        )
        bundle = tc.evaluate_thermal_comfort(self.pasture.paddocks_gdf, cool)
        self.assertFalse(bundle.heat_wave)
        self.assertTrue(bundle.refuges.empty)
        self.assertEqual(bundle.heat_stress_days, 0)


if __name__ == "__main__":
    unittest.main()
