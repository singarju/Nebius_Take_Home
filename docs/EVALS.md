# Evaluation details

Full method and results for both loops. The README holds the summary.

## Verifier eval

Two questions. When the verifier says "Passed", how often is the answer wrong? How often does the verifier reject a good answer?

Method. Each case is one JSON line: a question, its sources, an answer and a human label. `cited-agent eval` replays every case through the verifier. No model call happens, so the run is free and gives the same result each time. A false accept is an incorrect answer the verifier passed. A false reject is a correct answer the verifier failed. Each rate has a 95% Wilson interval, which stays accurate at small n.

Data. 28 cases in [`evals/cases.jsonl`](../evals/cases.jsonl).

| | Regression | Held-out | Total |
|---|---|---|---|
| Synthetic | 12 | 8 | 20 |
| Live | 0 | 8 | 8 |
| Correct / incorrect | 6 / 6 | 4 / 12 | 10 / 18 |

- Synthetic cases use invented sources, marked `[synthetic]`, with `example.com` URLs. Ten topics, one correct and one incorrect answer each. The number, fake-source and uncited errors were written by hand. An adversarial agent wrote the wrong-meaning errors, under orders to keep every number and citation valid.
- Live cases are real runs saved with `--capture`. The first two came from runs which also drove fixes (the date and citation-format changes). For live data, the held-out set is not clean. The other six are the answers to the 6 agent-eval questions.
- Labels. A second agent labeled every case blind, with no IDs, notes or verifier output. The agent agreed on all 28. This is weak evidence. The errors were planted, and the labeler shares a model family with the author. I decided the borderline `velo-ok` case and signed off the labels and error types of all 8 live cases. My first sign-off on the other cases was one pass over a summary table. After an adversarial review flagged this, an agent rewrote each case's notes to record the check against each source.
- Sets. Only the regression set gates. A test fails if a question appears in both sets.

Results (full output in [`docs/sample_report.txt`](sample_report.txt)):

| Error type | False accepts | 95% CI |
|---|---|---|
| number | 0 / 2 | 0–66% |
| fake_source | 0 / 4 | 0–49% |
| uncited | 0 / 2 | 0–66% |
| wrong_meaning | 7 / 10 | 40–89% |
| False rejects (correct answers) | 1 / 10 | 2–40% |

What the results show:

- The zero false accepts for number, fake_source and uncited are close to circular. Those cases test exactly those rules. The results show the rules run. The results do not show the rules are complete. The verifier still accepts a changed unit ("$38 million" for 38%), swapped figures, numbers in words, and a number with a coincidental match. Each gap has a `test_known_gap_*` test in `tests/test_verifier.py`.
- The verifier does not check meaning. Swapped entities, reversed claims and narrowed scope pass. On live answers, meaning is the main failure: the verifier passed 4 of the 6 live wrong-meaning answers. The verifier caught both live fake-source answers (no search, then an invented `[S1]`).
- The verifier rejected 3 wrong-meaning cases. 2 rejections had unrelated causes: an uncited filler sentence, and rounded numbers in a live answer. The third, `live-fd25da55`, cites S4 for a figure only S3 holds. The number check catches this. The scorer compares verdicts, not reasons, so the true miss rate is likely above 7 of 10.
- The one false reject opened with "Here is what the study found." Strict per-sentence citation punishes filler.
- With n = 2 to 10 per error type, these numbers are a smoke check. They are not proof of trust.

Gate. `evals/baseline.json` stores the regression false accept and false reject rates (17% each). `cited-agent eval` exits 1 if either rate rises. A gate on false accepts alone would pass a verifier which rejects everything. A test checks for this failure. `--write-baseline` refuses to raise a rate without `--force`. CI runs the gate on every push.

To add a live case:

1. Run `ask --capture`. The command saves the case with `label: null`, and the loader rejects the case.
2. Set `label` and `error_type`.
3. Put a blind second label in `agent_label`.
4. In `notes`, write what you checked and add a `human:` sign-off.
5. Append the case to `evals/cases.jsonl`.

A test fails if a case lacks the second label or the sign-off.


## Agent eval

The verifier eval replays saved answers. A prompt or model change which makes the agent worse stays invisible to the verifier eval. The agent eval re-runs the live agent on the 6 fixed questions in [`evals/questions.txt`](../evals/questions.txt). Each run writes one file per prompt version and model to [`evals/agent_runs/`](../evals/agent_runs/). The file records the pass rate on the first answer and after repair, empty answers, searches, tokens and seconds. `--compare` exits 1 if a pass rate falls or empty answers rise. `--capture` saves the answers for labeling. This path moves agent answers into the verifier eval.

The agent eval measures citation discipline, not truth. The verifier passes most wrong-meaning answers, so a pass is no proof of a correct answer.

| Run | Prompt | Passed first try | Passed after repair | Mean searches | Mean tokens in/out |
|---|---|---|---|---|---|
| 1 | `3df3b9e0` | 2 / 6 | 2 / 6 | 0.67 | 3,452 / 282 |
| 2 (`【S#】` accepted) | `1fa1f4ee` | 1 / 6 | 3 / 6 | 1.5 | 8,568 / 344 |
| 3 (same as run 2) | `1fa1f4ee` | 5 / 6 | 5 / 6 | 1.17 | 3,818 / 224 |

What the runs show:

- The agent skipped search. In run 1, the agent answered 2 of 6 questions with no search and cited `[S1]` and `[S2]`. One answer asked the user to pick a time range instead of a search. The verifier rejected both as `fake_source`. The prompt now requires a search before every answer. The change is not yet measured live. Run `agent-eval --compare` against run 3 to measure it.
- The model drifted to `【S2】` citations in 3 of 3 affected live runs. The repair prompt named the `[S1]` format, and the drift continued. The verifier now reads `【S2】` and `【S2†L3】` as `[S2]`. The runs do not show whether this change helped (see the next point).
- Run-to-run variation hides the signal at n = 6. Runs 2 and 3 used the same prompt and model. The first-try pass rate went from 1/6 to 5/6. Run 2 also failed `--compare` against run 1, after a change which only made the verifier more lenient. A `--compare` failure on one run of 6 questions tells you to look. The failure is not a verdict. The check needs several runs per question, or many more questions, before the check gates anything.

The agent eval is not in CI. The agent eval needs keys and is not deterministic.


## Known gaps

- Meaning is not checked. See the results above.
- The number check is shallow. The check asks only whether each number appears in a cited source. `test_known_gap_*` tests pin the gaps. The check is also strict in the other direction: the verifier flags "$16 billion" for "$16.28 billion".
- Sentence splitting is a heuristic, not a parser. The splitter handles common abbreviations. More than three words after a sentence's last citation count as uncited, unless the citation sits in a leading attribution ("According to its report [S1], ..."). When the splitter is unsure whether "U.S." ends a sentence, the splitter splits. A correct "U.S. Treasury" sentence then fails.
- The agent skipped search on some questions. The prompt now forbids this. No live run has measured the fix.
- Small, mostly synthetic data. 28 verifier cases (20 synthetic) and 6 agent questions. Agent-written attacks match errors an agent finds easy to write. The first two live held-out cases came from runs which drove fixes.
- The agent compare gate is noisy at n = 6. One unchanged prompt scored 1/6 and 5/6 on the first try. The agent eval is not in CI.
- Search results are Tavily snippets. A claim true on the page but absent from the snippet counts as unsupported.
- Not tested offline: `init_chat_model` providers other than Nebius, and the `ask` path when a run raises an error. Line coverage is 99%.
