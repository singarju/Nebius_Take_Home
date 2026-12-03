"""Command line: ask a question, run the offline verifier eval, or run the live agent eval."""

from __future__ import annotations

import json
import os
import sys
import uuid
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.markup import escape

from cited_agent.agent import DEFAULT_MAX_SEARCHES, DEFAULT_MODEL, RunResult, load_model, run
from cited_agent.evals.agent_eval import AgentRecord, regressions, summarize, timed
from cited_agent.evals.cases import load_cases
from cited_agent.evals.report import build_report, gate_failures, regression_rates, render, score
from cited_agent.prompts import prompt_version

app = typer.Typer(add_completion=False, no_args_is_help=True)
console = Console()


@app.callback()
def _utf8_output() -> None:
    # Model output contains characters such as U+202F that a legacy Windows code
    # page cannot encode; replacing them beats crashing after a paid run.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


DEFAULT_CASES = Path("evals/cases.jsonl")
DEFAULT_BASELINE = Path("evals/baseline.json")
DEFAULT_QUESTIONS = Path("evals/questions.txt")
DEFAULT_RUNS = Path("evals/agent_runs")
# Captured answers go to held-out: a fresh live answer has not been tuned against.
CAPTURE_SET = "held_out"
# `ask` exits 2 when the answer fails the citation check, so scripts can tell it from a crash (1).
EXIT_UNVERIFIED = 2


def require_env(name: str, where: str) -> None:
    if not os.getenv(name):
        console.print(f"[bold red]Missing {name}.[/bold red] Create a key at {where} and put it in .env")
        raise typer.Exit(code=1)


def require_keys(model: str) -> None:
    load_dotenv()
    require_env("TAVILY_API_KEY", "https://app.tavily.com")
    if model.startswith("nebius:"):
        require_env("NEBIUS_API_KEY", "https://tokenfactory.nebius.com")


def terminal_safe(text: str, keep_newlines: bool = False) -> str:
    """Untrusted web or model text, safe to print: no Rich markup, and no control
    characters, since an ESC sequence could rewrite the screen (a fake "Passed")."""
    kept = "".join(ch for ch in text if ch.isprintable() or (keep_newlines and ch == "\n") or ch == "\t")
    return escape(kept)


def print_result(result: RunResult) -> None:
    console.rule("Answer")
    console.print(terminal_safe(result.answer, keep_newlines=True))
    console.rule("Sources")
    for source in result.sources:
        console.print(
            f"[bold]\\[{source.id}][/bold] {terminal_safe(source.title)}\n      {terminal_safe(source.url)}"
        )
    console.rule("Citation check")
    if result.verdict.accepted:
        console.print("[green]Passed:[/green] every sentence cites a retrieved source and its numbers match.")
    else:
        console.print("[bold red]Failed. Treat the flagged sentences as unverified:[/bold red]")
        for issue in result.verdict.issues:
            console.print(f"  \\[{issue.kind}] {terminal_safe(issue.detail)}: {terminal_safe(issue.claim)}")
    console.print(
        f"[dim]searches={result.search_count} repairs={result.repair_passes} "
        f"tokens in/out={result.input_tokens}/{result.output_tokens}[/dim]"
    )


def capture_case(result: RunResult, path: Path, case_set: str) -> str:
    """Append a run as an unlabeled live case. The loader rejects it until a human labels it."""
    case = {
        "id": f"live-{uuid.uuid4().hex[:8]}",
        "set": case_set,
        "origin": "live",
        "question": result.question,
        "sources": [asdict(s) for s in result.sources],
        "answer": result.answer,
        "label": None,
        "error_type": None,
        "agent_label": None,
        "notes": f"captured; verifier accepted={result.verdict.accepted}; needs human label",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(case, ensure_ascii=False) + "\n")
    return case["id"]


@app.command()
def ask(
    question: Annotated[list[str], typer.Argument(help="Question to research")],
    model: Annotated[
        str, typer.Option(help="provider:model, e.g. nebius:... or openai:gpt-4o")
    ] = DEFAULT_MODEL,
    max_searches: Annotated[int, typer.Option(min=1, help="Search budget per pass")] = DEFAULT_MAX_SEARCHES,
    trace: Annotated[Path | None, typer.Option(help="Append OpenTelemetry spans as JSON lines")] = None,
    otlp: Annotated[bool, typer.Option(help="Send spans to OTEL_EXPORTER_OTLP_ENDPOINT")] = False,
    capture: Annotated[Path | None, typer.Option(help="Append this run as an unlabeled eval case")] = None,
    capture_set: Annotated[str, typer.Option(help="Eval set for --capture")] = CAPTURE_SET,
) -> None:
    """Research a question and print an answer with checked citations."""
    require_keys(model)
    from tavily import TavilyClient

    trace_file = None
    if trace:
        from cited_agent.tracing import export_to_file

        trace_file = export_to_file(trace)
    otlp_provider = None
    if otlp:
        from cited_agent.tracing import export_otlp

        try:
            otlp_provider = export_otlp()
        except RuntimeError as exc:
            console.print(f"[bold red]{escape(str(exc))}[/bold red]")
            raise typer.Exit(code=1) from None
    try:
        result = run(" ".join(question), load_model(model), TavilyClient(), max_searches=max_searches)
    except Exception as exc:
        console.print(f"[bold red]Run failed:[/bold red] {type(exc).__name__}: {escape(str(exc))}")
        raise typer.Exit(code=1) from None
    finally:
        if trace_file:
            trace_file.close()
        if otlp_provider:
            otlp_provider.shutdown()

    # Save before printing so a display error cannot lose a paid run.
    case_id = capture_case(result, capture, capture_set) if capture else None
    print_result(result)
    if case_id:
        console.print(f"Captured case {case_id} in {capture}")
    if not result.verdict.accepted:
        raise typer.Exit(code=EXIT_UNVERIFIED)


@app.command("eval")
def eval_command(
    cases: Annotated[Path, typer.Option(help="Labeled cases, one JSON object per line")] = DEFAULT_CASES,
    baseline: Annotated[Path, typer.Option(help="Stored regression error rates")] = DEFAULT_BASELINE,
    write_baseline: Annotated[bool, typer.Option(help="Store the current rates as the new baseline")] = False,
    force: Annotated[bool, typer.Option(help="Allow --write-baseline to raise a rate")] = False,
) -> None:
    """Replay labeled cases through the verifier. Exit 1 if a regression error rate rises."""
    report = build_report(score(load_cases(cases)))
    console.print(render(report), highlight=False, markup=False)

    try:
        current = regression_rates(report)
    except ValueError as err:
        console.print(f"[bold red]Cannot gate:[/bold red] {escape(str(err))}.")
        raise typer.Exit(code=1) from err
    stored = json.loads(baseline.read_text(encoding="utf-8")) if baseline.exists() else None
    if write_baseline:
        # Lowering the bar must be a deliberate act, or the baseline drifts up
        # one convenient rewrite at a time.
        raised = [name for name in current if stored and current[name] > stored[name]]
        if raised and not force:
            console.print(
                f"[bold red]Refusing to raise baseline for {', '.join(raised)}.[/bold red] Use --force."
            )
            raise typer.Exit(code=1)
        baseline.write_text(json.dumps(current) + "\n", encoding="utf-8")
        console.print(f"\nBaseline set to {_rates_text(current)}")
        return
    if stored is None:
        console.print(f"[bold red]No baseline at {baseline}.[/bold red] Run with --write-baseline first.")
        raise typer.Exit(code=1)
    failures = gate_failures(report, stored)
    if failures:
        console.print("\n[bold red]Gate failed:[/bold red] " + "; ".join(failures))
        raise typer.Exit(code=1)
    console.print(f"\nGate passed: regression {_rates_text(current)} vs baseline {_rates_text(stored)}")


def _rates_text(rates: dict[str, float]) -> str:
    return ", ".join(f"{name.replace('_', ' ')} {value:.0%}" for name, value in rates.items())


@app.command("agent-eval")
def agent_eval_command(
    questions: Annotated[Path, typer.Option(help="Fixed questions, one per line")] = DEFAULT_QUESTIONS,
    model: Annotated[str, typer.Option(help="provider:model")] = DEFAULT_MODEL,
    max_searches: Annotated[int, typer.Option(min=1, help="Search budget per pass")] = DEFAULT_MAX_SEARCHES,
    out_dir: Annotated[Path, typer.Option(help="Where to save the run")] = DEFAULT_RUNS,
    compare: Annotated[Path | None, typer.Option(help="Earlier run to compare against")] = None,
    capture: Annotated[Path | None, typer.Option(help="Append every answer as an unlabeled case")] = None,
) -> None:
    """Run the live agent on fixed questions. With --compare, exit 1 if answers got worse."""
    require_keys(model)
    from tavily import TavilyClient

    question_list = [q.strip() for q in questions.read_text(encoding="utf-8").splitlines() if q.strip()]
    previous = _load_comparable_run(compare, question_list) if compare else None

    started = datetime.now()
    run_info = {
        "date": started.date().isoformat(),
        "started": started.isoformat(timespec="seconds"),
        "model": model,
        "prompt_version": prompt_version(),
        "questions": question_list,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    # The time is in the name because repeat runs of one prompt and model are the
    # point: a date-only name made the second run overwrite the first.
    model_slug = model.replace(":", "_").replace("/", "_")
    out = out_dir / f"{started:%Y-%m-%dT%H%M%S}_{model_slug}_{run_info['prompt_version']}.json"

    # Saved after every question, so a failed request does not throw away the paid
    # runs before it. The file says complete only once every question has run.
    records: list[AgentRecord] = []
    for question in question_list:
        result, seconds = timed(run, question, load_model(model), TavilyClient(), max_searches=max_searches)
        record = AgentRecord.from_result(result, seconds)
        records.append(record)
        _write_run(out, run_info, records, complete=False)
        if capture:
            capture_case(result, capture, CAPTURE_SET)
        status = "pass" if record.passed_final else "FAIL " + ",".join(record.issue_kinds)
        console.print(f"{status:<20} repairs={record.repair_passes} {seconds:5.1f}s  {escape(question)}")
    summary = _write_run(out, run_info, records, complete=True)

    console.print(f"\nmodel={model} prompt={run_info['prompt_version']} saved to {out}")
    _print_summary(summary, previous)


def _load_comparable_run(path: Path, question_list: list[str]) -> dict[str, Any]:
    """Read an earlier run for --compare, or exit if comparing with it would mislead."""
    previous = json.loads(path.read_text(encoding="utf-8"))
    if previous["questions"] != question_list:
        console.print("[bold red]Cannot compare:[/bold red] the runs used different questions.")
        raise typer.Exit(code=1)
    if not previous.get("complete", True):
        console.print("[bold red]Cannot compare:[/bold red] that run stopped before every question ran.")
        raise typer.Exit(code=1)
    return previous


def _write_run(
    out: Path, run_info: dict[str, Any], records: list[AgentRecord], complete: bool
) -> dict[str, float]:
    summary = summarize(records)
    document = {**run_info, "complete": complete, "summary": summary, "records": [asdict(r) for r in records]}
    out.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")
    return summary


def _print_summary(summary: dict[str, float], previous: dict[str, Any] | None) -> None:
    """Print the run's summary; with an earlier run, show its values and exit 1 if worse."""
    for name, value in summary.items():
        before = f"  (was {previous['summary'][name]})" if previous else ""
        console.print(f"  {name:<20} {value}{before}")
    if previous:
        worse = regressions(summary, previous["summary"])
        if worse:
            console.print("[bold red]Worse than the compared run:[/bold red] " + "; ".join(worse))
            raise typer.Exit(code=1)
        console.print("No regression against the compared run.")
