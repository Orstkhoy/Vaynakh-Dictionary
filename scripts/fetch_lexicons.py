"""Download and distill Kaikki.org (English Wiktionary) Chechen and Russian lexicons.

Streams JSONL directly over HTTP (with gzip transfer compression) so we never
need to store gigabytes of raw Wiktextract files on disk, saving compact lookup
maps under data/lexicons/:
  - data/lexicons/kaikki_ce.json.gz     (Chechen headwords, POS, IPA, English glosses)
  - data/lexicons/kaikki_ru_en.json.gz  (Russian lemmas -> POS + English glosses)
"""

from __future__ import annotations

import gzip
import json
import re
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "lexicons"

CE_URL = "https://kaikki.org/dictionary/Chechen/kaikki.org-dictionary-Chechen.jsonl"
RU_URL = "https://kaikki.org/dictionary/Russian/kaikki.org-dictionary-Russian.jsonl"

POS_MAP = {
    "noun": "noun",
    "verb": "verb",
    "adj": "adjective",
    "adv": "adverb",
    "pron": "pronoun",
    "prep": "preposition",
    "postp": "postposition",
    "conj": "conjunction",
    "intj": "interjection",
    "num": "numeral",
    "particle": "particle",
    "phrase": "phrase",
    "proverb": "proverb",
    "name": "proper_noun",
}

_FORM_OF_TAGS = {"form-of", "alt-of", "misspelling", "obsolete"}
_PAREN_CLEAN_RE = re.compile(r"\s+")


def _open_stream(url: str):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Vaynakh-Dictionary/2.2",
            "Accept-Encoding": "gzip",
        },
    )
    resp = urllib.request.urlopen(req, timeout=180)
    if resp.headers.get("Content-Encoding", "").lower() == "gzip":
        return gzip.GzipFile(fileobj=resp)
    return resp


def _extract_glosses(entry: dict[str, Any], max_glosses: int = 4) -> list[str]:
    glosses: list[str] = []
    for sense in entry.get("senses") or []:
        tags = set(sense.get("tags") or [])
        if tags & _FORM_OF_TAGS or sense.get("form_of"):
            continue
        raw = sense.get("glosses") or []
        if not raw:
            continue
        g = _PAREN_CLEAN_RE.sub(" ", raw[0]).strip()
        if g and g not in glosses:
            glosses.append(g)
        if len(glosses) >= max_glosses:
            break
    return glosses


def fetch_chechen() -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUT_DIR / "kaikki_ce.json.gz"
    print(f"Streaming Chechen lexicon from {CE_URL} ...")
    lexicon: dict[str, dict[str, Any]] = {}
    count = 0

    with _open_stream(CE_URL) as stream:
        for raw_line in stream:
            line = raw_line.decode("utf-8", errors="ignore").strip()
            if not line:
                continue
            entry = json.loads(line)
            word = (entry.get("word") or "").strip()
            if not word:
                continue
            count += 1
            glosses = _extract_glosses(entry, max_glosses=5)
            pos = POS_MAP.get(entry.get("pos", ""), entry.get("pos", ""))
            ipa = ""
            for sound in entry.get("sounds") or []:
                if sound.get("ipa"):
                    ipa = sound["ipa"]
                    break
            key = word.casefold()
            existing = lexicon.get(key)
            if not existing:
                lexicon[key] = {
                    "word": word,
                    "pos": pos,
                    "ipa": ipa,
                    "glosses": glosses,
                }
            else:
                for g in glosses:
                    if g not in existing["glosses"] and len(existing["glosses"]) < 6:
                        existing["glosses"].append(g)
                if not existing["ipa"] and ipa:
                    existing["ipa"] = ipa
                if not existing["pos"] and pos:
                    existing["pos"] = pos

    with gzip.open(target, "wt", encoding="utf-8") as out:
        json.dump(lexicon, out, ensure_ascii=False)
    print(f"Saved {len(lexicon):,} Chechen headwords (from {count:,} senses) -> {target.name}")
    return target


def fetch_russian() -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUT_DIR / "kaikki_ru_en.json.gz"
    print(f"Streaming Russian->English lexicon from {RU_URL} ...")
    lexicon: dict[str, dict[str, Any]] = {}
    scanned = 0

    with _open_stream(RU_URL) as stream:
        for raw_line in stream:
            line = raw_line.decode("utf-8", errors="ignore").strip()
            if not line:
                continue
            scanned += 1
            entry = json.loads(line)
            word = (entry.get("word") or "").strip()
            if not word:
                continue
            glosses = _extract_glosses(entry, max_glosses=3)
            if not glosses:
                continue
            pos = POS_MAP.get(entry.get("pos", ""), "")
            # Normalize Russian stress marks (combining acute U+0301) and ё/е lookup key
            key = word.replace("\u0301", "").casefold()
            existing = lexicon.get(key)
            if not existing:
                lexicon[key] = {"pos": pos, "glosses": glosses}
            else:
                if not existing["pos"] and pos:
                    existing["pos"] = pos
                for g in glosses:
                    if g not in existing["glosses"] and len(existing["glosses"]) < 4:
                        existing["glosses"].append(g)

            if scanned % 100000 == 0:
                print(f"  scanned {scanned:,} Russian entries ({len(lexicon):,} lemmas kept) ...")

    with gzip.open(target, "wt", encoding="utf-8") as out:
        json.dump(lexicon, out, ensure_ascii=False)
    print(f"Saved {len(lexicon):,} Russian->English lemmas (scanned {scanned:,}) -> {target.name}")
    return target


if __name__ == "__main__":
    fetch_chechen()
    fetch_russian()
