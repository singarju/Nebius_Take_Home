# cited-agent: an evaluation loop for cited answers

The starter agent had no way to tell a good answer from a bad one. This project adds
two evaluation loops around a research agent that cites its sources:

| Loop | Command | What it measures | Runs |
|---|---|---|---|
| **Verifier eval** | `cited-agent eval` | Does the citation check agree with human labels? | Offline, free, deterministic, gates CI |
| **Agent eval** | `cited-agent agent-eval` | Does the live agent produce answers that pass the check, and at what cost, per prompt and model? | Live, needs keys, run by hand |

```
                 ┌──────────────── verifier eval (CI) ────────────────┐
ask --capture ─► label ─► replay through verifier ─► report ─► gate on FA + FR
      ▲          human +                              rates +
      │          blind agent                          95% CIs
      │
agent-eval ─► fixed questions ─► live agent ─► pass rates, repairs, tokens, latency
                                                  └─► --compare to an earlier run
```

What the agent does: every sentence must cite a source ID (`[S1]`) the agent actually
retrieved, and a deterministic verifier checks citations and numbers before the user
sees the answer.

What the loops found:

- On 28 labeled cases, the verifier caught every planted uncited sentence, invented
  source, and changed number, but passed **7 of 10** answers whose meaning was wrong,
  4 of them from live runs.
  An adversarial review then found more holes; three are fixed and four are pinned as
  known-gap tests.
- On 6 fixed live questions, the agent passed the check on 2 of 6 the first time it was
  run. It answered 2 questions **without searching** and cited sources that did not
  exist. The verifier caught both. Two later runs with one unchanged prompt scored 1/6
  and 5/6, so a single run of 6 questions cannot tell a better prompt from luck.

One of the live wrong-meaning answers it passed:

```
$ uv run cited-agent ask "What changed in the AI search market this year?"
─── Answer ───
The AI search market experienced explosive user adoption with platforms like
Perplexity AI growing 243% year-over-year in traffic [S1]. ...
The global market size was valued at $16.28–$17.3 billion in 2024, projected to
grow at 13.6-15.6% CAGR to reach $50.88–$108.88 billion by 2034 [S3]. ...
─── Sources ───
[S1] The Great Search Revolution – Traditional Search Vs AI Search – Jinal Desai
      https://jinaldesai.com?p=8579
...
─── Citation check ───
Passed: every sentence cites a retrieved source and its numbers match.
searches=1 repairs=1 tokens in/out=5187/644
```

Every number in it is in the cited source. The answer is still wrong. The source
says "by 2032–2034", not "by 2034", and the question asked about 2026.

## Quick start

Offline tests need no API keys:

```bash
git clone <this repo> && cd <repo>
uv sync
uv run pytest
```

To run the agent, copy `.env.example` to `.env` and add a
[Tavily](https://app.tavily.com) key and a [Nebius](https://tokenfactory.nebius.com) key. Then:

```bash
uv run cited-agent ask "What changed in the AI search market this year?"
uv run cited-agent ask "..." --trace traces/run.jsonl      # OpenTelemetry spans as JSON lines
uv run cited-agent ask "..." --capture evals/captured.jsonl # save the run as an unlabeled eval case
uv run cited-agent ask "..." --model openai:gpt-4o           # needs: uv add langchain-openai
uv run cited-agent eval                                      # verifier eval; exit 1 on regression
uv run cited-agent agent-eval --compare evals/agent_runs/<earlier run>.json
```

`ask` exits 0 when the citation check passes and 2 when it fails, so scripts can
tell unverified answers apart.

## How it works

```
question
   │
   ▼
agent (LangChain create_agent, max 4 searches, retries on tool errors)
   │  web_search ──► Tavily ──► SourceRegistry assigns S1, S2, ...
   ▼
answer with [S#] citations
   │
   ▼
verifier (deterministic, no model)
   │  every sentence cited?  every ID retrieved?  every number in a cited source?
   ├── pass ──► print answer, sources, "Passed"
   └── fail ──► one repair pass with the exact issues ──► verify again
                 └── still failing ──► print answer with each flagged sentence, exit 2
```

| Module | Job |
|---|---|
| `registry.py` | Gives each retrieved URL a short ID. The model cites IDs, so it cannot invent a plausible URL. |
| `verifier.py` | Splits the answer into sentences. Flags `empty`, `uncited`, `fake_source`, and `number` issues. |
| `tools.py` | Tavily as a LangChain tool: 20 s timeout, compact text output, optional `time_range`. |
| `agent.py` | The bounded loop: search, answer, verify, one repair. Model chosen by `provider:model`. |
| `prompts.py` | Every prompt, in one file, with a version hash. |
| `tracing.py` | OpenTelemetry spans per the GenAI semantic conventions. |
| `evals/cases.py`, `evals/report.py` | Verifier eval: case schema, scorer, Wilson intervals, report, gate. |
| `evals/agent_eval.py` | Agent eval: per-question records, summary, regression check. |
| `cli.py` | `ask`, `eval`, `agent-eval`. |

## Verifier eval

The question: when the verifier says "Passed", how often is the answer actually wrong?
And how often does it reject a good answer?

**Method.** Each case is one JSON line with a question, its sources, an answer, and a
human label. `cited-agent eval` replays every case through the verifier. No model is
called, so it is free and gives the same result every run. A false accept is an
incorrect answer the verifier passed. A false reject is a correct answer it failed.
Rates come with 95% Wilson intervals, which stay honest at small n.

**Data.** 28 cases in [`evals/cases.jsonl`](evals/cases.jsonl).

| | Regression | Held-out | Total |
|---|---|---|---|
| Synthetic | 12 | 8 | 20 |
| Live | 0 | 8 | 8 |
| Correct / incorrect | 6 / 6 | 4 / 12 | 10 / 18 |

- **Synthetic cases** use invented sources, marked `[synthetic]` with `example.com`
  URLs: ten topics, one correct and one incorrect answer each. Number, fake-source,
  and uncited errors were written by hand. Wrong-meaning errors were written by an
  adversarial agent told to keep every number and citation valid.
- **Live cases** are real runs captured with `--capture`. The first two came from runs
  that also drove fixes (the date and citation-format changes), so the held-out set is
  not clean for live data. The other six are the answers to the 6 agent-eval questions.
- **Labels.** A second agent labeled every case blind (no IDs, notes, or verifier
  output). It agreed on all 28. That is weak evidence: the errors were planted, and
  the labeler shares a model family with the author. The human decided the borderline
  `velo-ok` case and signed off the labels and error types of all eight live cases. The first sign-off
  on the other cases was one pass over a summary table; after an adversarial review
  flagged that, each case's notes were rewritten to record what was checked against
  which source.
- **Sets.** Only the regression set gates. A test fails if a question appears in both sets.

**Results** (full output in [`docs/sample_report.txt`](docs/sample_report.txt)):

| Error type | False accepts | 95% CI |
|---|---|---|
| number | 0 / 2 | 0–66% |
| fake_source | 0 / 4 | 0–49% |
| uncited | 0 / 2 | 0–66% |
| **wrong_meaning** | **7 / 10** | **40–89%** |
| False rejects (correct answers) | 1 / 10 | 2–40% |

What this says, and does not say:

- The zero results for number, fake_source, and uncited are close to circular: those
  cases were written to exercise exactly those rules. They show the rules run, not
  that they are complete. The verifier still accepts a changed unit ("$38 million" for
  38%), swapped figures, numbers in words, and a number that matches by coincidence.
  Each is a test named `test_known_gap_*` in `tests/test_verifier.py`.
- It does not check meaning. Swapped entities, reversed claims, and narrowed scope pass.
  On live answers this is the main failure: it passed 4 of the 6 live wrong-meaning
  answers. Both live fake-source answers (no search, then an invented `[S1]`) were caught.
- Of the 3 wrong-meaning cases it rejected, 2 were rejected for unrelated reasons (an
  uncited filler sentence, and numbers rounded in a live answer). The third,
  `live-fd25da55`, cites S4 for a figure only S3 holds, which the number check catches.
  The scorer compares verdicts, not reasons, so the real miss rate is likely higher
  than 7 of 10.
- The one false reject opened with "Here is what the study found." Strict
  per-sentence citation punishes filler.
- With n = 2 to 10 per error type, this is a smoke check, not a claim of trust.

**Gate.** `evals/baseline.json` stores the regression false accept and false reject
rates (17% each). `cited-agent eval` exits 1 if either rises. Gating on false accepts
alone would pass a verifier that rejects everything; a test checks that it fails.
`--write-baseline` refuses to raise a rate unless `--force` is given. CI runs the gate
on every push.

**Adding live cases.** Run `ask --capture`. The case is saved with `label: null`, which
the loader rejects. Set `label` and `error_type`, get a blind second label into
`agent_label`, write what was checked in `notes` with a `human:` sign-off, and append
it to `evals/cases.jsonl`. A test fails if any case lacks either.

## Agent eval

The verifier eval cannot notice a prompt or model change that makes the agent worse,
because it replays saved answers. The agent eval re-runs the live agent on
[`evals/questions.txt`](evals/questions.txt) (6 fixed questions) and saves a run file
per prompt version and model in [`evals/agent_runs/`](evals/agent_runs/): pass rate on
the first answer and after repair, empty answers, searches, tokens, and seconds.
`--compare` exits 1 if a pass rate falls or empty answers rise. `--capture` saves the
answers for labeling, which is how agent answers reach the verifier eval.

It measures citation discipline, not truth: the verifier passes most wrong-meaning
answers, so a passing answer can still be wrong.

| Run | Prompt | Passed first try | Passed after repair | Mean searches | Mean tokens in/out |
|---|---|---|---|---|---|
| 1 | `3df3b9e0` | 2 / 6 | 2 / 6 | 0.67 | 3,452 / 282 |
| 2 (`【S#】` accepted) | `1fa1f4ee` | 1 / 6 | 3 / 6 | 1.5 | 8,568 / 344 |
| 3 (same as run 2) | `1fa1f4ee` | 5 / 6 | 5 / 6 | 1.17 | 3,818 / 224 |

What the runs showed:

- **The agent skipped search.** In run 1 it answered 2 of 6 questions with no search
  and cited `[S1]`, `[S2]` anyway; one answer asked the user to pick a time range
  instead of searching. The verifier rejected both as `fake_source`. Not fixed yet;
  it is the next agent change to measure with `--compare`.
- **The model drifted to `【S2】` citations** in 3 of 3 affected live runs, even after
  the repair prompt named the `[S1]` format. The verifier now reads `【S2】` and
  `【S2†L3】` as `[S2]`. The runs cannot show whether that helped (next point).
- **Run-to-run variation swamps the signal at n = 6.** Runs 2 and 3 used the same
  prompt and model, and the first-try pass rate went from 1/6 to 5/6. Run 2 also
  failed `--compare` against run 1 on a change that could only make the verifier more
  lenient. So `--compare` on one run of 6 questions is a prompt to look, not a
  verdict. It needs several runs per question, or many more questions, before it can
  gate anything.

The agent eval is not in CI: it needs keys and is not deterministic.

## Tracing

Each run emits OpenTelemetry spans named and attributed per the
[GenAI semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/),
including `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`,
and `gen_ai.usage.*`:

```
invoke_agent cited_agent      4.25s  search_count=1 repair_passes=1 accepted=true tokens=5187/644
├─ chat nvidia/Nemotron...    0.94s  tokens 414/85
├─ execute_tool web_search    0.38s
├─ chat nvidia/Nemotron...    1.29s  tokens 2237/231
├─ verify_citations           0.00s  accepted=false issue_kinds=[uncited]
├─ chat nvidia/Nemotron...    1.61s  tokens 2536/328
└─ verify_citations           0.00s  accepted=true
```

That is [`docs/sample_trace.jsonl`](docs/sample_trace.jsonl), a real run recorded
before `gen_ai.provider.name` was added. A developer can see the first answer failed
the citation check, why, and what the repair cost.

Spans carry counts, IDs, and verdicts. They never carry prompts, answers, queries, or
keys, so a trace can be shared without leaking content. Spans are written as JSON lines
with the SDK's `ConsoleSpanExporter`. There is no OTLP exporter configured; sending to
Jaeger, Langfuse, or Phoenix means adding one in `tracing.export_to_file`.

## How I used AI

- **What AI drafted:** the code and tests, the synthetic cases (one agent wrote the
  wrong-meaning attacks, another labeled every case blind), the case notes, and first
  drafts of these docs.
- **What I decided:** the plan and scope, before any code. Every label in dispute, and
  both live labels. When to keep the verifier strict and when to relax it. Which review
  findings to act on.
- **What I checked:** I ran the agent live with real keys and read the answers against
  their sources. An agent drafted each case note from the case's sources ([39b467f]).
  Two notes needed a correction:
  - `arctic-bad`: my example said S1 records Denmark's deferral. It is in S2, and the
    note now says S2.
  - `velo-ok`: the answer calls S2's test "independent", but S2 says only "our test".
    The label stays correct and the note flags the wording.

  I checked each note against its sources and signed them off ([c8b468c]). A separate
  agent reviewed the PR adversarially.
- **What live runs caught**, each fixed in its own commit:
  - An empty answer passed the verifier, because no sentences meant no failures ([cb44e02]).
  - Nemotron's hidden reasoning used 8,343 output tokens and returned nothing ([4ae9458]).
  - "This year" was answered with 2024 data, because the model didn't know the date ([4ae9458]).
  - `【S1†L2】` citations. First I named the format in the repair prompt ([41c702c]).
    When the agent eval showed that didn't work, I reversed the decision and the
    verifier now reads them ([4ee1357]).
- **What the adversarial review caught:** a gate that a reject-everything verifier
  passed ([1b461eb]), and uncited text slipping through sentence splitting ([d9461c2]).

[39b467f]: https://github.com/singarju/Nebius_Take_Home/commit/39b467f
[c8b468c]: https://github.com/singarju/Nebius_Take_Home/commit/c8b468c
[cb44e02]: https://github.com/singarju/Nebius_Take_Home/commit/cb44e02
[4ae9458]: https://github.com/singarju/Nebius_Take_Home/commit/4ae9458
[41c702c]: https://github.com/singarju/Nebius_Take_Home/commit/41c702c
[4ee1357]: https://github.com/singarju/Nebius_Take_Home/commit/4ee1357
[1b461eb]: https://github.com/singarju/Nebius_Take_Home/commit/1b461eb
[d9461c2]: https://github.com/singarju/Nebius_Take_Home/commit/d9461c2

## Decisions and trade-offs

Full log in [`docs/DECISIONS.md`](docs/DECISIONS.md). The main ones:

- **Deterministic checks before any model judge.** They are free and reproducible. An
  entailment or LLM-judge check for meaning is the next step, and the verifier eval is
  the harness to measure it with.
- **Cite IDs, not URLs.** A fake ID is detectable. A fake but plausible URL is not
  without fetching it.
- **One repair pass, not a loop.** A loop costs tokens on a model that ignored a precise
  correction once.
- **Nemotron's hidden reasoning is off.** Live, it used 8,343 output tokens and
  returned an empty answer. With it off, the same question took 644.
- **Two evals, not one.** The verifier eval is cheap enough to gate every push. The
  agent eval is the only one that sees prompt and model changes, but it is live and
  noisy, so it informs rather than gates.

## Known gaps

- **Meaning is not checked.** Measured above.
- **The number check is shallow.** It asks only whether each number appears in a cited
  source. Pinned by `test_known_gap_*` tests. It is also strict the other way:
  "$16 billion" for "$16.28 billion" is flagged.
- **Sentence splitting is heuristic.** It handles common abbreviations and treats more
  than three words after a sentence's last citation as uncited, unless the citation
  sits in a leading attribution ("According to its report [S1], ..."). When it can't
  tell whether "U.S." ends a sentence, it splits, so it can reject a correct
  "U.S. Treasury" sentence. It is not a parser.
- **The agent skips search on some questions.** Found by the agent eval, not yet fixed.
- **Small, mostly synthetic data.** 28 verifier cases (20 synthetic) and 6 agent
  questions. Agent-written attacks match errors an agent finds easy to write. The
  first two live held-out cases came from runs that drove fixes.
- **The agent compare gate is noisy at n = 6:** one unchanged prompt scored 1/6 and
  5/6 on first try. The agent eval is not in CI.
- **Search results are Tavily snippets.** A claim can be true on the page but absent
  from the snippet, which the verifier treats as unsupported.
- **Not tested offline:** `init_chat_model` providers other than Nebius, and the
  `ask` path when a run raises. Line coverage is 99%.

## Repository

```
src/cited_agent/          agent, verifier, registry, tools, tracing, prompts, CLI
src/cited_agent/evals/    verifier eval (cases, report, gate) and agent eval
evals/                    cases.jsonl (28 labeled), baseline.json, questions.txt, agent_runs/
tests/                    89 offline tests, fake model and fake Tavily
docs/                     DECISIONS.md, sample_trace.jsonl, sample_report.txt
TECHNICAL_STATEMENT.md
```

The build record, the full coding-agent session, is shared separately.
