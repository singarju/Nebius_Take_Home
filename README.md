# cited-agent: an evaluation loop for cited answers

The starter agent had no way to tell a good answer from a bad one. This project adds
an evaluation loop that measures whether the agent's cited answers can be trusted, and
fails CI when a change makes them less trustworthy.

```
capture ──► label ──► replay ──► report ──► gate
live runs    human +    through    false accept /   CI exits 1 if the
saved as     blind      the        false reject     regression false
eval cases   agent      verifier   with 95% CIs     accept rate rises
```

1. **Capture.** `ask --capture` saves a real run (question, sources, answer) as an unlabeled case.
2. **Label.** A human labels each case, a second agent labels it blind, and the human signs off.
3. **Replay.** `cited-agent eval` runs every saved answer through the citation verifier.
   It makes no model calls, so it's free and deterministic.
4. **Report.** False accept and false reject rates with 95% Wilson intervals, by error
   type, set, and origin, with every misjudged case listed.
5. **Gate.** CI fails if the regression set's false accept rate rises above the baseline.

What it evaluates: every sentence in an answer must cite a source ID (`[S1]`) the agent
actually retrieved, and a deterministic verifier checks citations and numbers before the
user sees the answer.

What it found, on 22 labeled cases: the verifier caught every uncited sentence, invented
source, and changed number, but passed **4 of 6** answers whose meaning was wrong. One
of those came from a live run:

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
says "by 2032–2034", not "by 2034", and the question asked about 2026. The
[Evaluation](#evaluation) section has the method, the full results, and the limits.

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
   │  every sentence cited?  every ID retrieved?  every number in the cited source?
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
| `prompts.py` | Every prompt, in one file. |
| `tracing.py` | OpenTelemetry spans per the GenAI semantic conventions. |
| `evals/` | Case schema and loader, scorer, Wilson intervals, report, regression gate. |
| `cli.py` | `ask` and `eval`. |

## Tracing

Each run emits OpenTelemetry spans named and attributed per the
[GenAI semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/):

```
invoke_agent cited_agent      4.25s  search_count=1 repair_passes=1 accepted=true tokens=5187/644
├─ chat nvidia/Nemotron...    0.94s  tokens 414/85
├─ execute_tool web_search    0.38s
├─ chat nvidia/Nemotron...    1.29s  tokens 2237/231
├─ verify_citations           0.00s  accepted=false issue_kinds=[uncited]
├─ chat nvidia/Nemotron...    1.61s  tokens 2536/328
└─ verify_citations           0.00s  accepted=true
```

That is [`docs/sample_trace.jsonl`](docs/sample_trace.jsonl), a real run. A developer
can see the first answer failed the citation check, why, and what the repair cost.

Spans carry counts, IDs, and verdicts. They never carry prompts, answers, queries, or
keys, so a trace can be shared for debugging without leaking content. The file
exporter is the standard SDK `ConsoleSpanExporter`, so swapping in an OTLP exporter
for Jaeger, Langfuse, or Phoenix is a change to `tracing.export_to_file` only.

## Evaluation

The question the eval answers: when the verifier says "Passed", how often is the
answer actually wrong? And how often does it reject a good answer?

**Method.** Each case is one JSON line with a question, its sources, an answer, and a
human label. `cited-agent eval` replays every case through the verifier. No model is
called, so the eval is free, fast, and gives the same result every run. A false accept
is an incorrect answer the verifier passed. A false reject is a correct answer it
failed. Rates come with 95% Wilson intervals, which stay honest at small n.

**Data.** 22 cases in [`evals/cases.jsonl`](evals/cases.jsonl).

| | Regression | Held-out | Total |
|---|---|---|---|
| Synthetic | 12 | 8 | 20 |
| Live | 0 | 2 | 2 |
| Correct / incorrect | 6 / 6 | 4 / 6 | 10 / 12 |

- Synthetic cases use invented sources, marked `[synthetic]` with `example.com` URLs.
  Ten topics, one correct and one incorrect answer each. Number, fake-source, and
  uncited errors were written by hand. The wrong-meaning errors were written by an
  adversarial agent told to keep every number and citation valid.
- Live cases are real runs captured with `--capture`.
- **Labels.** A second agent labeled every case blind: no IDs, notes, or verifier
  output. It agreed with the author on all 22. A human read every case and signed off;
  one borderline case (`velo-ok`) was decided by the human and the reason is in its notes.
- **Sets.** Only the regression set gates. The held-out set is reported and never tuned
  against. A test fails if a question appears in both sets.

**Results** (full output in [`docs/sample_report.txt`](docs/sample_report.txt)):

| Error type | False accepts | 95% CI |
|---|---|---|
| number | 0 / 2 | 0–66% |
| fake_source | 0 / 2 | 0–66% |
| uncited | 0 / 2 | 0–66% |
| **wrong_meaning** | **4 / 6** | **30–90%** |
| False rejects (correct answers) | 1 / 10 | 2–40% |

What this says:

- The verifier does what it claims: it caught every uncited sentence, invented
  source, and changed number.
- It does not check meaning. Swapped entities, reversed claims, and narrowed scope
  pass. One of these was live: the model tied two unrelated facts together and
  answered a 2026 question with 2024 data, with every number correct.
- The two wrong-meaning cases it did reject were rejected for the wrong reason: one
  had an uncited filler sentence, the other used `【S1†L2】` citations. The scorer
  compares verdicts, not reasons, so the true wrong-meaning miss rate is likely higher
  than 4 of 6.
- The one false reject is a correct answer that opened with "Here is what the study
  found." Strict per-sentence citation punishes filler.
- With n = 2 per error type, "0 false accepts" still allows a true rate up to 66%.
  This is a smoke check, not a claim of trust.

**Gate.** `evals/baseline.json` stores the regression false accept rate (17%).
`cited-agent eval` exits 1 if it rises. CI runs it on every push.

**Adding live cases.** Run `ask --capture`. The case is saved with `label: null`, which
the loader rejects. Set `label` and `error_type`, get a blind second label into
`agent_label`, add the human decision as `human: ...` in `notes`, and append it to
`evals/cases.jsonl`. A test fails if any case lacks the second label or the sign-off.

## Decisions and trade-offs

Full log in [`docs/DECISIONS.md`](docs/DECISIONS.md). The main ones:

- **Deterministic checks before any model judge.** They are free, reproducible, and
  have no false accepts on the errors they target. An entailment or LLM-judge check
  for meaning is the next step, and this eval is the harness to measure it with.
- **Cite IDs, not URLs.** A fake ID is detectable. A fake but plausible URL is not
  without fetching it.
- **One repair pass, not a loop.** Live, it fixed the failed check in 2 of 3 runs.
  The third kept an unsupported citation format, which the repair prompt now names
  explicitly. A loop would cost tokens on a model that ignored the first correction.
- **Nemotron's hidden reasoning is off.** Live, it used 8,343 output tokens and
  returned an empty answer. With it off, the same question took 644. The verifier and
  repair pass do the checking instead.
- **The eval replays saved answers.** It measures the verifier, not the agent. Agent
  quality needs live runs; those feed the eval through `--capture`.

## Known gaps

- The verifier misses wrong meaning when numbers and citations are valid. Measured above.
- A number written differently from the source ("$16 billion" for "$16.28 billion",
  "1.5 billion" for "1,500 million") is flagged. That is strict by design but costs
  false rejects.
- 22 cases, 20 synthetic. Agent-written attacks match errors an agent finds easy to
  write, not the errors a live model makes. Both labelers are models from one family
  plus one human, so their agreement is weak evidence.
- Search results are truncated Tavily snippets. A claim can be true on the page but
  absent from the snippet, which the verifier treats as unsupported.
- Not tested offline: the real model loaders, the trace file exporter, and the CLI
  paths for `--trace` and run failure. All need live keys. Coverage is otherwise 96%.

## Repository

```
src/cited_agent/   agent, verifier, registry, tools, tracing, prompts, CLI
src/cited_agent/evals/   case schema, scorer, report, gate
evals/             cases.jsonl (22 labeled cases), baseline.json
tests/             52 offline tests, fake model and fake Tavily
docs/              DECISIONS.md, sample_trace.jsonl, sample_report.txt
TECHNICAL_STATEMENT.md
```

The build record, the full coding-agent session, is shared separately.
