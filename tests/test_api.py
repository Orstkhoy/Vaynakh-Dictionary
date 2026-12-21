"""Smoke and endpoint tests for Vaynakh Dictionary API & Web UI."""

from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from pathlib import Path

from vaynakh.api import create_app
from vaynakh.config import BASE_DIR, Settings
from vaynakh.dataset import load_words_from_json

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
    {
        "chechen_word": "со",
        "chechen_latin": "so",
        "english_translation": "I, me",
        "russian_translation": "я",
        "russian_latin": "ya",
        "part_of_speech": "pronoun",
        "pronunciation": "so",
        "example_chechen": "",
        "example_english": "",
        "category": "basic",
    },
]


class VaynakhApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.settings = Settings(
            base_dir=BASE_DIR,
            database_path=self.tmp_path / "test.db",
            port=27016,
            debug=False,
            admin_token="",
            words_download_url="",
        )
        self.flask_app = create_app(self.settings)
        self.repo = self.flask_app.config["VAYNAKH_REPO"]

        gz_path = self.tmp_path / "sample.json.gz"
        with gzip.open(gz_path, "wt", encoding="utf-8") as fh:
            json.dump(SAMPLE_WORDS, fh, ensure_ascii=False)

        words = load_words_from_json(gz_path)
        with self.repo.connect() as conn:
            self.repo.create_schema(conn)
            inserted = self.repo.insert_words_bulk(conn, words)
        self.assertEqual(inserted, len(SAMPLE_WORDS))

        self.client = self.flask_app.test_client()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_home_html_json_and_static_assets(self) -> None:
        with self.client.get("/", headers={"Accept": "text/html"}) as html_resp:
            self.assertEqual(html_resp.status_code, 200)
            self.assertIn(b"Vaynakh Dictionary", html_resp.data)
            self.assertIn(b"/static/css/styles.css", html_resp.data)
            self.assertIn(b"/static/js/app.js", html_resp.data)

        with self.client.get("/static/css/styles.css") as css_resp:
            self.assertEqual(css_resp.status_code, 200)
            self.assertIn(b"color-scheme", css_resp.data)

        with self.client.get("/static/js/app.js") as js_resp:
            self.assertEqual(js_resp.status_code, 200)
            self.assertIn(b"AbortController", js_resp.data)

        json_resp = self.client.get("/", headers={"Accept": "application/json"})
        self.assertEqual(json_resp.status_code, 200)
        self.assertIn("usage", json_resp.get_json())

    def test_health_and_stats(self) -> None:
        health = self.client.get("/health").get_json()
        self.assertTrue(health["ok"])
        self.assertEqual(health["total_words"], 4)

        stats = self.client.get("/stats").get_json()
        self.assertEqual(stats["total_words"], 4)
        self.assertEqual(stats["total_categories"], 3)

    def test_search_fts5_short_queries_and_language_isolation(self) -> None:
        # Diacritic-free ASCII lookup should find q̇amel via FTS5 trigram
        res = self.client.get("/search?q=qamel&lang=chechen_latin").get_json()
        self.assertEqual(res["total"], 1)
        self.assertEqual(res["results"][0]["chechen_latin"], "q̇amel")

        # Russian Latin term must NOT leak into chechen_latin filter
        res_leak = self.client.get("/search?q=molitva&lang=chechen_latin").get_json()
        self.assertEqual(res_leak["total"], 0)

        # But it MUST match under russian_latin and latin
        res_ru_lat = self.client.get("/search?q=molitva&lang=russian_latin").get_json()
        self.assertEqual(res_ru_lat["total"], 1)
        self.assertEqual(res_ru_lat["results"][0]["chechen_latin"], "lamaz")

        # Short (<3 char) query falls back cleanly to escaped LIKE
        res_short = self.client.get("/search?q=so&lang=chechen_latin").get_json()
        self.assertEqual(res_short["total"], 1)
        self.assertEqual(res_short["results"][0]["chechen_word"], "со")

        # SQL LIKE wildcards must not match everything
        res_wild = self.client.get("/search?q=%25&lang=all").get_json()
        self.assertEqual(res_wild["total"], 0)

        # FTS5 special syntax chars must not crash
        res_punct = self.client.get('/search?q="wolf" OR (1=1)&lang=all')
        self.assertEqual(res_punct.status_code, 200)

        res_en = self.client.get("/search?q=wolf&lang=english").get_json()
        self.assertEqual(res_en["total"], 1)
        self.assertEqual(res_en["results"][0]["chechen_latin"], "borz")

        self.assertEqual(self.client.get("/search").status_code, 400)
        self.assertEqual(self.client.get("/search?q=test&lang=invalid").status_code, 400)

    def test_categories_and_category_detail(self) -> None:
        cats = self.client.get("/categories").get_json()
        self.assertEqual(cats["total_categories"], 3)
        self.assertEqual(cats["categories"]["nature"], 1)

        nature = self.client.get("/category/NATURE").get_json()
        self.assertEqual(nature["count"], 1)
        self.assertEqual(nature["words"][0]["chechen_latin"], "borz")

    def test_word_of_day_random_word_by_id_and_transliterate(self) -> None:
        wotd1 = self.client.get("/word-of-day").get_json()
        wotd2 = self.client.get("/word-of-day").get_json()
        self.assertEqual(wotd1["id"], wotd2["id"])
        self.assertIn("date", wotd1)

        word = self.client.get(f"/word/{wotd1['id']}").get_json()
        self.assertEqual(word["id"], wotd1["id"])
        self.assertEqual(self.client.get("/word/999999").status_code, 404)

        rand = self.client.get("/random").get_json()
        self.assertIn("chechen_latin", rand)

        tr = self.client.get("/transliterate?text=къамел").get_json()
        self.assertEqual(tr["latin"], "q̇amel")
        self.assertEqual(tr["latin_ascii_fallback"], "qamel")

    def test_reload_protection(self) -> None:
        resp_disabled = self.client.post("/reload")
        self.assertEqual(resp_disabled.status_code, 403)

        self.settings.admin_token = "super-secret"
        resp_unauth = self.client.post("/reload", headers={"X-Admin-Token": "wrong"})
        self.assertEqual(resp_unauth.status_code, 401)


if __name__ == "__main__":
    unittest.main()
