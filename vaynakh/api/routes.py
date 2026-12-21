"""HTTP routes for the Vaynakh Dictionary REST API and Web UI."""

from __future__ import annotations

import hmac
from flask import Blueprint, current_app, jsonify, request, send_from_directory

from vaynakh import __version__
from vaynakh.config import VALID_LANGUAGES, WORD_FILE_NAMES, Settings
from vaynakh.db import DictionaryRepository, utc_now
from vaynakh.transliteration import (
    clean_text,
    make_latin_ascii_fallback,
    norm,
    transliterate_noxciy,
)

bp = Blueprint("vaynakh_api", __name__)


def _settings() -> Settings:
    return current_app.config["VAYNAKH_SETTINGS"]


def _repo() -> DictionaryRepository:
    return current_app.config["VAYNAKH_REPO"]


def parse_limit_offset(default_limit: int = 20, max_limit: int = 100) -> tuple[int, int]:
    try:
        limit = int(request.args.get("limit", default_limit))
    except ValueError:
        limit = default_limit

    try:
        offset = int(request.args.get("offset", 0))
    except ValueError:
        offset = 0

    limit = max(1, min(limit, max_limit))
    offset = max(0, offset)
    return limit, offset


@bp.route("/")
def home():
    static_dir = _settings().base_dir / "static"
    static_index = static_dir / "index.html"
    accepts_html = "text/html" in request.headers.get("Accept", "")
    if static_index.exists() and accepts_html:
        return send_from_directory(static_dir, "index.html")
    return api_info()


@bp.route("/api")
def api_info():
    cfg = _settings()
    return jsonify(
        {
            "message": "Chechen Dictionary API is running",
            "version": f"{__version__}-noxciy-latin",
            "usage": {
                "health": "/health",
                "stats": "/stats",
                "categories": "/categories",
                "category": "/category/<name>?limit=20&offset=0",
                "search_all_latin": "/search?q=lamaz",
                "search_chechen_latin": "/search?q=lamaz&lang=chechen_latin",
                "search_english": "/search?q=prayer&lang=english",
                "random": "/random",
                "word_of_day": "/word-of-day",
                "transliterate": "/transliterate?text=...",
            },
            "supported_lang_values": sorted(VALID_LANGUAGES),
            "files": {
                "database": cfg.database_path.name,
                "accepted_word_files": list(WORD_FILE_NAMES),
            },
        }
    )


@bp.route("/health")
def health():
    total = _repo().count_words()
    return jsonify(
        {
            "ok": True,
            "service": "Vaynakh-Dictionary",
            "total_words": total,
            "time": utc_now(),
        }
    )


@bp.route("/categories")
def list_categories():
    categories = _repo().list_categories()
    return jsonify(
        {
            "categories": categories,
            "total_categories": len(categories),
        }
    )


@bp.route("/category/<path:category_name>")
def words_by_category(category_name: str):
    limit, offset = parse_limit_offset(default_limit=20, max_limit=100)
    return jsonify(_repo().words_by_category(category_name, limit=limit, offset=offset))


@bp.route("/word-of-day")
def word_of_day():
    word = _repo().get_word_of_day()
    if not word:
        return jsonify({"error": "No words imported yet"}), 404
    return jsonify(word)


@bp.route("/stats")
def stats():
    return jsonify(_repo().get_stats())


@bp.route("/search")
def search():
    query = clean_text(request.args.get("q", ""))
    language = norm(request.args.get("lang", "all")) or "all"
    limit, offset = parse_limit_offset(default_limit=20, max_limit=100)

    if not query:
        return jsonify({"error": "Missing query. Use /search?q=word"}), 400

    if language not in VALID_LANGUAGES:
        return jsonify({"error": "Invalid lang.", "valid": sorted(VALID_LANGUAGES)}), 400

    return jsonify(_repo().search(query, language=language, limit=limit, offset=offset))


@bp.route("/word/<int:word_id>")
def get_word(word_id: int):
    word = _repo().get_word(word_id)
    if not word:
        return jsonify({"error": "Word not found"}), 404
    return jsonify(word)


@bp.route("/random")
def random_word():
    word = _repo().get_random_word()
    if not word:
        return jsonify({"error": "No words imported yet"}), 404
    return jsonify(word)


@bp.route("/reload", methods=["POST"])
def reload_words():
    cfg = _settings()
    if not cfg.admin_token:
        return jsonify(
            {"error": "Reload disabled: set ADMIN_TOKEN environment variable to enable"}
        ), 403

    provided = request.headers.get("X-Admin-Token", "").strip()
    if not provided or not hmac.compare_digest(provided, cfg.admin_token):
        return jsonify({"error": "Unauthorized"}), 401

    try:
        inserted = _repo().reload_from_dataset(cfg)
    except BlockingIOError as exc:
        return jsonify({"error": str(exc)}), 409
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({"message": "Reload complete", "inserted": inserted})


@bp.route("/transliterate")
def transliterate_endpoint():
    text = clean_text(request.args.get("text", ""))
    if not text:
        return jsonify({"error": "Missing text. Use /transliterate?text=ламаз"}), 400

    latin = transliterate_noxciy(text)
    return jsonify(
        {
            "text": text,
            "latin": latin,
            "latin_ascii_fallback": make_latin_ascii_fallback(latin),
        }
    )
