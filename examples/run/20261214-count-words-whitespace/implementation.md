# Implementation

Round: 1
Status: done

## Changes
- `textstat/core.py`: `count_words` splits on any run of whitespace (`text.split()`).
- `tests/test_core.py`: added T1 `test_tabs_and_newlines`, T2 `test_empty_and_blank`, and T3 `test_words_with_extra_spaces`.

## Addressed
None (round 1).

## Checks run
- `python3 -m unittest discover -s tests`: pass (6 tests)

## Deviations from spec
None.
