# Examples

Worked examples of what the factory writes, for people and for agents. Each one is checked by `state.py check-spec`, and CI runs the same checks.

| Path | What it shows | `check-spec` |
|---|---|---|
| [`specs/strong-spec.md`](specs/strong-spec.md) | A spec that follows the template: observable criteria, each linked to a command or a test plan item | passes |
| [`specs/weak-spec.md`](specs/weak-spec.md) | The same bug, specified badly; see [why it's weak](#why-the-weak-spec-is-weak) | fails on purpose |
| [`run/20261214-count-words-whitespace/`](run/20261214-count-words-whitespace/) | A whole run folder, stopped at ship approval | passes |

All three use the bug in the eval fixture ([`testing/evals/fixture/`](../testing/evals/fixture/)): `python3 -m textstat words 'a  b  c'` prints `5`, because `count_words` splits on a single space.

Check them yourself from the repo root:

```sh
S=.agents/skills/factory/scripts/state.py
python3 $S check-spec examples/specs/strong-spec.md
python3 $S check-spec examples/specs/weak-spec.md     # exits 1 and lists the problems
python3 $S check-spec examples/run/20261214-count-words-whitespace/spec.md
```

## Why the weak spec is weak

`check-spec` catches the structural problems:

```text
- it needs a 'Round: <N>' line under the title
- missing required sections: '## Done when', '## Risks'
- required sections are out of order; the order is Summary, Acceptance criteria, Approach, Out of scope, Test plan, Done when, Risks, Open questions
- '## Out of scope' is empty; write 'None.' if there is nothing to say
- drop the checkbox: write '- AC1: ...', not '- [ ] ...'
- drop the checkbox: write '- AC2: ...', not '- [ ] ...'
- criteria must be numbered AC1, AC2, ... in order; found AC1, AC2, AC4
- AC1 isn't observable ('works correctly'); name the output, state, or result to check
- AC1's Verify by needs a command in backticks or a test plan item (T1, T2, ...)
- AC2 has no '**Verify by:**' on its first line
- AC4 links to T3, which the test plan doesn't list as '- Tn: ...'
```

A human reviewer at checkpoint 1 should also catch what no check can:

- **The summary doesn't say what's wrong.** "Word counting is broken" gives implement nothing to go on. The strong spec names the cause (`text.split(" ")`) and the repro.
- **"Edge cases are handled" names no edge cases.** Which ones? The strong spec lists them: runs of spaces, tabs, newlines, empty and blank text, and `stats` using the same count.
- **"Tests pass" isn't a behavior.** It's true of a change that deletes the failing test. Criteria describe what a user or caller sees.
- **The approach hedges.** "Probably a regex or split differently" leaves the design to implement, so review has nothing to hold it to.
- **The open question has no default.** Without `**Default if unanswered:**`, the human has to answer before work can start, and nobody knows what happens if they don't.

## The sample run

[`run/20261214-count-words-whitespace/`](run/20261214-count-words-whitespace/) is a real run folder, made by driving `state.py` (`new`, `next`, `answer`) on a copy of the fixture, with hand-written stage outputs and a real fix and tests committed in the run's worktree. It stopped at checkpoint 2, waiting for **Ship**. Paths were changed to `/path/to/textstat`, the `.lock` file was left out, and the token counts are made up.

| File | Written by |
|---|---|
| `input.md` | `state.py new`, from the raw input |
| `state.json` | `state.py` only: stage, rounds, usage, and every transition |
| `triage.md` | triage: verdict `proceed`, type `bug`, size `S` |
| `spec.md` | spec, approved at checkpoint 1 |
| `feedback.md` | `state.py answer`: the checkpoint 1 approval |
| `implementation.md` | implement, after committing the fix and three tests |
| `review.md` | review: `approve`, with each criterion mapped to its test |
| `verification.md` | verify: `pass`, with evidence and an edge case per criterion |

The run branch's change:

```diff
-    return len(text.split(" "))
+    return len(text.split())
```

plus `test_tabs_and_newlines` (T1), `test_empty_and_blank` (T2), and `test_words_with_extra_spaces` (T3) in `tests/test_core.py`.
