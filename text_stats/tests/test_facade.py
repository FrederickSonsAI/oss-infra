from text_stats.facade import TextStats


def test_hello_world_analysis():
    result = TextStats("Hello world.").analyze()
    assert result["word_count"] == 2
    assert result["sentence_count"] == 1
    assert result["avg_words_per_sentence"] == 2.0
    assert result["syllable_count"] >= 2
    assert isinstance(result["flesch_kincaid_grade"], float)


def test_empty_text_analysis():
    result = TextStats("").analyze()
    assert result["word_count"] == 0
    assert result["sentence_count"] == 0
    assert result["avg_words_per_sentence"] == 0.0
    assert result["syllable_count"] == 0
    assert result["flesch_kincaid_grade"] == 0.0


def test_three_short_sentences():
    result = TextStats("One. Two. Three.").analyze()
    assert result["word_count"] == 3
    assert result["sentence_count"] == 3
    assert result["avg_words_per_sentence"] == 1.0


def test_syllable_estimation_deterministic():
    text = "The quick brown fox jumps over the lazy dog."
    stats1 = TextStats(text)
    stats2 = TextStats(text)
    result1 = stats1.analyze()
    result2 = stats2.analyze()
    assert result1["syllable_count"] == result2["syllable_count"]
    assert result1["flesch_kincaid_grade"] == result2["flesch_kincaid_grade"]


def test_flesch_kincaid_formula_matches():
    text = "This is a test sentence. It has multiple sentences. Each one adds complexity."
    result = TextStats(text).analyze()
    words = result["word_count"]
    sentences = result["sentence_count"]
    syllables = result["syllable_count"]
    if words > 0 and sentences > 0:
        expected = 0.39 * (words / sentences) + 11.8 * (syllables / words) - 15.59
        assert abs(result["flesch_kincaid_grade"] - expected) < 1e-10
    else:
        assert result["flesch_kincaid_grade"] == 0.0
