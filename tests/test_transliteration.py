"""Unit tests for Noxçiy Abat transliteration and normalization."""

from __future__ import annotations

import unittest

from vaynakh.transliteration import (
    clean_text,
    make_latin_ascii_fallback,
    transliterate_noxciy,
)


class TransliterationTest(unittest.TestCase):
    def test_standard_digraphs_and_single_letters(self) -> None:
        self.assertEqual(transliterate_noxciy("къамел"), "q̇amel")
        self.assertEqual(transliterate_noxciy("ламаз"), "lamaz")
        self.assertEqual(transliterate_noxciy("хьо"), "ẋo")
        self.assertEqual(transliterate_noxciy("цӀога"), "ċoga")

    def test_all_caps_digraphs(self) -> None:
        self.assertEqual(transliterate_noxciy("КЪАМЕЛ"), "Q̇AMEL")
        self.assertEqual(transliterate_noxciy("АЬТТО"), "ÄTTO")
        self.assertEqual(transliterate_noxciy("КХАЧА"), "QAÇA")
        self.assertEqual(transliterate_noxciy("ХЬО"), "ẊO")

    def test_palochka_variants_do_not_corrupt_english(self) -> None:
        self.assertEqual(transliterate_noxciy("ц’ога"), "ċoga")
        self.assertEqual(transliterate_noxciy("don’t stop"), "don’t stop")

    def test_ascii_fallback_strips_diacritics(self) -> None:
        self.assertEqual(make_latin_ascii_fallback("q̇amel"), "qamel")
        self.assertEqual(make_latin_ascii_fallback("żiżig"), "zizig")
        self.assertEqual(make_latin_ascii_fallback("ç̇enig"), "cenig")
        self.assertEqual(make_latin_ascii_fallback("şiyla"), "siyla")

    def test_clean_text_collapses_whitespace(self) -> None:
        self.assertEqual(clean_text("  ламаз   дан \n "), "ламаз дан")
        self.assertEqual(clean_text(None), "")


if __name__ == "__main__":
    unittest.main()
