"""Tests for the read-only Final Project (grower-intelligence-dashboard) adapter."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import final_project_adapter as fp_ad


class TestFinalProjectAdapter(unittest.TestCase):
    def test_loads_il_ia_ne_and_combined(self) -> None:
        for slug in ("il-grower", "ia-grower", "ne-grower"):
            bundle = fp_ad.load_final_project(slug)
            self.assertEqual(len(bundle.field_metrics), 10)
            self.assertIn("unit_id", bundle.field_metrics.columns)
            self.assertIn("cssi", bundle.field_metrics.columns)
            self.assertIn("soil_health_score", bundle.field_metrics.columns)
            self.assertFalse(bundle.weather_seasonal.empty)
            self.assertFalse(bundle.crop_history.empty)
            if slug in ("il-grower", "ia-grower"):
                self.assertFalse(bundle.ndvi_year_metrics.empty)
            else:
                self.assertTrue(bundle.ndvi_year_metrics.empty)

        combined = fp_ad.load_final_project(("il-grower", "ia-grower", "ne-grower"))
        self.assertEqual(len(combined.field_metrics), 30)

    def test_missing_package_raises_clear_error(self) -> None:
        with self.assertRaises(FileNotFoundError):
            fp_ad.load_final_project("nonexistent-grower")


if __name__ == "__main__":
    unittest.main()
