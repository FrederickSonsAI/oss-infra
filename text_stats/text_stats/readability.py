def flesch_kincaid_grade(word_count: int, sentence_count: int, syllable_count: int) -> float:
    """Compute Flesch-Kincaid grade level: 0.39 * (words/sentences) + 11.8 * (syllables/words) - 15.59. Returns 0.0 if word_count or sentence_count is 0."""
    if word_count == 0 or sentence_count == 0:
        return 0.0
    words_per_sentence = word_count / sentence_count
    syllables_per_word = syllable_count / word_count
    grade = 0.39 * words_per_sentence + 11.8 * syllables_per_word - 15.59
    return grade
