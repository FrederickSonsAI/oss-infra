"""Public facade exposing TextStats class for end-user API."""

from text_stats.analyzer import count_words, count_sentences, avg_words_per_sentence
from text_stats.syllables import count_syllables_in_text
from text_stats.readability import flesch_kincaid_grade


class TextStats:
    """Analyze text and return statistics including word count, sentence count,
    average words per sentence, syllable estimate, and Flesch-Kincaid grade level.
    """

    def __init__(self, text: str) -> None:
        """Initialize with the text to analyze.

        Args:
            text: The input text string to analyze.
        """
        self._text = text

    def analyze(self) -> dict:
        """Analyze the text and return a dictionary of statistics.

        Returns:
            A dictionary containing:
            - word_count: Number of words in the text
            - sentence_count: Number of sentences in the text
            - avg_words_per_sentence: Average words per sentence (float)
            - syllable_count: Estimated total syllable count
            - flesch_kincaid_grade: Flesch-Kincaid grade level (float)
        """
        word_count = count_words(self._text)
        sentence_count = count_sentences(self._text)
        avg_wps = avg_words_per_sentence(word_count, sentence_count)
        syllable_count = count_syllables_in_text(self._text)
        fk_grade = flesch_kincaid_grade(word_count, sentence_count, syllable_count)

        return {
            "word_count": word_count,
            "sentence_count": sentence_count,
            "avg_words_per_sentence": avg_wps,
            "syllable_count": syllable_count,
            "flesch_kincaid_grade": fk_grade,
        }
