"""Clean, split, enrich, and triage the Vaynakh Dictionary dataset.

Pipeline stages:
  1. Split full sentences, religious/literary verses, Soviet/bureaucratic
     phrases, and 4+ word clauses into `data/sentences.json.gz`.
  2. Clean HTML entities, OCR hyphens, punctuation, capitalization, and
     re-generate consistent Noxçiy Abat Latin transliterations.
  3. Enrich entries with Part of Speech (`pymorphy3` + Kaikki Wiktionary)
     and IPA pronunciation (Kaikki Chechen Wiktionary).
  4. Repair neural-MT subtitle hallucinations (`♪`, `::`, repetition/dot loops,
     broken English typos) using Kaikki `ce` and `ru->en` lexicons (with `ё->е`
     normalization and `pymorphy3` lemmatization) plus `data/curated_overrides.json`.
  5. Auto-verify easy/common entries (`wordfreq` + WordNet + Wiktionary)
     and emit ONLY unusual, hard, or unresolved entries into
     `data/review_queue.json` for targeted linguistic research.

Usage:
    python scripts/clean_dataset.py
    python scripts/clean_dataset.py --apply
"""

from __future__ import annotations

import argparse
import gzip
import html
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pymorphy3
import wordfreq
from nltk.corpus import wordnet as wn

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vaynakh.transliteration import clean_text, norm, transliterate_noxciy  # noqa: E402

DATA_DIR = ROOT / "data"
LEXICON_DIR = DATA_DIR / "lexicons"

PYMORPHY_POS_MAP = {
    "NOUN": "noun",
    "INFN": "verb",
    "VERB": "verb",
    "ADJF": "adjective",
    "ADJS": "adjective",
    "COMP": "adjective",
    "ADVB": "adverb",
    "PRED": "adverb",
    "PRTF": "participle",
    "PRTS": "participle",
    "GRND": "verb",
    "NUMR": "numeral",
    "NPRO": "pronoun",
    "PREP": "preposition",
    "CONJ": "conjunction",
    "PRCL": "particle",
    "INTJ": "interjection",
}

CYRILLIC_RE = re.compile(r"[А-Яа-яЁёӀӏҐґІі]")
HARD_SENT_PUNCT_RE = re.compile(r"[?;:«»\"„“…]")
CLAUSE_PUNCT_RE = re.compile(r"[.!?…,;:«»\"„“]|—| - ")
BUREAUCRATIC_RE = re.compile(
    r"\b(?:СССР|КПСС|ВКП|ВЛКСМ|РСФСР|ЧИАССР|ФГУ|ФПУ|ФГУП|ГБУ|МБУ|ЧР|РФ|ОГПУ|НКВД|ЦК|АССР)\b"
)
MUSIC_RE = re.compile(r"[♪♫]")
REPEAT_LOOP_RE = re.compile(r"(\b\w+(?:\s+\w+){0,3}\b)(?:[,\s.!♪♫;:-]+\1){2,}", re.I)
DOTS_LOOP_RE = re.compile(r"(?:\.\s*){4,}|::")
CONVERSATIONAL_HALLUC_RE = re.compile(
    r"^(?:I don't know|You know|What\?|Huh\?|Whoa|Thank you|Thanks|Oh,|Yeah|Hey\b|Come on|"
    r"I'm |You're |He's |She's |We're |They're |It's |That's |Don't |Do not |Ain't |I ain't )",
    re.I,
)
ENTITY_APOS_SPACE_RE = re.compile(r"\s+'\s+s\b")
LEAD_TRAIL_JUNK_RE = re.compile(r"^[\s\-–—•·:,;.\"'«»()]+|[\s\-–—•·:,;\"'«»]+$")
EN_TOKEN_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")

CHECHEN_SUBJECT_STARTERS = {
    "со", "хьо", "и", "иза", "тхо", "вай", "шу", "уьш", "хӀара",
    "оха", "ахь", "ахьа", "ас", "аса", "цуо", "цо", "цара", "цуьнан", "цунна",
}
RUSSIAN_SUBJECT_STARTERS = {
    "я", "ты", "он", "она", "оно", "мы", "вы", "они",
    "кто", "что", "где", "когда", "почему", "зачем", "откуда", "куда",
    "его", "ее", "её", "ему", "ей", "им", "их", "мне", "тебе", "нам", "вам",
}

# Real Chechen OCR / leak patterns (does NOT flag valid hyphenated compounds like ша-ша, чо-ко)
CHECHEN_OCR_SUSPECT_RE = re.compile(
    r"(?:\bиолу\b|\bзлп\b|дуьиц|[A-Za-z]|\d|[^\sА-Яа-яЁёӀӏІі\-!])"
)
# Orphaned dictionary sub-sense fragments like "б люлла-цигаьрк", "в йоӀ-кӀант", "д трансформаторан тел"
ORPHANED_SUBSENSE_RE = re.compile(r"^[абвгдй]\s+", re.I)
# Russian conjugated verb endings scraped into chechen_word (never valid Chechen)
RUSSIAN_VERB_ENDINGS_RE = re.compile(r"(?:ишь|ешь|ёшь|йте|тесь)$", re.I)
# Trailing ellipsis fragments from dictionary grammar stubs (e.g. "алахьа...", "мел...-ча")
ELLIPSIS_STUB_RE = re.compile(r"\.\.\.")
# Systemic OCR fixes verified across the corpus
SYSTEMIC_CHECHEN_OCR_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"даыахк"), "даьӀахк"),
    (re.compile(r"Даыахк"), "ДаьӀахк"),
    (re.compile(r"аырру"), "аьрру"),
    (re.compile(r"Аырру"), "Аьрру"),
    # Strip stray Russian gender / split-letter prefixes (м/ж/с/ь/к/р are never standalone Chechen words)
    (re.compile(r"^(?:м|ж|с|ь|к|р)\s+(?=[А-Яа-яЁёӀӏ])"), ""),
)

EN_STOPWORDS = {
    "a", "an", "the", "to", "of", "in", "on", "at", "for", "with", "by", "from",
    "up", "down", "out", "off", "over", "under", "into", "onto", "as", "or",
    "and", "but", "not", "no", "be", "is", "are", "was", "were", "being", "been",
    "have", "has", "had", "do", "does", "did", "one", "one's", "someone",
    "something", "oneself", "self", "etc", "e.g", "i.e", "sb", "sth",
}

_KAIKKI_NOISE_PREFIX_RE = re.compile(r"^\([^)]{1,45}\)\s*")
_PAREN_WITH_CYR_RE = re.compile(r"\s*\([^()]*[А-Яа-яЁё][^()]*\)")
_NESTED_PAREN_WITH_CYR_RE = re.compile(r"\s*\([^)]*[А-Яа-яЁё][^)]*\([^)]*\)[^)]*\)")


def _yo_fold(text: str) -> str:
    return text.casefold().replace("ё", "е")


def _clean_kaikki_gloss(gloss: str) -> str:
    text = clean_text(html.unescape(gloss))
    # Remove nested/simple parentheticals containing Cyrillic etymologies or cross-refs
    text = _NESTED_PAREN_WITH_CYR_RE.sub("", text)
    text = _PAREN_WITH_CYR_RE.sub("", text)
    # Remove leading register/domain tag when gloss remains meaningful
    stripped = _KAIKKI_NOISE_PREFIX_RE.sub("", text).strip()
    if len(stripped) >= 3:
        text = stripped
    text = clean_text(text).rstrip(".;: ")
    if CYRILLIC_RE.search(text):
        return ""
    if len(text) > 85:
        for sep in (";", " (", " — "):
            if sep in text:
                part = text.split(sep, 1)[0].strip().rstrip(".,;: ")
                if len(part) >= 3:
                    text = part
                    break
    return text


def _pick_kaikki_english(entry: dict[str, Any] | None) -> str:
    if not entry:
        return ""
    glosses = entry.get("glosses") or []
    cleaned: list[str] = []
    for raw in glosses:
        raw_low = raw.casefold()
        if any(
            skip in raw_low
            for skip in (
                "used other than figuratively",
                "inflection of",
                "form of ",
                "plural of ",
                "genitive ",
                "dative ",
                "accusative ",
                "instrumental ",
                "prepositional ",
                "alternative spelling of",
                "alternative form of",
                "diminutive of",
                "feminine of",
                "clipping of",
                "short for ",
                "abbreviation of",
            )
        ):
            continue
        g = _clean_kaikki_gloss(raw)
        if not g or len(g) > 95:
            continue
        if g not in cleaned:
            cleaned.append(g)
        if len(cleaned) >= 2:
            break
    return "; ".join(cleaned)


def _decode_and_tidy_english(text: str) -> str:
    s = html.unescape(clean_text(text))
    s = ENTITY_APOS_SPACE_RE.sub("'s", s)
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = re.sub(r"\s+'([^'])", r"'\1", s)
    return s.strip()


def _normalize_gloss_casing(en: str, ru: str, pos: str) -> str:
    if not en:
        return en
    if en.endswith(".") and not en.endswith("...") and len(en.split()) <= 5:
        en = en[:-1].strip()
    if not en:
        return en
    if pos == "proper_noun":
        return en
    if ru and ru[0].isupper():
        return en
    first_word = en.split()[0]
    if first_word in {"I", "I'm", "I've", "I'll", "I'd"} or first_word.isupper():
        return en
    if en[0].isupper():
        return en[0].lower() + en[1:]
    return en


def _is_hallucinated_english(en: str, ru: str) -> str | None:
    if not en:
        return "empty_english"
    if CYRILLIC_RE.search(en):
        return "cyrillic_in_english"
    if MUSIC_RE.search(en):
        return "music_hallucination"
    if DOTS_LOOP_RE.search(en):
        return "dots_loop_hallucination"
    if REPEAT_LOOP_RE.search(en):
        return "repeat_loop_hallucination"
    if CONVERSATIONAL_HALLUC_RE.search(en):
        if not re.search(r"(зна|спасиб|привет|эй|давай|ого|что|это|не |он |она |я |ты |мы )", ru, re.I):
            return "conversational_hallucination"
    if len(en) > 120 and len(ru) < 35:
        return "length_explosion"
    return None


def _is_known_english_token(token: str) -> bool:
    low = token.casefold()
    if low in EN_STOPWORDS or len(low) <= 2:
        return True
    if wordfreq.zipf_frequency(low, "en") >= 2.0:
        return True
    if wn.synsets(low):
        return True
    if low.endswith("s") and (wn.synsets(low[:-1]) or wordfreq.zipf_frequency(low[:-1], "en") >= 2.0):
        return True
    if low.endswith("ed") and (wn.synsets(low[:-2]) or wordfreq.zipf_frequency(low[:-2], "en") >= 2.0):
        return True
    if low.endswith("ing") and (wn.synsets(low[:-3]) or wordfreq.zipf_frequency(low[:-3], "en") >= 2.0):
        return True
    return False


def _unknown_english_tokens(en: str) -> list[str]:
    tokens = EN_TOKEN_RE.findall(en)
    unknown: list[str] = []
    for tok in tokens:
        if tok.isupper() and len(tok) <= 4:
            continue
        if not _is_known_english_token(tok):
            unknown.append(tok)
    return unknown


def _infer_russian_pos_and_finiteness(
    morph: pymorphy3.MorphAnalyzer,
    ru: str,
) -> tuple[str, bool, str]:
    """Return (pos_label, has_finite_verb, lemma_for_single_word)."""
    words = [w.strip(".,!?;:\"'()«»-") for w in ru.split() if w.strip(".,!?;:\"'()«»-")]
    if not words:
        return "", False, ""

    has_finite_verb = False
    pos = ""

    if len(words) == 1:
        p = morph.parse(words[0])[0]
        raw_pos = p.tag.POS or ""
        if "Name" in p.tag or "Surn" in p.tag or "Geox" in p.tag or "Orgn" in p.tag:
            pos = "proper_noun"
        else:
            pos = PYMORPHY_POS_MAP.get(raw_pos, "")
        if raw_pos == "VERB" and "impr" not in p.tag:
            has_finite_verb = True
        return pos, has_finite_verb, p.normal_form

    parsed = [morph.parse(w)[0] for w in words]
    for p in parsed:
        if p.tag.POS == "VERB":
            has_finite_verb = True
            break

    first_pos = parsed[0].tag.POS or ""
    if first_pos == "INFN" or (words[0].casefold() == "не" and len(parsed) > 1 and parsed[1].tag.POS == "INFN"):
        pos = "verb"
    elif all(p.tag.POS in {"ADJF", "NOUN", "PREP"} for p in parsed) and any(p.tag.POS == "NOUN" for p in parsed):
        pos = "noun"
    elif first_pos in {"ADJF", "ADJS"} and len(words) == 2:
        pos = "adjective"
    elif first_pos == "ADVB":
        pos = "adverb"
    else:
        pos = "phrase"

    return pos, has_finite_verb, ""


def _is_russian_verb_leak(
    morph: pymorphy3.MorphAnalyzer,
    chechen: str,
    russian: str,
) -> bool:
    """Detect Russian conjugation hints accidentally scraped into chechen_word."""
    if re.search(r"[ӀӏІі]|аь|оь|уь|хь|къ|кх", chechen, re.I):
        return False
    ch_clean = chechen.strip().rstrip(".!0123456789 ").strip()
    if not ch_clean or " " in ch_clean:
        return False
    if ch_clean.casefold() == russian.casefold():
        return False
    if RUSSIAN_VERB_ENDINGS_RE.search(ch_clean):
        return True
    parsed_ch = [p for p in morph.parse(ch_clean) if p.is_known and p.score >= 0.1]
    if not any(p.tag.POS in {"VERB", "INFN"} for p in parsed_ch):
        return False
    ru_first = russian.split()[0] if russian.split() else ""
    parsed_ru = [p for p in morph.parse(ru_first) if p.is_known]
    ru_lemmas = {p.normal_form for p in parsed_ru}
    ch_lemmas = {p.normal_form for p in parsed_ch if p.tag.POS in {"VERB", "INFN"}}
    return bool(ru_lemmas & ch_lemmas)


def _classify_sentence(
    morph: pymorphy3.MorphAnalyzer,
    chechen: str,
    russian: str,
    ru_has_finite_verb: bool,
) -> str | None:
    ch_words = chechen.split()
    ru_words = russian.split()
    n_ch = len(ch_words)
    n_ru = len(ru_words)

    if BUREAUCRATIC_RE.search(chechen) or BUREAUCRATIC_RE.search(russian):
        return "bureaucratic_or_acronym"

    if ORPHANED_SUBSENSE_RE.search(chechen):
        return "orphaned_subsense_fragment"

    if ELLIPSIS_STUB_RE.search(chechen):
        return "ellipsis_grammar_stub"

    if _is_russian_verb_leak(morph, chechen, russian):
        return "russian_verb_leak"

    if n_ch >= 4:
        return "4_plus_words"

    if len(chechen) > 45 or n_ru >= 6:
        return "too_long"

    if HARD_SENT_PUNCT_RE.search(chechen) or HARD_SENT_PUNCT_RE.search(russian):
        return "sentence_punctuation"

    if n_ch >= 2 and (CLAUSE_PUNCT_RE.search(chechen) or CLAUSE_PUNCT_RE.search(russian)):
        return "clause_punctuation"

    if n_ch == 3:
        first_ch = ch_words[0].casefold().strip(".,!?-")
        first_ru = ru_words[0].casefold().strip(".,!?-") if ru_words else ""
        if first_ch in CHECHEN_SUBJECT_STARTERS or first_ru in RUSSIAN_SUBJECT_STARTERS:
            return "3_word_subject_sentence"
        if ru_has_finite_verb:
            return "3_word_finite_verb_sentence"
        if n_ru >= 5:
            return "3_word_long_gloss"

    if n_ch == 2 and ru_has_finite_verb:
        first_ru = ru_words[0].casefold().strip(".,!?-") if ru_words else ""
        if first_ru in RUSSIAN_SUBJECT_STARTERS:
            return "2_word_subject_sentence"

    return None


def _derive_category(pos: str, chechen_words: int) -> str:
    if chechen_words >= 3 or pos == "phrase":
        return "expressions"
    mapping = {
        "noun": "nouns",
        "verb": "verbs",
        "adjective": "adjectives",
        "adverb": "adverbs",
        "pronoun": "pronouns",
        "numeral": "numerals",
        "interjection": "interjections",
        "conjunction": "grammar",
        "preposition": "grammar",
        "postposition": "grammar",
        "particle": "grammar",
        "participle": "verbs",
        "proper_noun": "proper_nouns",
    }
    return mapping.get(pos, "general")


def load_optional_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    return json.loads(path.read_text(encoding="utf-8"))


def _lookup_kaikki_ru(
    ru_key: str,
    ru_lemma: str,
    kaikki_ru: dict[str, Any],
    kaikki_ru_folded: dict[str, Any],
) -> dict[str, Any] | None:
    # 1. Exact key
    hit = kaikki_ru.get(ru_key)
    if hit:
        return hit
    # 2. ё -> е folded key (catches бечевка -> бечёвка, верстка -> вёрстка)
    folded = _yo_fold(ru_key)
    hit = kaikki_ru_folded.get(folded)
    if hit:
        return hit
    # 3. pymorphy3 normal_form lemma (catches plurals/inflections like валенки -> валенок)
    if ru_lemma:
        hit = kaikki_ru.get(ru_lemma.casefold()) or kaikki_ru_folded.get(_yo_fold(ru_lemma))
        if hit:
            return hit
    # 4. Try repairing common OCR truncated Russian endings (-ск -> -ский, -н -> -ный, -т -> -ть)
    if " " not in ru_key and len(ru_key) >= 4:
        for suffix in ("ь", "й", "ий", "ый", "ой"):
            cand = folded + suffix
            hit = kaikki_ru_folded.get(cand)
            if hit:
                return hit
    return None


def run_pipeline(
    input_path: Path,
    *,
    apply_output: bool = False,
) -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Loading raw dataset: {input_path} ...")
    with gzip.open(input_path, "rt", encoding="utf-8") as fh:
        raw_data = json.load(fh)
    print(f"Loaded {len(raw_data):,} raw entries.")

    print("Loading linguistic tools (pymorphy3, Kaikki ce, Kaikki ru->en) ...")
    morph = pymorphy3.MorphAnalyzer()
    kaikki_ce = load_optional_json(LEXICON_DIR / "kaikki_ce.json.gz")
    kaikki_ru = load_optional_json(LEXICON_DIR / "kaikki_ru_en.json.gz")
    kaikki_ru_folded: dict[str, Any] = {}
    for k, v in kaikki_ru.items():
        fk = _yo_fold(k)
        if fk not in kaikki_ru_folded:
            kaikki_ru_folded[fk] = v

    overrides = load_optional_json(DATA_DIR / "curated_overrides.json")
    ru_overrides = load_optional_json(DATA_DIR / "russian_gloss_overrides.json")
    workflow_drops = load_optional_json(DATA_DIR / "workflow_drops.json")
    print(
        f"Loaded lexicons: Kaikki CE={len(kaikki_ce):,}, "
        f"Kaikki RU->EN={len(kaikki_ru):,}, Curated overrides={len(overrides):,}, "
        f"RU gloss overrides={len(ru_overrides):,}, Workflow drops={len(workflow_drops):,}"
    )

    ru_pos_cache: dict[str, tuple[str, bool, str]] = {}

    sentences: list[dict[str, Any]] = []
    cleaned_words: list[dict[str, Any]] = []
    review_queue: list[dict[str, Any]] = []

    stats: Counter[str] = Counter()
    sentence_reasons: Counter[str] = Counter()
    review_reasons: Counter[str] = Counter()
    pos_counts: Counter[str] = Counter()
    cat_counts: Counter[str] = Counter()

    seen_dedup: set[tuple[str, str, str]] = set()

    for row in raw_data:
        if not isinstance(row, dict):
            stats["invalid_skipped"] += 1
            continue

        raw_ch = clean_text(row.get("chechen_word", ""))
        raw_ru = clean_text(row.get("russian_translation", ""))
        raw_en = _decode_and_tidy_english(row.get("english_translation", ""))

        if not raw_ch:
            stats["invalid_skipped"] += 1
            continue

        ch = LEAD_TRAIL_JUNK_RE.sub("", raw_ch).strip()
        ru = LEAD_TRAIL_JUNK_RE.sub("", raw_ru).strip()
        if not ch:
            stats["invalid_skipped"] += 1
            continue
        if ch != raw_ch:
            stats["chechen_trimmed"] += 1

        if "ґ" in ch or "Ґ" in ch:
            ch = ch.replace("ґ", "г").replace("Ґ", "Г")
            stats["chechen_char_fixed"] += 1

        # Apply systemic Chechen OCR fixes verified across the corpus
        for pattern, repl in SYSTEMIC_CHECHEN_OCR_FIXES:
            updated_ch = pattern.sub(repl, ch)
            if updated_ch != ch:
                ch = updated_ch.strip()
                stats["systemic_ocr_fixed"] += 1

        ru_key = ru.casefold()
        if ru_key in workflow_drops or _yo_fold(ru_key) in workflow_drops:
            reason = workflow_drops.get(ru_key) or workflow_drops.get(_yo_fold(ru_key)) or "workflow_removed"
            sentence_reasons["workflow_dropped"] += 1
            sentences.append(
                {
                    "chechen_word": ch,
                    "chechen_latin": transliterate_noxciy(ch),
                    "english_translation": raw_en,
                    "russian_translation": ru,
                    "russian_latin": transliterate_noxciy(ru),
                    "filter_reason": f"workflow_drop:{reason}",
                }
            )
            continue
        if ru_key not in ru_pos_cache:
            ru_pos_cache[ru_key] = _infer_russian_pos_and_finiteness(morph, ru)
        ru_pos, ru_finite, ru_lemma = ru_pos_cache[ru_key]

        # Stage 1: Separate sentences / verses / bureaucratic phrases / scrape leaks
        sent_reason = _classify_sentence(morph, ch, ru, ru_finite)
        if sent_reason:
            sentence_reasons[sent_reason] += 1
            sentences.append(
                {
                    "chechen_word": ch,
                    "chechen_latin": transliterate_noxciy(ch),
                    "english_translation": raw_en,
                    "russian_translation": ru,
                    "russian_latin": transliterate_noxciy(ru),
                    "filter_reason": sent_reason,
                }
            )
            continue

        if len(ch.split()) == 1 and ch.endswith("!"):
            ch = ch.rstrip("!").strip()
            if not ru_pos:
                ru_pos = "interjection"

        ch_key = ch.casefold()
        override_key = f"{ch_key}||{ru_key}"

        # Apply entry-level curated override first (may drop Russian leaks or fix OCR/EN)
        override = overrides.get(override_key) or overrides.get(ch_key)
        repaired_by = ""
        en = raw_en
        pos = ""
        pronunciation = clean_text(row.get("pronunciation", ""))

        if isinstance(override, dict):
            if override.get("drop"):
                stats["curated_dropped"] += 1
                sentences.append(
                    {
                        "chechen_word": ch,
                        "chechen_latin": transliterate_noxciy(ch),
                        "english_translation": en,
                        "russian_translation": ru,
                        "russian_latin": transliterate_noxciy(ru),
                        "filter_reason": override.get("drop_reason", "curated_removed"),
                    }
                )
                continue
            if override.get("chechen_word"):
                ch = clean_text(override["chechen_word"])
                ch_key = ch.casefold()
            if override.get("russian_translation"):
                ru = clean_text(override["russian_translation"])
                ru_key = ru.casefold()
            if override.get("english_translation"):
                en = clean_text(override["english_translation"])
                repaired_by = "curated_override"
            if override.get("part_of_speech"):
                pos = override["part_of_speech"]
            if override.get("pronunciation"):
                pronunciation = override["pronunciation"]
            stats["curated_applied"] += 1

        # Stage 2: Kaikki lookups (with ё->е + pymorphy3 lemma fallback)
        ce_hit = kaikki_ce.get(ch_key)
        ru_hit = _lookup_kaikki_ru(ru_key, ru_lemma, kaikki_ru, kaikki_ru_folded)

        if ce_hit:
            stats["kaikki_ce_matched"] += 1
            if not pos:
                pos = ce_hit.get("pos") or ""
            if not pronunciation and ce_hit.get("ipa"):
                pronunciation = ce_hit["ipa"]
                stats["ipa_added"] += 1
        if not pos and ru_hit:
            pos = ru_hit.get("pos") or ""
        if not pos:
            pos = ru_pos

        # Stage 3: Detect & repair English hallucinations / unknown words
        halluc = _is_hallucinated_english(en, ru) if not repaired_by else None
        unknown_tokens = _unknown_english_tokens(en) if (not repaired_by and not halluc) else []

        # Russian-gloss-level curated override (fixes all Chechen synonyms sharing a bad RU->EN gloss!)
        if not repaired_by and (halluc or unknown_tokens or _yo_fold(ru_key) in ru_overrides):
            ru_ov = ru_overrides.get(ru_key) or ru_overrides.get(_yo_fold(ru_key))
            if isinstance(ru_ov, str) and ru_ov.strip():
                en = ru_ov.strip()
                repaired_by = "ru_gloss_override"
                stats["repaired_ru_override"] += 1
                halluc = None
                unknown_tokens = []

        if not repaired_by and (halluc or unknown_tokens):
            ru_gloss = _pick_kaikki_english(ru_hit)
            ce_gloss = _pick_kaikki_english(ce_hit)

            if ru_gloss:
                en = ru_gloss
                repaired_by = "kaikki_ru_en"
                stats["repaired_kaikki_ru"] += 1
                halluc = _is_hallucinated_english(en, ru)
                unknown_tokens = _unknown_english_tokens(en)
            elif ce_gloss:
                en = ce_gloss
                repaired_by = "kaikki_ce"
                stats["repaired_kaikki_ce"] += 1
                halluc = _is_hallucinated_english(en, ru)
                unknown_tokens = _unknown_english_tokens(en)
            elif halluc == "music_hallucination":
                stripped_music = clean_text(MUSIC_RE.sub("", en))
                if stripped_music and not _is_hallucinated_english(stripped_music, ru):
                    en = stripped_music
                    repaired_by = "stripped_music_symbols"
                    stats["repaired_music_strip"] += 1
                    halluc = None
                    unknown_tokens = _unknown_english_tokens(en)

        en = _normalize_gloss_casing(en, ru, pos)

        chechen_latin = transliterate_noxciy(ch)
        russian_latin = transliterate_noxciy(ru)
        category = _derive_category(pos, len(ch.split()))

        dedup_key = (norm(ch), norm(ru), norm(en))
        if dedup_key in seen_dedup:
            stats["deduplicated"] += 1
            continue
        seen_dedup.add(dedup_key)

        entry = {
            "chechen_word": ch,
            "chechen_latin": chechen_latin,
            "english_translation": en,
            "russian_translation": ru,
            "russian_latin": russian_latin,
            "part_of_speech": pos,
            "pronunciation": pronunciation,
            "example_chechen": clean_text(row.get("example_chechen", "")),
            "example_chechen_latin": transliterate_noxciy(row.get("example_chechen", "")),
            "example_english": _decode_and_tidy_english(row.get("example_english", "")),
            "category": category,
        }
        cleaned_words.append(entry)
        pos_counts[pos or "(unknown)"] += 1
        cat_counts[category] += 1

        # Stage 4: Confidence Triage — auto-skip easy words, flag ONLY unusual/hard ones
        flags: list[str] = []
        if halluc:
            flags.append(f"halluc:{halluc}")
        if unknown_tokens and not repaired_by:
            flags.append(f"unknown_en:{','.join(unknown_tokens[:3])}")
        if CHECHEN_OCR_SUSPECT_RE.search(ch):
            if not (override and override.get("chechen_word")):
                flags.append("chechen_ocr_suspect")
        if len(ch.split()) == 1 and len(en.split()) >= 6 and not repaired_by:
            flags.append("verbose_en_for_1_word")

        if flags:
            stats["flagged_for_review"] += 1
            for fl in flags:
                review_reasons[fl.split(":", 1)[0]] += 1
            review_queue.append(
                {
                    "key": override_key,
                    "chechen_word": ch,
                    "chechen_latin": chechen_latin,
                    "russian_translation": ru,
                    "english_translation": en,
                    "part_of_speech": pos,
                    "flags": flags,
                }
            )
        else:
            stats["auto_verified_easy"] += 1

    sentences_path = DATA_DIR / "sentences.json.gz"
    words_clean_path = DATA_DIR / "words_clean.json.gz"
    review_queue_path = DATA_DIR / "review_queue.json"
    report_path = DATA_DIR / "cleanup_report.json"

    with gzip.open(sentences_path, "wt", encoding="utf-8") as fh:
        json.dump(sentences, fh, ensure_ascii=False)
    with gzip.open(words_clean_path, "wt", encoding="utf-8") as fh:
        json.dump(cleaned_words, fh, ensure_ascii=False)
    review_queue_path.write_text(
        json.dumps(review_queue, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    if apply_output:
        backup_path = DATA_DIR / "words_raw_backup.json.gz"
        if not backup_path.exists() and input_path.exists():
            shutil.copy2(input_path, backup_path)
            print(f"Backed up original dataset -> {backup_path}")
        shutil.copy2(words_clean_path, ROOT / "words_latin.json.gz")
        print(f"Applied cleaned dataset -> {ROOT / 'words_latin.json.gz'}")

    summary = {
        "raw_total": len(raw_data),
        "cleaned_words_total": len(cleaned_words),
        "sentences_extracted_total": len(sentences),
        "auto_verified_easy": stats["auto_verified_easy"],
        "flagged_for_review": stats["flagged_for_review"],
        "repairs": {
            "kaikki_ru_en": stats["repaired_kaikki_ru"],
            "kaikki_ce": stats["repaired_kaikki_ce"],
            "stripped_music_symbols": stats["repaired_music_strip"],
            "ru_gloss_override": stats["repaired_ru_override"],
            "curated_applied": stats["curated_applied"],
            "curated_dropped": stats["curated_dropped"],
            "ipa_added": stats["ipa_added"],
            "chechen_trimmed": stats["chechen_trimmed"],
            "chechen_char_fixed": stats["chechen_char_fixed"],
            "systemic_ocr_fixed": stats["systemic_ocr_fixed"],
            "deduplicated": stats["deduplicated"],
        },
        "sentence_reasons": dict(sentence_reasons.most_common()),
        "review_reasons": dict(review_reasons.most_common()),
        "pos_distribution": dict(pos_counts.most_common()),
        "category_distribution": dict(cat_counts.most_common()),
    }
    report_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== Cleanup & Triage Summary ===")
    print(f"Raw entries:               {summary['raw_total']:,}")
    print(f"Kept dictionary entries:   {summary['cleaned_words_total']:,} -> {words_clean_path}")
    print(f"Moved sentences/clauses:   {summary['sentences_extracted_total']:,} -> {sentences_path}")
    print(f"Auto-verified (easy/ok):   {summary['auto_verified_easy']:,}")
    print(f"Flagged hard/unusual:      {summary['flagged_for_review']:,} -> {review_queue_path}")
    print("\nRepairs applied:          ", summary["repairs"])
    print("Review queue breakdown:   ", summary["review_reasons"])
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean and triage Vaynakh Dictionary dataset.")
    parser.add_argument(
        "--input",
        type=Path,
        default=ROOT / "words_latin.json.gz",
        help="Input raw words JSON.GZ path (uses data/words_raw_backup.json.gz if present and --input omitted)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Overwrite words_latin.json.gz with the cleaned output (saving raw backup first).",
    )
    args = parser.parse_args()

    src = args.input
    backup = DATA_DIR / "words_raw_backup.json.gz"
    if src == ROOT / "words_latin.json.gz" and backup.exists():
        src = backup

    run_pipeline(src, apply_output=args.apply)


if __name__ == "__main__":
    main()
