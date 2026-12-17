"""Deterministic reading-level calculations."""

import re
from typing import Optional


def count_syllables(word: str) -> int:
    """Count vowel runs with the specified silent-e adjustment."""
    w = re.sub("[^a-z]", "", word.lower())
    if not w:
        return 0
    n = len(re.findall("[aeiouy]+", w))
    if n > 1 and w.endswith("e") and not w.endswith(("ee", "le")):
        n -= 1
    return max(1, n)


def flesch_kincaid_grade(text: str) -> Optional[float]:
    """Return the unclamped grade, or None for text without words."""
    words = [token for token in text.split() if any(map(str.isalpha, token))]
    if not words:
        return None
    sentences = len(re.findall(r"[.!?]+", text)) or 1
    syllables = sum(map(count_syllables, words))
    return 0.39 * (len(words) / sentences) + 1.015 * (syllables / len(words)) - 15.59
