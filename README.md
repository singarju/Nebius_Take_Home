# cited-agent: an evaluation loop for cited answers

## Deliverables

| Deliverable | Where |
|---|---|
| Code | This repository: the agent and both eval loops in [`src/cited_agent/`](src/cited_agent/), 93 offline tests in [`tests/`](tests/), CI in [`.github/workflows/ci.yml`](.github/workflows/ci.yml). Starter agent not included. |
| Technical statement | [`TECHNICAL_STATEMENT.md`](TECHNICAL_STATEMENT.md): the problem, approach, findings and limits on one page. |
| Build record | [`BUILD_RECORD.md`](BUILD_RECORD.md): how the two Claude Code sessions built this, where the human overrode the AI, and what live runs and reviews caught. The full session log is available on request. |
| Change history | [PR #1](https://github.com/singarju/Nebius_Take_Home/pull/1) adds the evaluation loop, with adversarial and Greptile review threads. [PR #2](https://github.com/singarju/Nebius_Take_Home/pull/2) cleans up the code and docs. |
| Decisions | [`docs/DECISIONS.md`](docs/DECISIONS.md): each choice, the option rejected, and choices reversed after new evidence. |

Try it without API keys: `uv sync && uv run pytest && uv run cited-agent eval`.

The starter agent gave no signal of answer quality. This project wraps a research agent in two evaluation loops:

| Loop | Command | Measures | Runs |
|---|---|---|---|
| Verifier eval | `cited-agent eval` | Agreement between the citation check and human labels | Offline, free, deterministic, gates CI |
| Agent eval | `cited-agent agent-eval` | Pass rate and cost of live answers, per prompt and model | Live, needs keys, run by hand |

```
                 ┌──────────────── verifier eval (CI) ────────────────┐
ask --capture ─► label ─► replay through verifier ─► report ─► gate on FA + FR
      ▲          human +                              rates +
      │          blind agent                          95% CIs
      │
agent-eval ─► fixed questions ─► live agent ─► pass rates, repairs, tokens, latency
                                                  └─► --compare to an earlier run
```

The agent cites a source ID (`[S1]`) in every sentence. Each ID points to a search result the agent retrieved. A deterministic verifier checks citations and numbers before you see the answer.

Results:

- 28 labeled cases. The verifier caught every planted uncited sentence, fake source and changed number. The verifier passed 7 of 10 answers with a wrong meaning. 4 of those 7 came from live runs. An adversarial review found 7 more holes. I fixed 3 and pinned 4 as known-gap tests.
- 6 fixed live questions. In the first run, 2 of 6 answers passed on the first try. The agent answered 2 questions without a search and cited sources the agent never retrieved. The verifier caught both. Two later runs with the same prompt scored 1/6 and 5/6. One run of 6 questions does not separate a better prompt from luck.

A live wrong-meaning answer the verifier passed:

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

Each number in the answer appears in the cited source. The answer is still wrong. The source says "by 2032–2034", not "by 2034". The question asked about 2026.

## Quick start

The offline tests need no API keys:

```bash
git clone <this repo> && cd <repo>
uv sync
uv run pytest
```

To run the agent, copy `.env.example` to `.env`. Add a [Tavily](https://app.tavily.com) key and a [Nebius](https://tokenfactory.nebius.com) key. Then:

```bash
uv run cited-agent ask "What changed in the AI search market this year?"
uv run cited-agent ask "..." --trace traces/run.jsonl      # OpenTelemetry spans as JSON lines
uv run cited-agent ask "..." --capture evals/captured.jsonl # save the run as an unlabeled eval case
uv run cited-agent ask "..." --model openai:gpt-4o           # needs: uv add langchain-openai
uv run cited-agent eval                                      # verifier eval; exit 1 on regression
uv run cited-agent agent-eval --compare evals/agent_runs/<earlier run>.json
```

`ask` exits 0 when the citation check passes and 2 when the check fails. Scripts use the exit code to find unverified answers.

## How the agent works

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
| `registry.py` | Gives each retrieved URL a short ID. The model cites IDs and has no way to invent a plausible URL. |
| `verifier.py` | Splits the answer into sentences. Flags `empty`, `uncited`, `fake_source` and `number` issues. |
| `tools.py` | Tavily as a LangChain tool. 20 s timeout, compact text output, optional `time_range`. |
| `agent.py` | The bounded loop: search, answer, verify, one repair. You pick the model with `provider:model`. |
| `prompts.py` | All prompts in one file, with a version hash. |
| `tracing.py` | OpenTelemetry spans per the GenAI semantic conventions. |
| `evals/cases.py`, `evals/report.py` | Verifier eval: case schema, scorer, Wilson intervals, report, gate. |
| `evals/agent_eval.py` | Agent eval: per-question records, summary, regression check. |
| `cli.py` | `ask`, `eval`, `agent-eval`. |

## Verifier eval

Two questions. When the verifier says "Passed", how often is the answer wrong? How often does the verifier reject a good answer?

Method. Each case is one JSON line: a question, its sources, an answer and a human label. `cited-agent eval` replays every case through the verifier. No model call happens, so the run is free and gives the same result each time. A false accept is an incorrect answer the verifier passed. A false reject is a correct answer the verifier failed. Each rate has a 95% Wilson interval, which stays accurate at small n.

Data. 28 cases in [`evals/cases.jsonl`](evals/cases.jsonl).

| | Regression | Held-out | Total |
|---|---|---|---|
| Synthetic | 12 | 8 | 20 |
| Live | 0 | 8 | 8 |
| Correct / incorrect | 6 / 6 | 4 / 12 | 10 / 18 |

- Synthetic cases use invented sources, marked `[synthetic]`, with `example.com` URLs. Ten topics, one correct and one incorrect answer each. The number, fake-source and uncited errors were written by hand. An adversarial agent wrote the wrong-meaning errors, under orders to keep every number and citation valid.
- Live cases are real runs saved with `--capture`. The first two came from runs which also drove fixes (the date and citation-format changes). For live data, the held-out set is not clean. The other six are the answers to the 6 agent-eval questions.
- Labels. A second agent labeled every case blind, with no IDs, notes or verifier output. The agent agreed on all 28. This is weak evidence. The errors were planted, and the labeler shares a model family with the author. I decided the borderline `velo-ok` case and signed off the labels and error types of all 8 live cases. My first sign-off on the other cases was one pass over a summary table. After an adversarial review flagged this, an agent rewrote each case's notes to record the check against each source.
- Sets. Only the regression set gates. A test fails if a question appears in both sets.

Results (full output in [`docs/sample_report.txt`](docs/sample_report.txt)):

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

The verifier eval replays saved answers. A prompt or model change which makes the agent worse stays invisible to the verifier eval. The agent eval re-runs the live agent on the 6 fixed questions in [`evals/questions.txt`](evals/questions.txt). Each run writes one file per prompt version and model to [`evals/agent_runs/`](evals/agent_runs/). The file records the pass rate on the first answer and after repair, empty answers, searches, tokens and seconds. `--compare` exits 1 if a pass rate falls or empty answers rise. `--capture` saves the answers for labeling. This path moves agent answers into the verifier eval.

The agent eval measures citation discipline, not truth. The verifier passes most wrong-meaning answers, so a pass is no proof of a correct answer.

| Run | Prompt | Passed first try | Passed after repair | Mean searches | Mean tokens in/out |
|---|---|---|---|---|---|
| 1 | `3df3b9e0` | 2 / 6 | 2 / 6 | 0.67 | 3,452 / 282 |
| 2 (`【S#】` accepted) | `1fa1f4ee` | 1 / 6 | 3 / 6 | 1.5 | 8,568 / 344 |
| 3 (same as run 2) | `1fa1f4ee` | 5 / 6 | 5 / 6 | 1.17 | 3,818 / 224 |

What the runs show:

- The agent skipped search. In run 1, the agent answered 2 of 6 questions with no search and cited `[S1]` and `[S2]`. One answer asked the user to pick a time range instead of a search. The verifier rejected both as `fake_source`. Not fixed yet. This fix is the next agent change to measure with `--compare`.
- The model drifted to `【S2】` citations in 3 of 3 affected live runs. The repair prompt named the `[S1]` format, and the drift continued. The verifier now reads `【S2】` and `【S2†L3】` as `[S2]`. The runs do not show whether this change helped (see the next point).
- Run-to-run variation hides the signal at n = 6. Runs 2 and 3 used the same prompt and model. The first-try pass rate went from 1/6 to 5/6. Run 2 also failed `--compare` against run 1, after a change which only made the verifier more lenient. A `--compare` failure on one run of 6 questions tells you to look. The failure is not a verdict. The check needs several runs per question, or many more questions, before the check gates anything.

The agent eval is not in CI. The agent eval needs keys and is not deterministic.

## Tracing

Each run emits OpenTelemetry spans. Span names and attributes follow the [GenAI semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/), including `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model` and `gen_ai.usage.*`:

```
invoke_agent cited_agent      4.25s  search_count=1 repair_passes=1 accepted=true tokens=5187/644
├─ chat nvidia/Nemotron...    0.94s  tokens 414/85
├─ execute_tool web_search    0.38s
├─ chat nvidia/Nemotron...    1.29s  tokens 2237/231
├─ verify_citations           0.00s  accepted=false issue_kinds=[uncited]
├─ chat nvidia/Nemotron...    1.61s  tokens 2536/328
└─ verify_citations           0.00s  accepted=true
```

This trace is [`docs/sample_trace.jsonl`](docs/sample_trace.jsonl), a real run recorded before the `gen_ai.provider.name` attribute existed. The trace shows the first answer failed the citation check, the reason, and the cost of the repair.

Spans carry counts, IDs and verdicts. Spans never carry prompts, answers, queries or keys. You share a trace without leaking content. The SDK's `ConsoleSpanExporter` writes spans as JSON lines. No OTLP exporter is configured. To send spans to Jaeger, Langfuse or Phoenix, add an exporter in `tracing.export_to_file`.

## How I used AI

- What AI drafted: the code and tests, the synthetic cases, the case notes, and first drafts of these docs. One agent wrote the wrong-meaning attacks. Another agent labeled every case blind.
- What I decided: the plan and scope, before any code. Every disputed label, and the labels of all 8 live cases. When to keep the verifier strict and when to relax a rule. Which review findings to act on.
- What I checked: I ran the agent live with real keys and read the answers against their sources. An agent drafted each case note from the case's sources ([39b467f]). Two notes needed a correction:
  - `arctic-bad`: my example said S1 records Denmark's deferral. The deferral is in S2, and the note now says S2.
  - `velo-ok`: the answer calls S2's test "independent". S2 says only "our test". The label stays correct, and the note flags the wording.

  I checked each note against its sources and signed off ([c8b468c]). A separate agent reviewed the PR adversarially.
- What live runs caught. Each fix has its own commit:
  - An empty answer passed the verifier. No sentences meant no failures ([cb44e02]).
  - Nemotron's hidden reasoning used 8,343 output tokens and returned nothing ([4ae9458]).
  - The model answered "this year" with 2024 data. The model did not know the date ([4ae9458]).
  - `【S1†L2】` citations. First I named the format in the repair prompt ([41c702c]). The agent eval showed this fix failed. I reversed the decision, and the verifier now reads these citations ([4ee1357]).
- What the adversarial review caught: a gate which a reject-everything verifier passed ([1b461eb]), and uncited text which slipped through sentence splitting ([d9461c2]).

[39b467f]: https://github.com/singarju/Nebius_Take_Home/commit/39b467f
[c8b468c]: https://github.com/singarju/Nebius_Take_Home/commit/c8b468c
[cb44e02]: https://github.com/singarju/Nebius_Take_Home/commit/cb44e02
[4ae9458]: https://github.com/singarju/Nebius_Take_Home/commit/4ae9458
[41c702c]: https://github.com/singarju/Nebius_Take_Home/commit/41c702c
[4ee1357]: https://github.com/singarju/Nebius_Take_Home/commit/4ee1357
[1b461eb]: https://github.com/singarju/Nebius_Take_Home/commit/1b461eb
[d9461c2]: https://github.com/singarju/Nebius_Take_Home/commit/d9461c2

## Decisions and trade-offs

Full log in [`docs/DECISIONS.md`](docs/DECISIONS.md). The main decisions:

- Deterministic checks before any model judge. Deterministic checks are free and reproducible. An entailment or LLM-judge check for meaning is the next step. The verifier eval will measure the new check.
- Cite IDs, not URLs. A fake ID is easy to detect. A fake but plausible URL needs a fetch to detect.
- One repair pass, not a loop. More passes cost tokens, and this model already ignored a precise correction once.
- Nemotron's hidden reasoning is off. In a live run, reasoning used 8,343 output tokens and returned an empty answer. With reasoning off, the same question used 644.
- Two evals, not one. The verifier eval is cheap enough to gate every push. Only the agent eval sees prompt and model changes. The agent eval is live and noisy, so the agent eval informs and does not gate.

## Known gaps

- Meaning is not checked. See the results above.
- The number check is shallow. The check asks only whether each number appears in a cited source. `test_known_gap_*` tests pin the gaps. The check is also strict in the other direction: the verifier flags "$16 billion" for "$16.28 billion".
- Sentence splitting is a heuristic, not a parser. The splitter handles common abbreviations. More than three words after a sentence's last citation count as uncited, unless the citation sits in a leading attribution ("According to its report [S1], ..."). When the splitter is unsure whether "U.S." ends a sentence, the splitter splits. A correct "U.S. Treasury" sentence then fails.
- The agent skips search on some questions. The agent eval found this problem. Not fixed yet.
- Small, mostly synthetic data. 28 verifier cases (20 synthetic) and 6 agent questions. Agent-written attacks match errors an agent finds easy to write. The first two live held-out cases came from runs which drove fixes.
- The agent compare gate is noisy at n = 6. One unchanged prompt scored 1/6 and 5/6 on the first try. The agent eval is not in CI.
- Search results are Tavily snippets. A claim true on the page but absent from the snippet counts as unsupported.
- Not tested offline: `init_chat_model` providers other than Nebius, and the `ask` path when a run raises an error. Line coverage is 99%.

## Repository

```
src/cited_agent/          agent, verifier, registry, tools, tracing, prompts, CLI
src/cited_agent/evals/    verifier eval (cases, report, gate) and agent eval
evals/                    cases.jsonl (28 labeled), baseline.json, questions.txt, agent_runs/
tests/                    93 offline tests, fake model and fake Tavily
docs/                     DECISIONS.md, sample_trace.jsonl, sample_report.txt
TECHNICAL_STATEMENT.md
BUILD_RECORD.md
```
