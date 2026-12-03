# Technical statement

## The problem

A research agent is only useful if people can act on its answers. The starter
agent returned prose with "source URLs when available", and had no way to tell a
good answer from a bad one. Neither could the people building it: there was no
measure that would move when a prompt, model, or check changed.

I picked one problem and stayed on it: **add an evaluation loop that measures
whether cited answers can be trusted, and that changes are measured against.**

## Approach

**1. Make answers checkable.** Every search result gets a short ID (`S1`, `S2`)
from a registry, and the model must end each sentence with the IDs it relied on.
A deterministic verifier checks that every sentence is cited, every cited ID was
retrieved, and every number appears in a cited source. A failed answer gets one
repair pass; if it still fails, the user sees each flagged sentence.

**2. Verifier eval: does "Passed" mean anything?** 22 labeled answers are replayed
through the verifier with no model calls. The report gives false accept and false
reject rates with 95% Wilson intervals, by error type, set, and origin. CI fails if
either regression rate rises. Gating both matters: a verifier that rejects
everything has no false accepts, and an adversarial review showed the first
version of the gate would have passed it.

**3. Agent eval: did a prompt or model change make the agent worse?** The
verifier eval replays saved answers, so it cannot see that. The agent eval
re-runs the live agent on 6 fixed questions and records pass rates, repairs,
empty answers, tokens, and latency per prompt version and model, with a compare
step against an earlier run.

**4. Trace every run.** OpenTelemetry spans follow the GenAI semantic conventions
and carry counts, IDs, and verdicts, never content, so traces can be shared.

## What the loops found

- **The verifier checks form, not meaning.** It caught the planted uncited,
  fake-source, and changed-number errors, but passed 4 of 6 wrong-meaning answers,
  one of them live. Those 0/2 results are close to circular, since the cases were
  written for those rules. An adversarial review found seven more ways past it:
  three are fixed, four are pinned as known-gap tests.
- **The agent skipped search.** On 2 of 6 live questions it answered without
  searching and cited sources that did not exist. The verifier caught both; the
  agent eval is what surfaced the pattern.
- **Live failures the offline tests missed:** an empty answer that passed
  vacuously, hidden reasoning that used 8,343 tokens and returned nothing, "this
  year" answered with 2024 data, and `【S2】` citations the model kept using after
  being told the format. Each fix is a commit with a test.
- **The agent compare gate is noisy at n = 6.** A change that could only make the
  verifier more lenient still lowered the first-try pass rate, so the drop was
  run-to-run variation. More questions, or repeated runs, come before trusting it.

## Where AI and human judgement split

AI wrote most of the code and drafts, a separate agent wrote adversarial cases, a
blind agent labeled them, and an adversarial agent reviewed the PR. The human
decided scope, chose what to keep strict and what to relax, settled every
disputed and live label, rewrote each case's notes to record what was checked,
and chose which review findings to act on. The decisions log records each choice
and the option rejected.

## Value

- **For a user:** every sentence maps to a numbered source, and an answer that
  fails the check is visibly marked.
- **For a developer:** a change to the verifier is gated in CI; a change to the
  prompt or model is measured by the agent eval; a trace shows which step failed
  and what it cost.
- **For a team adopting Tavily:** the pattern of registry IDs, deterministic checks,
  a measured verifier, a live agent eval, and OTel traces carries over to any
  retrieval agent.

## Limits

22 verifier cases (20 synthetic) and 6 agent questions make these smoke checks,
not proof of trust. Meaning is not checked; an entailment or LLM-judge step is
next, and the verifier eval is the harness to measure it. Deliberately left out:
a UI, caching, extra integrations, and multi-agent planning.
