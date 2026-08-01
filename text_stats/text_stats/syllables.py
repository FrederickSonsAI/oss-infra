"""Heuristic syllable estimation for English words (stdlib only)."""

import re


def estimate_syllables(word: str) -> int:
    """Estimate syllable count for a single word using vowel-group heuristic.

    Args:
        word: A single word (alphabetic characters, case-insensitive).

    Returns:
        Estimated syllable count, at least 1.
    """
    if not word:
        return 0

    word = word.lower().strip()
    # Remove non-alphabetic characters
    word = re.sub(r"[^a-z]", "", word)
    if not word:
        return 0

    # Count vowel groups (a, e, i, o, u, y)
    vowel_groups = re.findall(r"[aeiouy]+", word)
    count = len(vowel_groups)

    # Adjust for silent 'e' at the end (but not for words ending in 'le' with consonant before)
    if word.endswith("e") and not word.endswith("le"):
        if count > 1:
            count -= 1

    # Ensure at least 1 syllable
    return max(1, count)


def count_syllables_in_text(text: str) -> int:
    """Sum syllable estimates for all words in text.

    Args:
        text: Input text possibly containing multiple words and punctuation.

    Returns:
        Total estimated syllable count across all words.
    """
    if not text:
        return 0

    # Split on whitespace to get words
    words = text.split()
    total = 0
    for word in words:
        total += estimate_syllables(word)
    return total
