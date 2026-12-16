"""Unit tests for Bio-Spray Window scoring."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
BIO_SRC = ROOT / "bio-input-intelligence" / "src"
if str(BIO_SRC) not in sys.path:
    sys.path.insert(0, str(BIO_SRC))

import bio_spray_window as bsw  # noqa: E402


class TestBioSprayWindow(unittest.TestCase):
    def test_optimal_window(self) -> None:
        res = bsw.score_spray_window(temp_c=20.0, rh_pct=68.0, precip_mm=0.0, wind_kmh=6.0)
        self.assertEqual(res.status, "OPTIMAL")
        self.assertGreaterEqual(res.score, 75)

    def test_heat_and_dryness_avoid(self) -> None:
        res = bsw.score_spray_window(temp_c=34.0, rh_pct=30.0, precip_mm=0.0)
        self.assertEqual(res.status, "AVOID")
        self.assertLess(res.score, 45)

    def test_rain_and_wind_avoid(self) -> None:
        res = bsw.score_spray_window(temp_c=21.0, rh_pct=70.0, precip_mm=4.5, wind_kmh=22.0)
        self.assertEqual(res.status, "AVOID")
        self.assertLess(res.score, 45)

    def test_evaluate_spray_windows_df(self) -> None:
        df = pd.DataFrame(
            [
                {"date": "2025-07-01", "tmean": 20.0, "rh": 65.0, "precip": 0.0},
                {"date": "2025-07-02", "tmean": 33.0, "rh": 35.0, "precip": 3.0},
            ]
        )
        out = bsw.evaluate_spray_windows(df, lang="es")
        self.assertEqual(len(out), 2)
        self.assertEqual(out.iloc[0]["status"], "OPTIMAL")
        self.assertEqual(out.iloc[1]["status"], "AVOID")

    def test_high_solar_uv_penalizes_window(self) -> None:
        res = bsw.score_spray_window(temp_c=22.0, rh_pct=65.0, precip_mm=0.0, solar_mj=26.5, lang="en")
        self.assertEqual(res.status, "CAUTION")
        self.assertIn("UV/solar", res.reason)


if __name__ == "__main__":
    unittest.main()
