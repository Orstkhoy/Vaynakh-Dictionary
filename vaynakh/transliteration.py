"""Noxçiy Abat transliteration, Unicode normalization, and ASCII fallback helpers."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

# Ordered multi-character Cyrillic -> Noxçiy Abat Latin mappings.
# Includes Titlecase, ALL-CAPS, and lowercase forms plus common palochka variants
# (U+04C0 Ӏ, U+04CF ӏ, Latin I, Cyrillic І U+0406, and digit 1 when attached to consonants).
MULTI_MAP: list[tuple[str, str]] = [
    ("АЬ", "Ä"), ("Аь", "Ä"), ("аь", "ä"),
    ("ОЬ", "Ö"), ("Оь", "Ö"), ("оь", "ö"),
    ("УЬ", "Ü"), ("Уь", "Ü"), ("уь", "ü"),

    ("ГӀ", "Ġ"), ("гӀ", "ġ"),
    ("Гӏ", "Ġ"), ("гӏ", "ġ"),
    ("ГI", "Ġ"), ("гI", "ġ"),
    ("ГІ", "Ġ"), ("гІ", "ġ"),

    ("КӀ", "K̇"), ("кӀ", "k̇"),
    ("Кӏ", "K̇"), ("кӏ", "k̇"),
    ("КI", "K̇"), ("кI", "k̇"),
    ("КІ", "K̇"), ("кІ", "k̇"),

    ("ПӀ", "Ṗ"), ("пӀ", "ṗ"),
    ("Пӏ", "Ṗ"), ("пӏ", "ṗ"),
    ("ПI", "Ṗ"), ("пI", "ṗ"),
    ("ПІ", "Ṗ"), ("пІ", "ṗ"),

    ("ТӀ", "Ṫ"), ("тӀ", "ṫ"),
    ("Тӏ", "Ṫ"), ("тӏ", "ṫ"),
    ("ТI", "Ṫ"), ("тI", "ṫ"),
    ("ТІ", "Ṫ"), ("тІ", "ṫ"),

    ("ЦӀ", "Ċ"), ("цӀ", "ċ"),
    ("Цӏ", "Ċ"), ("цӏ", "ċ"),
    ("ЦI", "Ċ"), ("цI", "ċ"),
    ("ЦІ", "Ċ"), ("цІ", "ċ"),

    ("ЧӀ", "Ç̇"), ("чӀ", "ç̇"),
    ("Чӏ", "Ç̇"), ("чӏ", "ç̇"),
    ("ЧI", "Ç̇"), ("чI", "ç̇"),
    ("ЧІ", "Ç̇"), ("чІ", "ç̇"),

    ("ХЬ", "Ẋ"), ("Хь", "Ẋ"), ("хь", "ẋ"),

    ("ХӀ", "H"), ("хӀ", "h"),
    ("Хӏ", "H"), ("хӏ", "h"),
    ("ХI", "H"), ("хI", "h"),
    ("ХІ", "H"), ("хІ", "h"),

    ("КХ", "Q"), ("Кх", "Q"), ("кх", "q"),
    ("КЪ", "Q̇"), ("Къ", "Q̇"), ("къ", "q̇"),
]

_SORTED_MULTI_MAP: tuple[tuple[str, str], ...] = tuple(
    sorted(MULTI_MAP, key=lambda item: len(item[0]), reverse=True)
)

SINGLE_MAP: dict[str, str] = {
    "А": "A", "а": "a",
    "Б": "B", "б": "b",
    "В": "V", "в": "v",
    "Г": "G", "г": "g",
    "Ґ": "G", "ґ": "g",
    "Д": "D", "д": "d",
    "Е": "E", "е": "e",
    "Ё": "Yo", "ё": "yo",
    "Ж": "Ż", "ж": "ż",
    "З": "Z", "з": "z",
    "И": "I", "и": "i",
    "Й": "Y", "й": "y",
    "К": "K", "к": "k",
    "Л": "L", "л": "l",
    "М": "M", "м": "m",
    "Н": "N", "н": "n",
    "О": "O", "о": "o",
    "П": "P", "п": "p",
    "Р": "R", "р": "r",
    "С": "S", "с": "s",
    "Т": "T", "т": "t",
    "У": "U", "у": "u",
    "Ф": "F", "ф": "f",
    "Х": "X", "х": "x",
    "Ц": "C", "ц": "c",
    "Ч": "Ç", "ч": "ç",
    "Ш": "Ş", "ш": "ş",
    "Щ": "Şç", "щ": "şç",
    "Ъ": "", "ъ": "",
    "Ь": "", "ь": "",
    "Ы": "Y", "ы": "y",
    "Э": "E", "э": "e",
    "Ю": "Yu", "ю": "yu",
    "Я": "Ya", "я": "ya",
    "Ӏ": "", "ӏ": "",
    "І": "", "і": "",
}

_ASCII_REPLACEMENTS: dict[str, str] = {
    "ç": "c",
    "ş": "s",
    "ġ": "g",
    "ż": "z",
    "ẋ": "x",
    "ä": "a",
    "ö": "o",
    "ü": "u",
    "ṗ": "p",
    "ṫ": "t",
    "ċ": "c",
    "ḳ": "k",
}

_WHITESPACE_RE = re.compile(r"\s+")
# Only normalize apostrophe-like palochka substitutes when adjacent to Cyrillic letters,
# so English contractions (e.g. "don’t") are not corrupted.
_CYRILLIC_PALOCHKA_AFTER_RE = re.compile(r"([ГгКкПпТтЦцЧчХх])['’ʼ`´]")
_CYRILLIC_PALOCHKA_BEFORE_RE = re.compile(r"['’ʼ`´](?=[А-Яа-яЁё])")


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    text = _WHITESPACE_RE.sub(" ", text)
    return text.strip()


def norm(value: Any) -> str:
    return clean_text(value).casefold()


def norm_latin(value: Any) -> str:
    """Normalize Latin search text while preserving Noxçiy Abat diacritics consistently."""
    text = clean_text(value)
    return unicodedata.normalize("NFC", text).casefold()


def transliterate_noxciy(text: Any) -> str:
    """Transliterate Cyrillic Chechen/Russian text into Noxçiy Abat Latin."""
    cleaned = clean_text(text)
    if not cleaned:
        return ""

    cleaned = _CYRILLIC_PALOCHKA_AFTER_RE.sub(r"\1Ӏ", cleaned)
    cleaned = _CYRILLIC_PALOCHKA_BEFORE_RE.sub("Ӏ", cleaned)

    for cyr, lat in _SORTED_MULTI_MAP:
        cleaned = cleaned.replace(cyr, lat)

    result = "".join(SINGLE_MAP.get(ch, ch) for ch in cleaned)
    return unicodedata.normalize("NFC", result)


def make_latin_ascii_fallback(text: Any) -> str:
    """Convert Noxçiy Abat Latin text to a diacritic-free lowercase ASCII string for fuzzy typing."""
    cleaned = clean_text(text).casefold()
    cleaned = unicodedata.normalize("NFKD", cleaned)
    cleaned = "".join(ch for ch in cleaned if not unicodedata.combining(ch))
    for old, new in _ASCII_REPLACEMENTS.items():
        cleaned = cleaned.replace(old, new)
    return cleaned
