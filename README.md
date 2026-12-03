# cited-agent: an evaluation loop for cited answers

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
uv run cited-agent ask "..." --otlp                              # send spans to an OTLP endpoint (uv sync --extra otlp)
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

## Evaluation

Full method, results and known gaps: [`docs/EVALS.md`](docs/EVALS.md).

- Verifier eval. 28 labeled cases replay through the verifier with no model call. The report gives false accept and false reject rates with 95% Wilson intervals. CI fails if either regression rate rises. The verifier passed 7 of 10 wrong-meaning answers, so a pass means the form is right and not that the meaning is right.
- Agent eval. 6 fixed questions run live. Each run file records pass rate, repairs, tokens and latency per prompt version and model. Three runs of one prompt scored 1/6 and 5/6 on the first try, so one run of 6 does not decide anything.
- Open items. The prompt now forbids answering without a search. No live run has measured the fix.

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

Spans carry counts, IDs and verdicts. Spans never carry prompts, answers, queries or keys. You share a trace without leaking content. The SDK's `ConsoleSpanExporter` writes spans as JSON lines. To send spans to Jaeger, Langfuse or Phoenix, run `uv sync --extra otlp`, set `OTEL_EXPORTER_OTLP_ENDPOINT` (and `OTEL_EXPORTER_OTLP_HEADERS` if the backend needs them), and add `--otlp` to `ask`.

## How I used AI

AI drafted the code, tests, synthetic cases and first doc drafts. I set the scope, settled every disputed label, signed off the live labels and chose which review findings to fix. Detail, with commit links: [`docs/HOW_I_USED_AI.md`](docs/HOW_I_USED_AI.md). Turn-by-turn record: [`BUILD_RECORD.md`](BUILD_RECORD.md).

## Decisions and trade-offs

Full log in [`docs/DECISIONS.md`](docs/DECISIONS.md). The main decisions:

- Deterministic checks before any model judge. Deterministic checks are free and reproducible. An entailment or LLM-judge check for meaning is the next step. The verifier eval will measure the new check.
- Cite IDs, not URLs. A fake ID is easy to detect. A fake but plausible URL needs a fetch to detect.
- One repair pass, not a loop. More passes cost tokens, and this model already ignored a precise correction once.
- Nemotron's hidden reasoning is off. In a live run, reasoning used 8,343 output tokens and returned an empty answer. With reasoning off, the same question used 644.
- Two evals, not one. The verifier eval is cheap enough to gate every push. Only the agent eval sees prompt and model changes. The agent eval is live and noisy, so the agent eval informs and does not gate.

## Repository

```
src/cited_agent/          agent, verifier, registry, tools, tracing, prompts, CLI
src/cited_agent/evals/    verifier eval (cases, report, gate) and agent eval
evals/                    cases.jsonl (28 labeled), baseline.json, questions.txt, agent_runs/
tests/                    95 offline tests, fake model and fake Tavily
docs/                     EVALS.md, HOW_I_USED_AI.md, DECISIONS.md, sample_trace.jsonl, sample_report.txt
TECHNICAL_STATEMENT.md
BUILD_RECORD.md
```
