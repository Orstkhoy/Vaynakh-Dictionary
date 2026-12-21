"""Embed formatting, word card rendering, and quiz grading helpers."""

from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import Any

import discord

from vaynakh.bot.config import BRAND_FOOTER, BRAND_NAME, COLOR_PRIMARY, COLOR_RED
from vaynakh.transliteration import make_latin_ascii_fallback


def safe_text(value: Any, fallback: str = "—") -> str:
    text = "" if value is None else str(value).strip()
    return text if text else fallback


def cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def premium_embed(
    title: str,
    *,
    description: str | None = None,
    color: int = COLOR_PRIMARY,
    interaction: discord.Interaction | None = None,
    bot_avatar_url: str | None = None,
) -> discord.Embed:
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_author(name=BRAND_NAME, icon_url=bot_avatar_url)

    footer = BRAND_FOOTER
    if interaction:
        footer += f" • requested by {interaction.user.display_name}"
    embed.set_footer(text=footer)
    return embed


def word_title(word: dict[str, Any]) -> str:
    chechen = safe_text(word.get("chechen_word"))
    latin = safe_text(word.get("chechen_latin"), "")
    return f"{chechen}  •  {latin}" if latin else chechen


def word_summary_lines(word: dict[str, Any], *, include_example: bool = True) -> str:
    chechen = safe_text(word.get("chechen_word"))
    chechen_latin = safe_text(word.get("chechen_latin"), "")
    russian = safe_text(word.get("russian_translation"), "")
    russian_latin = safe_text(word.get("russian_latin"), "")
    english = safe_text(word.get("english_translation"), "")

    lines: list[str] = []
    if chechen_latin:
        lines.append(f"**{chechen}**  ·  `{chechen_latin}`")
    else:
        lines.append(f"**{chechen}**")

    if russian or russian_latin:
        if russian and russian_latin:
            lines.append(f"🇷🇺 {russian}  ·  `{russian_latin}`")
        elif russian:
            lines.append(f"🇷🇺 {russian}")
        else:
            lines.append(f"🇷🇺 `{russian_latin}`")

    if english:
        lines.append(f"🇺🇸 {english}")

    example_chechen = safe_text(word.get("example_chechen"), "")
    example_chechen_latin = safe_text(word.get("example_chechen_latin"), "")
    example_english = safe_text(word.get("example_english"), "")

    if include_example and (example_chechen or example_english):
        example_parts: list[str] = []
        if example_chechen:
            example_parts.append(f"“{example_chechen}”")
        if example_chechen_latin:
            example_parts.append(f"`{example_chechen_latin}`")
        if example_english:
            example_parts.append(f"→ {example_english}")
        lines.append("💬 " + "  ".join(example_parts))

    return cut("\n".join(lines), 650)


def compact_word_line(word: dict[str, Any]) -> str:
    chechen = safe_text(word.get("chechen_word"))
    latin = safe_text(word.get("chechen_latin"), "")
    english = safe_text(word.get("english_translation"), "")
    russian = safe_text(word.get("russian_translation"), "")
    russian_latin = safe_text(word.get("russian_latin"), "")

    title = f"**{chechen}**"
    if latin:
        title += f" · `{latin}`"

    parts: list[str] = []
    if russian:
        parts.append(f"🇷🇺 {russian}")
    if russian_latin:
        parts.append(f"`{russian_latin}`")
    if english:
        parts.append(f"🇺🇸 {english}")

    return cut(f"{title}\n" + " · ".join(parts), 300)


def get_main_translation(word: dict[str, Any]) -> str:
    return safe_text(
        word.get("english_translation"),
        safe_text(word.get("russian_translation"), ""),
    )


def normalize_answer(value: str) -> str:
    return value.strip().casefold()


def is_answer_correct(user_answer: str, word: dict[str, Any]) -> bool:
    """Check whether a quiz answer matches any valid spelling or translation.

    Supports diacritic-free ASCII Latin matches and requires at least 3 characters
    for substring matching so single-letter guesses cannot pass.
    """
    answer = normalize_answer(user_answer)
    answer_ascii = make_latin_ascii_fallback(user_answer)
    if not answer:
        return False

    accepted_raw = {
        normalize_answer(str(word.get("english_translation", ""))),
        normalize_answer(str(word.get("russian_translation", ""))),
        normalize_answer(str(word.get("chechen_word", ""))),
        normalize_answer(str(word.get("chechen_latin", ""))),
        normalize_answer(str(word.get("russian_latin", ""))),
    }
    accepted_raw.discard("")

    accepted_ascii = {
        make_latin_ascii_fallback(str(word.get("chechen_latin", ""))),
        make_latin_ascii_fallback(str(word.get("russian_latin", ""))),
    }
    accepted_ascii.discard("")

    if answer in accepted_raw or (answer_ascii and answer_ascii in accepted_ascii):
        return True

    if len(answer) < 3:
        return False

    # Allow matching one gloss inside comma/semicolon-separated translations or close substrings.
    for candidate in accepted_raw:
        if len(candidate) >= 3 and (answer in candidate or candidate in answer):
            return True
    if len(answer_ascii) >= 3:
        for candidate in accepted_ascii:
            if len(candidate) >= 3 and (answer_ascii in candidate or candidate in answer_ascii):
                return True
    return False


def get_multiple_choice_options(
    correct_word: dict[str, Any],
    all_words: list[dict[str, Any]],
) -> dict[str, Any] | None:
    correct_value = normalize_answer(get_main_translation(correct_word))

    seen_values = {correct_value}
    available: list[dict[str, Any]] = []
    for candidate in all_words:
        val = normalize_answer(get_main_translation(candidate))
        if val and val not in seen_values:
            seen_values.add(val)
            available.append(candidate)

    if len(available) < 3:
        return None

    options = [correct_word] + random.sample(available, 3)
    random.shuffle(options)
    correct_index = options.index(correct_word)

    return {
        "options": options,
        "correct_index": correct_index,
        "correct_letter": chr(65 + correct_index),
    }


def api_down_embed(
    api_url: str,
    *,
    interaction: discord.Interaction | None = None,
    bot_avatar_url: str | None = None,
) -> discord.Embed:
    return premium_embed(
        "API offline",
        description=(
            "I could not reach the dictionary API.\n\n"
            "**Start it first:**\n"
            "`python app.py`\n\n"
            f"Configured API URL: `{api_url}`"
        ),
        color=COLOR_RED,
        interaction=interaction,
        bot_avatar_url=bot_avatar_url,
    )
