# text_stats

Stdlib-only text statistics: word and sentence counts, a heuristic syllable
estimate, and a Flesch-Kincaid grade-level score.

Published on PyPI as `fs-text-stats`; the import name stays `text_stats`.

## Install

```bash
pip install fs-text-stats
```

## What it does

`TextStats(text).analyze()` returns a `dict` with:

- `word_count` — words in the text, found by replacing anything that isn't a
  word character, whitespace, or apostrophe with a space, then splitting on
  whitespace.
- `sentence_count` — sentences, found by splitting on `.`, `!`, or `?`
  followed by whitespace or the end of the string, then dropping any blank
  pieces.
- `avg_words_per_sentence` — `word_count / sentence_count` as a float, or
  `0.0` when there are no sentences.
- `syllable_count` — the sum of a per-word syllable estimate: count
  contiguous vowel groups (`a`, `e`, `i`, `o`, `u`, `y`) in the lowercased,
  letters-only word, then drop one if the word ends in a silent `e` (but not
  `le`). Every non-empty word counts as at least 1 syllable.
- `flesch_kincaid_grade` — `0.39 * (words / sentences) + 11.8 * (syllables /
  words) - 15.59`, or `0.0` when there are no words or no sentences.

Empty input (`""`) returns all-zero counts and `0.0` for both float fields.
Everything is deterministic: the same text always produces the same result.

Zero dependencies. Everything is Python standard library (`re`, `typing`) —
no network calls, no global state.

## Usage

```python
from text_stats.facade import TextStats

result = TextStats("Hello world.").analyze()
print(result["word_count"])             # 2
print(result["sentence_count"])         # 1
print(result["avg_words_per_sentence"]) # 2.0
print(result["syllable_count"])         # >= 2
print(result["flesch_kincaid_grade"])   # float
```

There is no package-level re-export — the facade lives at
`text_stats.facade.TextStats`, so import it from there (as above), not from
`text_stats` directly.

## Known limitations

- The syllable estimate is a simple vowel-group heuristic, not a dictionary
  or phonetic lookup. It is deterministic and fast but will misjudge words
  with irregular English spelling (e.g. silent letters other than a trailing
  `e`, diphthongs, or borrowed words).
- Sentence splitting is punctuation-based (`.`/`!`/`?` + whitespace or
  end-of-string). Abbreviations like "Dr." or decimal numbers like "3.14"
  inside a sentence will be miscounted as sentence boundaries.
- `word_count` treats any run of non-word/non-space/non-apostrophe
  characters as a separator, so hyphenated words split into two words and
  standalone punctuation is never counted.

## Tests

`tests/test_facade.py` is a pytest-discoverable test file with 5 tests
covering the behavioral spec above: the worked "Hello world." example,
all-zero output on empty input, a three-short-sentences case, determinism of
repeated analysis on the same text, and an exact-formula check of the
Flesch-Kincaid calculation against its independently-computed expected
value. This package ships as a faithful transcription of its internal
source and existing test file; while preparing this release the shipped
test suite was also run locally (Python 3.12 + pytest) against the exact
files in this package: 5 passed / 0 failed.

```bash
pip install -e .
pytest -q
```

## License

MIT — see [LICENSE](LICENSE).
