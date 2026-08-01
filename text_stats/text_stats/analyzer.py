import re
from typing import List


def count_words(text: str) -> int:
    """Count words in text using whitespace splitting after normalizing punctuation."""
    if not text:
        return 0
    # Normalize punctuation: replace common punctuation with spaces
    normalized = re.sub(r"[^\w\s']", " ", text)
    # Split on whitespace and filter empty strings
    words = [w for w in normalized.split() if w]
    return len(words)


def count_sentences(text: str) -> int:
    """Count sentences by splitting on period, exclamation, and question marks followed by whitespace or end of string."""
    if not text:
        return 0
    # Split on sentence-ending punctuation followed by whitespace or end of string
    # This regex matches . ! ? followed by whitespace or end of string
    sentences = re.split(r"[.!?](?:\s+|$)", text)
    # Filter out empty strings
    sentences = [s for s in sentences if s.strip()]
    return len(sentences)


def avg_words_per_sentence(word_count: int, sentence_count: int) -> float:
    """Compute average words per sentence; returns 0.0 if sentence_count is 0."""
    if sentence_count == 0:
        return 0.0
    return word_count / sentence_count
