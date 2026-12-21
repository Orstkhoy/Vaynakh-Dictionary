"""Unit tests for Discord bot formatting and quiz logic."""

from __future__ import annotations

import unittest

from vaynakh.bot.formatting import (
    get_multiple_choice_options,
    is_answer_correct,
    word_summary_lines,
    word_title,
)


class BotHelpersTest(unittest.TestCase):
    def setUp(self) -> None:
        self.word = {
            "chechen_word": "къамел",
            "chechen_latin": "q̇amel",
            "english_translation": "speech, conversation",
            "russian_translation": "разговор",
            "russian_latin": "razgovor",
        }

    def test_quiz_answer_accepts_exact_and_ascii_and_rejects_short_guesses(self) -> None:
        self.assertTrue(is_answer_correct("speech", self.word))
        self.assertTrue(is_answer_correct("conversation", self.word))
        self.assertTrue(is_answer_correct("qamel", self.word))
        self.assertTrue(is_answer_correct("q̇amel", self.word))
        self.assertTrue(is_answer_correct("разговор", self.word))

        # Single- and two-letter guesses must NOT pass substring matching
        self.assertFalse(is_answer_correct("a", self.word))
        self.assertFalse(is_answer_correct("pe", self.word))
        self.assertFalse(is_answer_correct("", self.word))
        self.assertFalse(is_answer_correct("wolf", self.word))

    def test_multiple_choice_deduplicates_distractors(self) -> None:
        pool = [
            {"english_translation": "prayer"},
            {"english_translation": "prayer"},  # duplicate distractor
            {"english_translation": "wolf"},
            {"english_translation": "water"},
        ]
        mc = get_multiple_choice_options(self.word, pool)
        self.assertIsNotNone(mc)
        assert mc is not None
        self.assertEqual(len(mc["options"]), 4)
        self.assertIn(mc["correct_letter"], {"A", "B", "C", "D"})
        self.assertEqual(mc["options"][mc["correct_index"]], self.word)

    def test_formatting_helpers(self) -> None:
        self.assertEqual(word_title(self.word), "къамел  •  q̇amel")
        summary = word_summary_lines(self.word)
        self.assertIn("q̇amel", summary)
        self.assertIn("speech, conversation", summary)


if __name__ == "__main__":
    unittest.main()
