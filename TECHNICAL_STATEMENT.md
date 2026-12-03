# Technical statement

## The problem

People act on a research agent's answers only when they trust those answers. The starter agent returned prose with "source URLs when available". The agent gave no signal of a good or bad answer. Nor did the people who built the agent have one. No measure moved when a prompt, model or check changed.

I picked one problem: add an evaluation loop which measures trust in cited answers, and measure every change against the loop.

## Approach

1. Make answers checkable. A registry gives every search result a short ID (`S1`, `S2`). The model ends each sentence with the IDs the sentence relies on. A deterministic verifier checks three things: every sentence has a citation, every cited ID was retrieved, and every number appears in a cited source. A failed answer gets one repair pass. If the answer still fails, the user sees each flagged sentence.

2. Verifier eval: does "Passed" mean anything? The eval replays 28 labeled answers through the verifier with no model calls. The report gives false accept and false reject rates with 95% Wilson intervals, by error type, set and origin. CI fails if either regression rate rises. Both rates must gate. A verifier which rejects everything has no false accepts, and an adversarial review showed the first gate passed such a verifier.

3. Agent eval: did a prompt or model change make the agent worse? The verifier eval replays saved answers and does not see such changes. The agent eval re-runs the live agent on 6 fixed questions. The eval records pass rates, repairs, empty answers, tokens and latency per prompt version and model, and compares the result to an earlier run.

4. Trace every run. OpenTelemetry spans follow the GenAI semantic conventions. Spans carry counts, IDs and verdicts, never content, so you share traces safely. `--otlp` sends them to Jaeger, Langfuse or Phoenix.

## What the loops found

- The verifier checks form, not meaning. The verifier caught the planted uncited, fake-source and changed-number errors. The verifier passed 7 of 10 wrong-meaning answers, 4 of them live. The zero false accepts for the other error types are close to circular, because those cases were written for those rules. An adversarial review found 7 more ways past the verifier. 3 are fixed. 4 are pinned as known-gap tests.
- The agent skipped search. On 2 of 6 live questions, the agent answered without a search and cited sources which did not exist. The verifier caught both. The agent eval exposed the pattern. The prompt now requires a search. No live run has measured the fix.
- Live runs found failures the offline tests missed:
  - an empty answer which passed with no claims to check
  - hidden reasoning which used 8,343 tokens and returned nothing
  - "this year" answered with 2024 data
  - `【S2】` citations, which the model kept after the repair prompt named the correct format

  Each fix is one commit with a test.
- The agent compare gate is noisy at n = 6. Two runs with the same prompt and model passed 1 of 6 and 5 of 6 on the first try. The gate needs more questions, or repeated runs per question, before the gate decides anything.

## Where AI and human judgement split

AI wrote most of the code and drafts. A separate agent wrote the adversarial cases, a blind agent labeled every case, and an adversarial agent reviewed the PR. An agent also drafted the per-case notes. I decided the scope and chose what to keep strict and what to relax. I settled every disputed label and every live label, checked each case note against its sources, and chose which review findings to act on. The decisions log records each choice and the option I rejected.

## Value

- For a user: every sentence maps to a numbered source, and the output marks an answer which fails the check.
- For a developer: CI gates every verifier change. The agent eval measures every prompt or model change. A trace shows the failed step and the cost.
- For a team which adopts Tavily: the pattern carries over to any retrieval agent. The pattern has five parts: registry IDs, deterministic checks, a measured verifier, a live agent eval and OTel traces.

## Limits

28 verifier cases (20 synthetic) and 6 agent questions make these numbers smoke checks, not proof of trust. The verifier does not check meaning. An entailment or LLM-judge step comes next, and the verifier eval will measure the new step. Left out on purpose: a UI, caching, extra integrations and multi-agent planning.
