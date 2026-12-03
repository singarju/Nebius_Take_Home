# Technical statement

## The problem

A research agent is only useful if people can act on its answers. The starter
agent returned prose with "source URLs when available". To trust a sentence, a
reader had to guess which link backed it, open the page, and search for the
claim. Most readers will not do that, so they either trust the answer blindly or
not at all. Both are bad for a product built on search.

I picked one problem and stayed on it: **make cited answers checkable, and
measure how far the check can be trusted.**

## Approach

**1. Make citations checkable by construction.** Every search result goes into
a registry that assigns it a short ID (`S1`, `S2`). The model must end every
sentence with the IDs it relied on. Because it cites IDs instead of URLs, an
invented source is an unknown ID, which is trivial to detect.

**2. Verify before the user sees the answer.** A deterministic verifier, with no
model involved, checks three things per sentence: it has a citation, every cited ID
was retrieved, and every number in it appears in a cited source. If the check
fails, the agent gets one repair pass with the exact issues. If it still fails,
the user sees the answer with each failing sentence flagged, and the CLI exits 2.
Deterministic checks go first because they are free, reproducible, and never
accept the errors they target.

**3. Measure the verifier, not just the agent.** A verifier that says "Passed"
is only useful if "Passed" means something. The eval replays 22 labeled answers
through it and reports false accept and false reject rates, with 95% intervals,
by error type, set, and origin. It calls no model, so it runs in CI in under a
second. A gate fails the build if the regression set's false accept rate rises.

**4. Make every run debuggable.** OpenTelemetry spans follow the GenAI semantic
conventions: one per model call, tool call, and verification, carrying token
counts, search count, repair passes, and verdicts. Spans never carry content,
so traces can be shared. Any OTel backend can read them.

## What the numbers say

The verifier caught every uncited sentence, invented source, and changed number
in the set. It passed 4 of 6 answers that were wrong in meaning but had valid
numbers and citations. One of those was a live answer that tied two unrelated
facts together and answered a 2026 question with 2024 data. The two
wrong-meaning answers it rejected were rejected for unrelated reasons, so the
real miss rate is likely worse.

That is the point of the eval. It turns "the verifier misses paraphrases" from a
hunch into a number with an interval, and it is the harness for testing the next
step: an entailment or LLM-judge check for meaning, which should cut wrong-meaning
false accepts without raising false rejects. Twenty-two cases make this a smoke
check, not proof of trust, and the README says so.

## What live runs found

Running the agent with real keys found four defects the offline tests could not:

- An empty answer passed the check, because no sentences meant no failures.
- Nemotron's hidden reasoning used 8,343 output tokens and returned nothing.
  Turning it off cut the same run to 644 output tokens.
- Without today's date the model answered "this year" from its training data.
- The model cited as `【S1†L2】` and kept that format through a repair pass.

Each fix is its own commit, and all but the reasoning setting have an offline
test. They are a good argument for keeping the
`--capture` path: live failures are the ones worth adding to the eval.

## Value

- **For a user:** every sentence maps to a numbered source, and an answer that
  fails the check is visibly marked, not silently trusted.
- **For a developer:** a trace shows which step failed and what it cost, and
  the eval shows whether a change to the verifier or prompt made trust better or
  worse before it ships.
- **For a team adopting Tavily:** the pattern of registry IDs, deterministic
  checks, a measured verifier, and an OTel trace carries over to any retrieval
  agent, whatever the model.

## Deliberately left out

An LLM judge, a UI, caching, extra integrations, and multi-agent planning. Each
would add surface without answering the one question this project asks: can a
user trust a cited answer, and how do we know?
