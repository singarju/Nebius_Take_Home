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
third try. Live: the pass fixed 2 of 3 failed checks.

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

**Citation format is not normalized.** `【S1†L2】` counts as uncited. Rejected:
parsing other citation styles in the verifier. The human chose to name the
format in the repair prompt instead, and keep the verifier strict.

## Eval

**Measure verifier agreement with human labels, not agent quality.** The eval
replays saved answers with no model calls, so it is free and deterministic.
Agent quality needs live runs, which feed in through `--capture`.

**20 synthetic cases to start, split 12 regression / 8 held-out.** Ten topics
with one correct and one incorrect answer each. Incorrect cases cover number,
fake_source, uncited, and wrong_meaning, at least two each. Two live cases were
added to held-out later.

**Adversarial agent writes the wrong-meaning cases.** It was told to keep
every number and citation valid, so only meaning is wrong. Limit: these match
errors an agent finds easy to write, not the errors a live model makes.

**Blind second labeler.** A separate agent labeled every case without IDs,
notes, or verifier output. It agreed on all 22. Limit: it is the same model
family as the author, so errors may correlate.

**Human sign-off on every label.** Required by a test. One borderline case,
`velo-ok` ("independent test" for a review site's "our test"), was kept as
correct by the human.

**Live case error types.** `live-113e774f` was first proposed as `number` (a
rounded figure). After the blind review found attribution and scope errors, the
human changed it to `wrong_meaning`, its main failure.

**Wilson intervals.** Rejected: normal-approximation intervals, which go below
zero and are too narrow at n = 2.

**Only the regression set gates.** The held-out set is reported, never tuned
against. A test fails if a question appears in both sets.

**Scorer compares verdicts, not reasons.** Known limit: two wrong-meaning cases
count as caught though the verifier flagged something unrelated. The README
states this.

## Tracing

**OpenTelemetry with GenAI semantic convention names.** Rejected: a vendor SDK
such as LangSmith. OTel works with any backend.

**No content in spans.** Prompts, answers, and queries stay out, so traces are
safe to share. Cost: a trace shows that a check failed, not the failing text.
The CLI output shows that.

## Repository

**`starter_agent.py` removed from the tree and ignored.** The brief says not to
include it.
