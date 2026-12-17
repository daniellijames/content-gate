"""Offline tests for contentgate.reading: the frozen Flesch-Kincaid algorithm.

The expected grades below are FROZEN values from SPEC.md's frozen table and
are asserted exactly as frozen (assertAlmostEqual, 3 decimals) — they are
never recomputed here and never "fixed" to match an implementation.
"""

import os
import sys
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from contentgate.reading import count_syllables, flesch_kincaid_grade  # noqa: E402


class FrozenGradeTableTests(unittest.TestCase):
    """The frozen SPEC table, asserted exactly as frozen (3 decimals)."""

    def test_cat_mat_grade(self):
        grade = flesch_kincaid_grade("The cat sat on the mat.")
        self.assertAlmostEqual(grade, -12.235, places=3)

    def test_quick_brown_fox_grade(self):
        grade = flesch_kincaid_grade(
            "The quick brown fox jumps over the lazy dog.")
        self.assertAlmostEqual(grade, -10.839444, places=3)

    def test_committee_grade(self):
        grade = flesch_kincaid_grade(
            "The committee deliberately reviewed the documentation and "
            "recommended significant modifications to the process. They also "
            "asked for a simpler plan.")
        self.assertAlmostEqual(grade, -9.30475, places=3)

    def test_no_punctuation_words_grade(self):
        grade = flesch_kincaid_grade("This post contains no punctuation words")
        self.assertAlmostEqual(grade, -11.7275, places=3)

    def test_empty_text_is_none(self):
        self.assertIsNone(flesch_kincaid_grade(""))

    def test_whitespace_only_text_is_none(self):
        self.assertIsNone(flesch_kincaid_grade("   "))


class NegativeGradeTests(unittest.TestCase):
    """Grades are never clamped: negative values pass through as-is."""

    def test_negative_grades_pass_through(self):
        cases = [
            ("The cat sat on the mat.", -12.235),
            ("The quick brown fox jumps over the lazy dog.", -10.839444),
            ("This post contains no punctuation words", -11.7275),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                grade = flesch_kincaid_grade(text)
                self.assertIsNotNone(grade)
                self.assertLess(grade, 0.0)
                self.assertAlmostEqual(grade, expected, places=3)

    def test_grade_is_float_when_words_exist(self):
        self.assertIsInstance(
            flesch_kincaid_grade("The cat sat on the mat."), float)


class UnicodeSafetyTests(unittest.TestCase):
    """Unicode input must not raise."""

    def test_unicode_text_does_not_raise(self):
        text = "Zöophiliac café naïve résumé — an entirely generic sentence!!"
        grade = flesch_kincaid_grade(text)
        self.assertIsInstance(grade, float)

    def test_digits_and_symbols_only_is_none(self):
        self.assertIsNone(flesch_kincaid_grade("123 456 !!! ..."))


class CountSyllablesTests(unittest.TestCase):
    """count_syllables follows the frozen syllable rules."""

    def test_frozen_syllable_cases(self):
        cases = [
            ("cat", 1), ("the", 1), ("code", 1), ("make", 1), ("bee", 1),
            ("apple", 2), ("little", 2), ("banana", 3), ("school", 1),
            ("xyz", 1), ("", 0), ("cafe", 1),
        ]
        for word, expected in cases:
            with self.subTest(word=word):
                self.assertEqual(count_syllables(word), expected)


if __name__ == "__main__":
    unittest.main()