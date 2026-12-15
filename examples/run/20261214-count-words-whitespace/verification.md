# Verification

Round: 1
Verdict: pass
Suite: pass

## Test suite
`python3 -m unittest discover -s tests` → 6 passed, 0 failed

## Acceptance criteria
### AC1: `python3 -m textstat words 'a  b  c'` prints `3` and exits 0
Result: verified
Evidence:
    $ python3 -m textstat words 'a  b  c'; echo "exit $?"
    3
    exit 0
Edge case tried: a single word, `python3 -m textstat words 'one'` → `1`

### AC2: Tabs and newlines separate words
Result: verified
Evidence:
    $ python3 -m unittest tests.test_core.CountWordsTest.test_tabs_and_newlines
    Ran 1 test ... OK
Edge case tried: reverted `core.py` in a scratch copy; T1 failed (`1 != 2`), so the test guards the fix

### AC3: Empty and whitespace-only text has 0 words
Result: verified
Evidence:
    $ python3 -m textstat words ''
    0
Edge case tried: only a tab and a newline, `python3 -m textstat words $'\t\n'` → `0`

### AC4: `textstat stats` uses the fixed count
Result: verified
Evidence:
    $ printf 'a  b\n' > /tmp/f.txt && python3 -m textstat stats /tmp/f.txt
    lines 1 words 2 chars 5
Edge case tried: an empty file → `lines 0 words 0 chars 0`

### AC5: Existing behavior is unchanged
Result: verified
Evidence:
    $ python3 -m unittest discover -s tests
    Ran 6 tests ... OK
    (test_single_spaces, test_one_word, and test_counts_lines_and_chars unchanged and passing)
Edge case tried: none needed beyond the suite

## Failures
None.
