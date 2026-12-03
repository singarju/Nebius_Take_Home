# Decisions log

Each entry gives the decision, the rejected option and the reason.

## Scope

### One problem: trust in cited answers

Rejected: integrations, a UI or a customer-specific workflow. The brief asks for a small thing done well. Citation trust is the first problem a search company's customers hit.

## Agent

### Cite registry IDs, not URLs

Rejected: ask the model for URLs and check them against the results. Models write plausible URLs which differ by one path segment. An unknown ID fails an exact-match check.

### LangChain `create_agent` with middleware

Middleware handles search limits (`ToolCallLimitMiddleware`), retries (`ToolRetryMiddleware`) and tracing. Rejected: a hand-written loop, which means more code to test and read.

### Tavily client called directly, not `langchain-tavily`

The direct client gives control of timeout, result count and output format. The tool returns compact text instead of raw JSON, which saves tokens.

### One repair pass

Rejected: repair until the check passes. Each pass adds cost. A model which ignored a precise correction once seldom fixes the error on the third try. In three live `ask` runs and two agent-eval runs, the repair pass fixed 4 of 12 failed checks. This rate is low. The agent eval exists to show whether a better repair prompt raises the rate.

### Hidden reasoning off for Nemotron 3 Nano

Found live: reasoning used the whole output budget (8,343 tokens) and returned an empty answer. Rejected: a higher `max_tokens`, which keeps the cost and latency. The verifier and the repair pass do the error check instead. Trade-off: answers to hard questions are possibly less thorough.

### Today's date in the system prompt, plus an optional `time_range` on search

Found live: the model answered "this year" with 2024 data.

### Model chosen by one `provider:model` option

`init_chat_model` does not support Nebius, so Nebius uses its own class. Every other provider goes through `init_chat_model`.

## Verifier

### Deterministic checks only

Rejected for now: an LLM judge or an entailment model. Both cost money and time per answer and need their own eval. The README names this check as the next step, and the verifier eval exists to measure the new check.

### Numbers must appear verbatim, after comma removal

Rejected: fuzzy or unit-aware matching. Such matching accepts "$16 billion" for "$16.28 billion", a figure the reader does not find in the source. Cost: some false rejects.

### Every sentence must cite

Rejected: an exemption for short or filler sentences. One rule for every sentence is simpler to explain and to measure. Cost: one measured false reject, from "Here is what the study found."

### Empty answers fail

Found live: an empty answer has zero claims, so "every claim is cited" was true with nothing to check.

### Full-width citations read as IDs (reversed decision)

First decision: treat `【S1†L2】` as uncited and name the `[S1]` format in the repair prompt. The agent eval then showed the model drift to `【S2】` in 3 of 3 affected runs, despite the prompt. I reversed the decision. The verifier now reads `【S2】` and `【S2†L3】` as `[S2]`, and still checks the IDs and numbers.

### Sentence splitting closes the gaps a review found

Uncited text hid after a lowercase start, after an opening parenthesis, and after a sentence's last citation. Now any sentence break counts, common abbreviations re-join, and more than three words after the last citation count as uncited. Rejected: a full sentence parser, too much code for the gain.

### When unsure, split

A second review found two more holes. A re-join after any initialism let "... in the U.S. Lumora is the leader [S1]." hide an uncited sentence. The tail rule rejected "According to its report [S1], revenue rose 38%." Now "U.S.", "etc." and "Inc." re-join only before a lowercase word or a number. A citation in a leading attribution covers the whole sentence. Cost: a false reject on "the U.S. Treasury ...". A false reject is visible and a false accept is not, so I chose the false reject.

### Number-check gaps pinned, not fixed

A changed unit, swapped figures, numbers in words and coincidental matches all pass. A fix needs to match each number to what the number measures, which is the meaning check. Each gap is a `test_known_gap_*` test, so a fix shows up as a test change.

## Eval

### Two evals

The verifier eval replays saved answers with no model calls. The eval is free and deterministic and gates CI. The eval does not see a prompt or model change. The agent eval re-runs the live agent on fixed questions to cover those changes. Rejected: one eval for both jobs, which puts a noisy, paid, key-dependent run in CI.

### Gate on false rejects too

An adversarial review showed a verifier which rejects everything had 0% false accepts and passed the first gate. `--write-baseline` also refuses to raise a rate without `--force`, so the bar does not drift up by accident.

### Agent eval measures citation discipline, not truth

Truth needs labels. The agent eval's `--capture` feeds answers into the labeled set. The compare step proved noisy at 6 questions: two runs of one unchanged prompt passed 1/6 and 5/6 on the first try. So the compare step informs and does not gate. Run file names include the start time. Repeat runs are necessary, and a date-only name let one run overwrite another.

### Agent search skips: prompt rule added, not yet measured

The agent eval found 2 of 6 answers with no search and invented citations. The first PR reported the problem and left the fix for a later change. The system prompt now says to always search and never ask the user to clarify. No live run has measured the change. Rejected: a code guard which forces a search, because the prompt is the cheaper first test.

### OTLP export is optional

One `--otlp` flag sends spans to any OTLP/HTTP backend through the standard `OTEL_EXPORTER_OTLP_*` variables. The exporter package sits in an `otlp` extra so the default install stays small. Rejected: a vendor-specific SDK.

### 20 synthetic cases to start, split 12 regression and 8 held-out

Ten topics with one correct and one incorrect answer each. Incorrect cases cover number, fake_source, uncited and wrong_meaning, at least two of each. Two live cases went into held-out later, then the six answers to the agent-eval questions.

### An adversarial agent writes the wrong-meaning cases

The agent kept every number and citation valid, so only the meaning is wrong. Limit: these cases match errors an agent finds easy to write, not the errors a live model makes.

### Blind second labeler

A separate agent labeled every case with no IDs, notes or verifier output. The agent agreed on all 28. Limit: the labeler and the author share a model family, so their errors possibly correlate.

### Human sign-off on every label

A test requires the sign-off. I kept one borderline case, `velo-ok` ("independent test" for a review site's "our test"), as correct. My first sign-off on the other cases was one pass over a summary table. An adversarial review called this thin. An agent then drafted per-case notes to record the check against each source. I checked and signed off the notes and corrected two (`arctic-bad`, `velo-ok`).

### Live case error types

The first label for `live-113e774f` was `number`, for a rounded figure. The blind review found attribution and scope errors. I changed the label to `wrong_meaning`, the main failure.

### Wilson intervals

Rejected: normal-approximation intervals, which go below zero and are too narrow at n = 2.

### Only the regression set gates

A test fails if a question appears in both sets. Limit: the first two live held-out cases came from runs which drove fixes, so the held-out set is not clean for live data.

### Scorer compares verdicts, not reasons

Known limit: two wrong-meaning cases count as caught, although the verifier flagged an unrelated problem. The README states this limit.

## Tracing

### OpenTelemetry with GenAI semantic convention names

Rejected: a vendor SDK such as LangSmith. OTel works with any backend.

### No content in spans

Prompts, answers and queries stay out, so you share traces safely. Cost: a trace shows a failed check but not the failing text. The CLI output shows the text.

### File exporter, no OTLP

The SDK's console exporter writes spans as JSON lines. Rejected for now: an OTLP exporter and collector config in the repo. To add one, change `tracing.export_to_file`.

## Repository

### `starter_agent.py` removed from the tree and ignored

The brief says not to include the file.
