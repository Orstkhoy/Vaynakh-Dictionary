"""Dataset discovery, download, loading, and word-entry cleaning."""

from __future__ import annotations

import gzip
import json
import urllib.request
from pathlib import Path
from typing import Any, Iterator

from vaynakh.config import WORD_FIELDS, Settings
from vaynakh.transliteration import clean_text, transliterate_noxciy


def clean_word(raw: dict[str, Any]) -> dict[str, str]:
    """Normalize a raw dictionary entry dict and fill missing Latin transliterations."""
    word = {field: clean_text(raw.get(field, "")) for field in WORD_FIELDS}

    if not word["chechen_word"]:
        raise ValueError("Missing chechen_word")

    if not word["chechen_latin"]:
        word["chechen_latin"] = transliterate_noxciy(word["chechen_word"])

    if not word["russian_latin"]:
        word["russian_latin"] = transliterate_noxciy(word["russian_translation"])

    if not word["example_chechen_latin"] and word["example_chechen"]:
        word["example_chechen_latin"] = transliterate_noxciy(word["example_chechen"])

    # Keep backwards compatibility when an entry has only a Russian gloss.
    if not word["english_translation"]:
        word["english_translation"] = word["russian_translation"]

    if not word["category"]:
        word["category"] = "imported"

    return word


def find_words_file(settings: Settings) -> Path | None:
    for path in settings.word_files:
        if path.exists():
            return path
    return None


def download_default_dataset(settings: Settings) -> Path | None:
    url = settings.words_download_url
    if not url:
        return None

    target = settings.base_dir / "words_latin.json.gz"
    tmp_target = settings.base_dir / "words_latin.json.gz.part"
    print(f"No local word file found. Downloading dataset from {url} ...")
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Vaynakh-Dictionary/2.2"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp, tmp_target.open("wb") as out:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
        tmp_target.replace(target)
        print(f"Downloaded {target.name} ({target.stat().st_size / (1024 * 1024):.1f} MB)")
        return target
    except Exception as exc:
        print(f"Automatic dataset download failed: {exc}")
        if tmp_target.exists():
            tmp_target.unlink(missing_ok=True)
        return None


def iter_raw_words(path: Path) -> Iterator[Any]:
    """Yield raw items from a .json or .json.gz list file."""
    if path.suffix.lower() == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            data = json.load(fh)
    else:
        data = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(data, list):
        raise RuntimeError(f"{path.name} must contain a JSON list.")

    yield from data


def load_words_from_json(path: Path) -> list[dict[str, str]]:
    print(f"Loading {path.name} ...")
    words: list[dict[str, str]] = []
    skipped = 0

    for item in iter_raw_words(path):
        try:
            if isinstance(item, dict):
                words.append(clean_word(item))
            else:
                skipped += 1
        except ValueError:
            skipped += 1

    print(f"Loaded {len(words)} valid words")
    if skipped:
        print(f"Skipped {skipped} invalid entries")

    return words
