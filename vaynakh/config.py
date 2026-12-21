"""Centralized configuration for the Vaynakh Dictionary API and dataset loader."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DEFAULT_DATASET_URL = (
    "https://github.com/Orstkhoy/Vaynakh-Dictionary/releases/download/"
    "v2.0-dataset/words_latin.json.gz"
)

WORD_FILE_NAMES: tuple[str, ...] = (
    "words_latin.json",
    "words_latin.json.gz",
    "words.json",
    "words.json.gz",
    "words_translated.json",
    "words_translated.json.gz",
)

WORD_FIELDS: tuple[str, ...] = (
    "chechen_word",
    "chechen_latin",
    "english_translation",
    "russian_translation",
    "russian_latin",
    "part_of_speech",
    "pronunciation",
    "example_chechen",
    "example_chechen_latin",
    "example_english",
    "category",
)

VALID_LANGUAGES: frozenset[str] = frozenset(
    {
        "all",
        "chechen",
        "chechen_latin",
        "latin",
        "english",
        "russian",
        "russian_latin",
    }
)


@dataclass
class Settings:
    base_dir: Path
    database_path: Path
    port: int
    debug: bool
    admin_token: str
    words_download_url: str

    @classmethod
    def from_env(cls, base_dir: Path | None = None) -> "Settings":
        root = base_dir or BASE_DIR
        db_env = os.getenv("DATABASE_PATH", "").strip()
        db_path = Path(db_env) if db_env else root / "chechen_dictionary.db"
        admin_token = os.getenv("ADMIN_TOKEN", os.getenv("RELOAD_TOKEN", "")).strip()
        download_url = os.getenv("WORDS_DOWNLOAD_URL", DEFAULT_DATASET_URL).strip()
        return cls(
            base_dir=root,
            database_path=db_path,
            port=int(os.getenv("PORT", "27016")),
            debug=os.getenv("FLASK_DEBUG", "false").lower() == "true",
            admin_token=admin_token,
            words_download_url=download_url,
        )

    @property
    def word_files(self) -> list[Path]:
        candidates = [self.base_dir / name for name in WORD_FILE_NAMES]
        data_dir = self.base_dir / "data"
        if data_dir.is_dir():
            candidates = [data_dir / name for name in WORD_FILE_NAMES] + candidates
        return candidates
