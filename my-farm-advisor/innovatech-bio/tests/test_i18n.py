"""Tests for the bilingual (English / Spanish) dashboard strings."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import i18n as tr
from core import quality_gates as qg


class TestI18n(unittest.TestCase):
    def test_en_and_es_have_the_same_keys(self) -> None:
        self.assertEqual(set(tr._STRINGS["en"]), set(tr._STRINGS["es"]))
        self.assertGreater(len(tr._STRINGS["en"]), 100)

    def test_formatting_placeholders_match_per_key(self) -> None:
        import string

        for key, english in tr._STRINGS["en"].items():
            spanish = tr._STRINGS["es"][key]
            en_fields = {f for _, f, _, _ in string.Formatter().parse(english) if f}
            es_fields = {f for _, f, _, _ in string.Formatter().parse(spanish) if f}
            self.assertEqual(en_fields, es_fields, key)

    def test_t_translates_and_formats(self) -> None:
        self.assertEqual(tr.t("en", "tab_overview"), "Overview")
        self.assertEqual(tr.t("es", "tab_overview"), "Resumen")
        self.assertEqual(tr.t("es", "tab_report"), "Informe de Suite")
        self.assertIn("3/10", tr.t("es", "quality_soil", c=3, t=10))
        self.assertEqual(tr.t("unknown", "tab_overview"), "Overview")

    def test_term_localizes_status_tokens(self) -> None:
        self.assertEqual(tr.term("es", "MODERATE_STRESS"), "ESTRÉS MODERADO")
        self.assertEqual(tr.term("en", "MODERATE_STRESS"), "Moderate Stress")
        self.assertEqual(tr.term("es", "READY_FOR_ROTATION"), "LISTO PARA ROTAR")

    def test_localized_badge_spanish_and_english(self) -> None:
        badge = qg.build_coverage_badge(
            "SSURGO soil",
            {"f1"},
            {"f1", "f2"},
            "fields",
            qualifying_note="EVI/NDRE/NDMI derived proxies",
        )
        self.assertEqual(tr.localized_badge(badge, "en"), badge.format_badge())
        spanish = tr.localized_badge(badge, "es")
        self.assertIn("Suelo SSURGO: 1/2 campos", spanish)
        self.assertIn("cobertura parcial", spanish)
        self.assertIn("proxies derivados de NDVI", spanish)
        gate = qg.build_coverage_badge(
            "Biofertilizer Trial Zones",
            {"z1"},
            {"z1", "z2"},
            "zones",
            qualifying_note="Optical scene gate >=95% cloud-free: 8/10 scenes",
        )
        spanish_gate = tr.localized_badge(gate, "es")
        self.assertIn("Umbral óptico ≥95% libre de nubes: 8/10 escenas", spanish_gate)
        self.assertIn("Zonas del ensayo de biofertilizante", spanish_gate)


if __name__ == "__main__":
    unittest.main()
