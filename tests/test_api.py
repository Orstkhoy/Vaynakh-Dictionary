"""Smoke and endpoint tests for Vaynakh Dictionary API & Web UI."""

from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from pathlib import Path

import app as dict_app


SAMPLE_WORDS = [
    {
        "chechen_word": "ламаз",
        "chechen_latin": "lamaz",
        "english_translation": "prayer",
        "russian_translation": "молитва",
        "russian_latin": "molitva",
        "part_of_speech": "noun",
        "pronunciation": "la-maz",
        "example_chechen": "Ламаз дан",
        "example_english": "To pray",
        "category": "religion",
    },
    {
        "chechen_word": "къамел",
        "chechen_latin": "q̇amel",
        "english_translation": "speech, conversation",
        "russian_translation": "разговор",
        "russian_latin": "razgovor",
        "part_of_speech": "noun",
        "pronunciation": "qa-mel",
        "example_chechen": "",
        "example_english": "",
        "category": "basic",
    },
    {
        "chechen_word": "борз",
        "chechen_latin": "borz",
        "english_translation": "wolf",
        "russian_translation": "волк",
        "russian_latin": "volk",
        "part_of_speech": "noun",
        "pronunciation": "borz",
        "example_chechen": "",
        "example_english": "",
        "category": "nature",
    },
]


class VaynakhApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.orig_db = dict_app.DATABASE
        self.orig_token = dict_app.ADMIN_TOKEN

        dict_app.DATABASE = self.tmp_path / "test.db"
        dict_app.ADMIN_TOKEN = ""

        gz_path = self.tmp_path / "sample.json.gz"
        with gzip.open(gz_path, "wt", encoding="utf-8") as fh:
            json.dump(SAMPLE_WORDS, fh, ensure_ascii=False)

        words = dict_app.load_words_from_json(gz_path)
        with dict_app.connect_db() as conn:
            dict_app.create_schema(conn)
            inserted = dict_app.insert_words_bulk(conn, words)
        self.assertEqual(inserted, len(SAMPLE_WORDS))

        self.client = dict_app.app.test_client()

    def tearDown(self) -> None:
        dict_app.DATABASE = self.orig_db
        dict_app.ADMIN_TOKEN = self.orig_token
        self.tmpdir.cleanup()

    def test_home_html_and_json(self) -> None:
        html_resp = self.client.get("/", headers={"Accept": "text/html"})
        self.assertEqual(html_resp.status_code, 200)
        self.assertIn(b"Vaynakh Dictionary", html_resp.data)

        json_resp = self.client.get("/", headers={"Accept": "application/json"})
        self.assertEqual(json_resp.status_code, 200)
        self.assertIn("usage", json_resp.get_json())

    def test_health_and_stats(self) -> None:
        health = self.client.get("/health").get_json()
        self.assertTrue(health["ok"])
        self.assertEqual(health["total_words"], 3)

        stats = self.client.get("/stats").get_json()
        self.assertEqual(stats["total_words"], 3)
        self.assertEqual(stats["total_categories"], 3)

    def test_search_latin_ascii_and_english(self) -> None:
        # Diacritic-free ASCII lookup should find q̇amel
        res = self.client.get("/search?q=qamel&lang=chechen_latin").get_json()
        self.assertEqual(res["total"], 1)
        self.assertEqual(res["results"][0]["chechen_latin"], "q̇amel")

        res_en = self.client.get("/search?q=wolf&lang=english").get_json()
        self.assertEqual(res_en["total"], 1)
        self.assertEqual(res_en["results"][0]["chechen_latin"], "borz")

        self.assertEqual(self.client.get("/search").status_code, 400)
        self.assertEqual(self.client.get("/search?q=test&lang=invalid").status_code, 400)

    def test_categories_and_category_detail(self) -> None:
        cats = self.client.get("/categories").get_json()
        self.assertEqual(cats["total_categories"], 3)
        self.assertEqual(cats["categories"]["nature"], 1)

        nature = self.client.get("/category/nature").get_json()
        self.assertEqual(nature["count"], 1)
        self.assertEqual(nature["words"][0]["chechen_latin"], "borz")

    def test_word_of_day_random_and_transliterate(self) -> None:
        wotd1 = self.client.get("/word-of-day").get_json()
        wotd2 = self.client.get("/word-of-day").get_json()
        self.assertEqual(wotd1["id"], wotd2["id"])
        self.assertIn("date", wotd1)

        rand = self.client.get("/random").get_json()
        self.assertIn("chechen_latin", rand)

        tr = self.client.get("/transliterate?text=къамел").get_json()
        self.assertEqual(tr["latin"], "q̇amel")
        self.assertEqual(tr["latin_ascii_fallback"], "qamel")

    def test_reload_protection(self) -> None:
        resp_disabled = self.client.post("/reload")
        self.assertEqual(resp_disabled.status_code, 403)

        dict_app.ADMIN_TOKEN = "super-secret"
        resp_unauth = self.client.post("/reload", headers={"X-Admin-Token": "wrong"})
        self.assertEqual(resp_unauth.status_code, 401)


if __name__ == "__main__":
    unittest.main()
