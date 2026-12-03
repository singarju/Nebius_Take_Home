# Decisions log

Each entry: what was decided, what was rejected, and why.

## Scope

**One problem: trust in cited answers.** Rejected: adding integrations, a UI,
or a customer-specific workflow. The brief asks for a small thing done well.
Citation trust is the problem a search company's customers hit first.

## Agent

**Cite registry IDs, not URLs.** Rejected: asking the model for URLs and
checking them against results. Models write plausible URLs that differ by a
path segment; an unknown ID is an exact-match check.

**LangChain `create_agent` with middleware.** Search limits
(`ToolCallLimitMiddleware`), retries (`ToolRetryMiddleware`), and tracing are
middleware instead of custom loop code. Rejected: a hand-written loop. It would
be more code to test and read.

**Tavily client called directly, not `langchain-tavily`.** It gives direct
control of timeout, result count, and output format, and the tool returns
compact text instead of raw JSON to save tokens.

**One repair pass.** Rejected: repairing until the check passes. Cost grows per
pass, and a model that ignored a precise correction rarely fixes it on the
third try. Live, across three `ask` runs and two agent-eval runs, the pass fixed
4 of 12 failed checks. That is low, and it is the agent eval's job to show
whether a better repair prompt raises it.

**Hidden reasoning off for Nemotron 3 Nano.** Found live: reasoning used the
whole output budget (8,343 tokens) and returned an empty answer. Rejected:
raising `max_tokens`. That keeps the cost and latency. The verifier and repair
pass are the error check instead. Trade-off: answers may be less thorough on
hard questions.

**Today's date in the system prompt, plus an optional `time_range` on search.**
Found live: "this year" was answered with 2024 data.

**Model chosen by one `provider:model` option.** Nebius needs its own class
because `init_chat_model` does not support it. Every other provider goes
through `init_chat_model`.

## Verifier

**Deterministic only.** Rejected for now: an LLM judge or entailment model.
They cost money and time per answer and need their own eval. The README names
this as the next step, and the eval exists to measure it.

**Numbers must appear verbatim (after removing commas).** Rejected: fuzzy or
unit-aware matching. It would accept "$16 billion" for "$16.28 billion", which
a reader cannot find in the source. Cost: some false rejects.

**Every sentence must cite.** Rejected: exempting short or filler sentences.
It is simpler to explain and measure. Cost: one measured false reject from
"Here is what the study found."

**Empty answers fail.** Found live: an empty answer has zero claims, so "every
claim is cited" was vacuously true.

**Full-width citations are read as IDs (reversed).** First decision: keep
`【S1†L2】` as uncited and name the `[S1]` format in the repair prompt. The agent
eval then showed the model drifting to `【S2】` in 3 of 3 affected runs despite
that prompt, so the human reversed it: `【S2】` and `【S2†L3】` now read as `[S2]`,
and IDs and numbers are still checked.

**Sentence splitting closes the gaps a review found.** Uncited text hid after a
lowercase start, an opening parenthesis, or a sentence's last citation. Now any
sentence break counts, common abbreviations re-join, and more than three words
after the last citation are uncited. Rejected: a full sentence parser, too much
code for the gain.

**When unsure, split.** A second review found two more holes. Re-joining after any
initialism let "... in the U.S. Lumora is the leader [S1]." hide an uncited
sentence, and the tail rule rejected "According to its report [S1], revenue rose
38%." Now "U.S.", "etc." and "Inc." re-join only before a lowercase word or a number,
and a citation in a leading attribution covers its sentence. The cost is a false
reject on "the U.S. Treasury ...". A false reject is visible and a false accept is
not, so we chose the false reject.

**Number-check gaps are pinned, not fixed.** A changed unit, swapped figures,
numbers in words, and coincidental matches pass. Fixing them needs matching a
number to what it measures, which is the meaning check. Each is a
`test_known_gap_*` test, so a fix shows up as a test change.

## Eval

**Two evals.** The verifier eval replays saved answers with no model calls, so
it is free, deterministic, and gates CI, but it cannot see a prompt or model
change. The agent eval re-runs the live agent on fixed questions to cover that.
Rejected: one eval that does both, which would put a noisy, paid, key-dependent
run in CI.

**Gate on false rejects too.** An adversarial review showed a verifier that
rejects everything had 0% false accepts and passed the first gate.
`--write-baseline` also refuses to raise a rate without `--force`, so the bar
cannot drift up by accident.

**Agent eval measures citation discipline, not truth.** Truth needs labels; the
agent eval's `--capture` feeds answers into the labeled set. Its compare step
proved noisy at 6 questions: two runs of one unchanged prompt passed 1/6 and 5/6
on the first try. So it informs rather than gates. Run files are named by start
time, because repeat runs are needed and a date-only name let one overwrite another.

**Agent skipping search: reported, not fixed.** The agent eval found 2 of 6
answers with no search and invented citations. The human chose to report it and
make it the next change measured with `--compare`, rather than widen this PR.

**20 synthetic cases to start, split 12 regression / 8 held-out.** Ten topics
with one correct and one incorrect answer each. Incorrect cases cover number,
fake_source, uncited, and wrong_meaning, at least two each. Two live cases were
added to held-out later, then the six answers to the agent-eval questions.

**Adversarial agent writes the wrong-meaning cases.** It was told to keep
every number and citation valid, so only meaning is wrong. Limit: these match
errors an agent finds easy to write, not the errors a live model makes.

**Blind second labeler.** A separate agent labeled every case without IDs,
notes, or verifier output. It agreed on all 28. Limit: it is the same model
family as the author, so errors may correlate.

**Human sign-off on every label.** Required by a test. One borderline case,
`velo-ok` ("independent test" for a review site's "our test"), was kept as
correct by the human. The first sign-off on the remaining cases was one pass
over a summary table. An adversarial review called that thin. An agent then drafted per-case notes
recording what was checked against which source, and the human checked and
signed them off; two notes were corrected (`arctic-bad`, `velo-ok`).

**Live case error types.** `live-113e774f` was first proposed as `number` (a
rounded figure). After the blind review found attribution and scope errors, the
human changed it to `wrong_meaning`, its main failure.

**Wilson intervals.** Rejected: normal-approximation intervals, which go below
zero and are too narrow at n = 2.

**Only the regression set gates.** A test fails if a question appears in both
sets. Limit: the first two live held-out cases came from runs that drove fixes, so the
held-out set is not clean for live data.

**Scorer compares verdicts, not reasons.** Known limit: two wrong-meaning cases
count as caught though the verifier flagged something unrelated. The README
states this.

## Tracing

**OpenTelemetry with GenAI semantic convention names.** Rejected: a vendor SDK
such as LangSmith. OTel works with any backend.

**No content in spans.** Prompts, answers, and queries stay out, so traces are
safe to share. Cost: a trace shows that a check failed, not the failing text.
The CLI output shows that.

**File exporter, no OTLP.** Spans go to JSON lines through the SDK's console
exporter. Rejected for now: bundling an OTLP exporter and collector config.
Adding one is a change to `tracing.export_to_file`.

## Repository

**`starter_agent.py` removed from the tree and ignored.** The brief says not to
include it.
