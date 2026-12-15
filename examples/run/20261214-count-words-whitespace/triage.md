# Triage

Verdict: proceed
Source: none

## Resolved input
Word counts are wrong when words are separated by anything other than a single space. From the input: "`python3 -m textstat words 'a  b  c'` prints 5, but there are 3 words", and "an empty string counts as 1 word".

## Classification
Type: bug
Size: S

## Relevant code
- `textstat/core.py`: `count_words` splits on a single space (`text.split(" ")`), so runs of spaces, tabs, and newlines produce empty "words". `stats` reuses it, so file stats are wrong too.
- `textstat/cli.py`: `words` and `stats` print `count_words` results; no change needed.
- `tests/test_core.py`: unittest tests for `count_words` and `stats`; run with `python3 -m unittest discover -s tests` (from README.md).

## Risks / constraints
- None. Everything can be verified here with the CLI and unittest; no browser or services.

## Open questions
None.
