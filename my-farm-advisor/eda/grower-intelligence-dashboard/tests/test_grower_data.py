#!/usr/bin/env python3
"""Runtime integration tests for the grower data loaders.

These tests are skipped automatically when ``DATA_PIPELINE_DATA_ROOT`` is not
set or the expected three-grower runtime tree is unavailable.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import grower_data as gd  # noqa: E402

EXPECTED = {
    "il-grower": {"fields": 10, "soil": 3, "ndvi": 3, "state": "IL"},
    "ia-grower": {"fields": 10, "soil": 3, "ndvi": 3, "state": "IA"},
    "ne-grower": {"fields": 10, "soil": 0, "ndvi": 0, "state": "NE"},
}


def runtime_root() -> Path | None:
    raw = os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not raw:
        return None
    try:
        root = gd.resolve_pipeline_root(raw)
    except SystemExit:
        return None
    growers = root / "growers"
    if not growers.is_dir():
        return None
    return root


ROOT = runtime_root()


@unittest.skipUnless(ROOT is not None, "DATA_PIPELINE_DATA_ROOT is not configured")
class RuntimeGrowerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        assert ROOT is not None
        cls.root = ROOT
        cls.available = {grower["slug"] for grower in gd.discover_growers(ROOT)}
        cls.bundles = {
            slug: gd.load_grower(slug, ROOT)
            for slug in EXPECTED
            if slug in cls.available
        }

    def test_expected_growers_present(self) -> None:
        self.assertTrue(set(EXPECTED).issubset(self.available))

    def test_field_counts_and_coverage(self) -> None:
        for slug, expected in EXPECTED.items():
            with self.subTest(grower=slug):
                bundle = self.bundles[slug]
                self.assertEqual(len(bundle.fields), expected["fields"])
                self.assertEqual(bundle.kpis["state"], expected["state"])
                self.assertEqual(bundle.kpis["soil_fields"], expected["soil"])
                self.assertEqual(bundle.kpis["ndvi_fields"], expected["ndvi"])
                self.assertEqual(bundle.coverage["weather"]["covered"], expected["fields"])
                self.assertEqual(bundle.coverage["cdl"]["covered"], expected["fields"])
                self.assertEqual(bundle.coverage["rotation"]["covered"], expected["fields"])

    def test_no_duplicate_field_keys(self) -> None:
        for slug, bundle in self.bundles.items():
            with self.subTest(grower=slug):
                self.assertFalse(bundle.fields["field_key"].duplicated().any())
                self.assertFalse(bundle.field_metrics["field_key"].duplicated().any())

    def test_weather_seasonal_complete(self) -> None:
        for slug, bundle in self.bundles.items():
            with self.subTest(grower=slug):
                self.assertEqual(len(bundle.seasonal), 10 * 5)
                self.assertEqual(set(bundle.seasonal["year"]), {2021, 2022, 2023, 2024, 2025})
                self.assertTrue((bundle.seasonal["gdd_total"] > 500).all())
                self.assertTrue((bundle.seasonal["precip_mm"] >= 0).all())

    def test_cssi_scores_present_for_row_crops(self) -> None:
        for slug, bundle in self.bundles.items():
            with self.subTest(grower=slug):
                metrics = bundle.field_metrics
                row_crops = metrics[metrics["row_crop_field"]]
                self.assertGreater(len(row_crops), 0)
                self.assertTrue(row_crops["cssi"].notna().all())
                self.assertTrue(row_crops["cssi"].between(0, 100).all())

    def test_soil_metrics_match_coverage(self) -> None:
        for slug, bundle in self.bundles.items():
            with self.subTest(grower=slug):
                metrics = bundle.field_metrics
                covered = metrics[metrics["soil_available"]]
                self.assertEqual(len(covered), EXPECTED[slug]["soil"])
                if len(covered):
                    self.assertTrue(covered["soil_health_score"].notna().all())

    def test_ndvi_metrics_match_coverage(self) -> None:
        for slug, bundle in self.bundles.items():
            with self.subTest(grower=slug):
                metrics = bundle.field_metrics
                covered = metrics[metrics["ndvi_available"]]
                self.assertEqual(len(covered), EXPECTED[slug]["ndvi"])
                if len(covered):
                    self.assertTrue(covered["ndvi_peak_mean"].notna().all())
                    self.assertTrue(covered["ndvi_peak_mean"].between(0, 1).all())

    def test_continuous_corn_detection(self) -> None:
        ne = self.bundles.get("ne-grower")
        if ne is None:
            self.skipTest("ne-grower not present")
        continuous = ne.field_metrics[ne.field_metrics["max_corn_run"].fillna(0) >= 5]
        self.assertEqual(len(continuous), 3)
        self.assertEqual(ne.kpis["continuous_corn_fields"], 3)


if __name__ == "__main__":
    unittest.main()
