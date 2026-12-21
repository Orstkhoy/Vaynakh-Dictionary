"""Inspect the Vaynakh Dictionary dataset (.json / .json.gz) for quality issues.

Usage:
    python scripts/audit_dataset.py
    python scripts/audit_dataset.py --file words_latin.json.gz --samples 5
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vaynakh.config import Settings  # noqa: E402
from vaynakh.dataset import find_words_file, iter_raw_words  # noqa: E402
from vaynakh.transliteration import clean_text, make_latin_ascii_fallback, norm  # noqa: E402

CYRILLIC_RE = re.compile(r"[А-Яа-яЁёӀӏҐґІі]")
NON_ASCII_RE = re.compile(r"[^\x20-\x7E]")
DIGITS_OR_ABBREV_RE = re.compile(r"\d|[«»„“]")


def audit_dataset(path: Path, sample_limit: int = 5) -> None:
    total = 0
    invalid = 0
    categories: Counter[str] = Counter()
    pos_counts: Counter[str] = Counter()
    seen_exact: set[tuple[str, str, str]] = set()
    seen_chechen: Counter[str] = Counter()

    issues: dict[str, list[str]] = {
        "duplicate_exact": [],
        "missing_english": [],
        "english_equals_russian": [],
        "cyrillic_in_chechen_latin": [],
        "non_ascii_in_ascii_fallback": [],
        "long_chechen_entry_gt_50": [],
        "contains_digits_or_quotes": [],
        "uppercase_english_start": [],
        "has_examples": [],
        "has_pronunciation": [],
    }
    counts: Counter[str] = Counter()

    def record(bucket: str, sample: str) -> None:
        counts[bucket] += 1
        if len(issues[bucket]) < sample_limit:
            issues[bucket].append(sample)

    for raw in iter_raw_words(path):
        total += 1
        if not isinstance(raw, dict):
            invalid += 1
            continue

        chechen = clean_text(raw.get("chechen_word", ""))
        chechen_lat = clean_text(raw.get("chechen_latin", ""))
        english = clean_text(raw.get("english_translation", ""))
        russian = clean_text(raw.get("russian_translation", ""))
        cat = clean_text(raw.get("category", "")) or "(empty)"
        pos = clean_text(raw.get("part_of_speech", "")) or "(empty)"

        if not chechen:
            invalid += 1
            continue

        categories[cat] += 1
        pos_counts[pos] += 1
        seen_chechen[norm(chechen)] += 1

        exact_key = (norm(chechen), norm(russian), norm(english))
        if exact_key in seen_exact:
            record("duplicate_exact", f"{chechen} | {english}")
        else:
            seen_exact.add(exact_key)

        if not english:
            record("missing_english", f"{chechen} ({russian})")
        elif russian and norm(english) == norm(russian):
            record("english_equals_russian", f"{chechen} -> {english}")

        if chechen_lat and CYRILLIC_RE.search(chechen_lat):
            record("cyrillic_in_chechen_latin", f"{chechen} -> {chechen_lat}")

        ascii_val = make_latin_ascii_fallback(chechen_lat)
        if ascii_val and NON_ASCII_RE.search(ascii_val):
            record("non_ascii_in_ascii_fallback", f"{chechen_lat} -> {ascii_val}")

        if len(chechen) > 50:
            record("long_chechen_entry_gt_50", f"[{len(chechen)} chars] {chechen[:70]}...")

        if DIGITS_OR_ABBREV_RE.search(chechen) or DIGITS_OR_ABBREV_RE.search(english):
            record("contains_digits_or_quotes", f"{chechen} -> {english[:60]}")

        if english and english[0].isupper() and not english.isupper():
            record("uppercase_english_start", f"{chechen} -> {english[:60]}")

        if clean_text(raw.get("example_chechen", "")):
            record("has_examples", f"{chechen}")
        if clean_text(raw.get("pronunciation", "")):
            record("has_pronunciation", f"{chechen}")

    multi_homographs = sum(1 for _, c in seen_chechen.items() if c > 1)

    print(f"=== Dataset Audit: {path.name} ===")
    print(f"Total records:            {total:,}")
    print(f"Invalid / empty records:  {invalid:,}")
    print(f"Unique Chechen headwords: {len(seen_chechen):,} ({multi_homographs:,} appear >1x)")
    print(f"Categories:               {dict(categories.most_common(10))}")
    print(f"Parts of speech:          {dict(pos_counts.most_common(10))}")
    print("\n--- Quality Checks ---")
    for bucket in issues:
        print(f"  {bucket:<30} {counts[bucket]:>8,}")
        for sample in issues[bucket]:
            print(f"      e.g. {sample}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit Vaynakh Dictionary dataset quality.")
    parser.add_argument("--file", type=Path, default=None, help="Path to words JSON or JSON.GZ file")
    parser.add_argument("--samples", type=int, default=5, help="Sample entries per issue category")
    args = parser.parse_args()

    settings = Settings.from_env()
    target = args.file or find_words_file(settings)
    if not target or not target.exists():
        print("No dataset file found. Pass --file path/to/words_latin.json.gz", file=sys.stderr)
        raise SystemExit(1)

    audit_dataset(target, sample_limit=args.samples)


if __name__ == "__main__":
    main()
