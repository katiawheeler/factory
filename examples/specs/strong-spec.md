# Spec: Count words on any whitespace

Round: 1

## Summary
`count_words` splits on a single space, so extra spaces, tabs, and newlines inflate the count and an empty string counts as one word. Split on any run of whitespace instead. `textstat words` and `textstat stats` both get correct word counts.

## Acceptance criteria
- AC1: `python3 -m textstat words 'a  b  c'` prints `3` and exits 0. **Verify by:** `python3 -m textstat words 'a  b  c'; echo "exit $?"`
- AC2: Tabs and newlines separate words: `count_words("a\tb")` is 2 and `count_words("  one\ntwo  \n")` is 2. **Verify by:** T1
- AC3: Empty and whitespace-only text has 0 words: `python3 -m textstat words ''` prints `0`. **Verify by:** T2, and `python3 -m textstat words ''`
- AC4: `textstat stats` uses the fixed count: for a file containing `a  b\n`, it prints `lines 1 words 2 chars 5`. **Verify by:** T3, and `printf 'a  b\n' > /tmp/f.txt && python3 -m textstat stats /tmp/f.txt`
- AC5: Existing behavior is unchanged: the current tests in `tests/test_core.py` still pass. **Verify by:** `python3 -m unittest discover -s tests`

## Root cause
`core.count_words` returns `len(text.split(" "))`. `str.split(" ")` keeps empty strings between consecutive separators and treats tabs and newlines as part of a word, and `"".split(" ")` is `[""]`, length 1. Repro: `python3 -m textstat words 'a  b  c'` prints `5`.

## Approach
Change `count_words` in `textstat/core.py` to `return len(text.split())`. `str.split()` with no argument splits on runs of any whitespace and drops leading and trailing whitespace, so `""` and `"   "` give 0. No change to `cli.py` or `stats`.

## Out of scope
- Unicode word segmentation (hyphenated words, punctuation as separators).
- Changing how `stats` counts lines or characters.

## Test plan
- T1: `tests/test_core.py` `CountWordsTest.test_tabs_and_newlines`: asserts `count_words("a\tb") == 2` and `count_words("  one\ntwo  \n") == 2`.
- T2: `tests/test_core.py` `CountWordsTest.test_empty_and_blank`: asserts `count_words("") == 0` and `count_words("   ") == 0`.
- T3: `tests/test_core.py` `StatsTest.test_words_with_extra_spaces`: asserts `stats("a  b\n")["words"] == 2`.
Existing tests `test_single_spaces`, `test_one_word`, and `test_counts_lines_and_chars` must keep passing.

## Done when
AC1 to AC5 are verified, T1 to T3 exist and pass, and `python3 -m unittest discover -s tests` passes with no failures.

## Risks
- Callers that relied on the old count of empty strings: none in this repo (`count_words` is only used by `cli.py` and `stats`).

## Open questions
None.
