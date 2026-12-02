"""Command line: ask a question, or run the offline eval."""

from __future__ import annotations

import json
import os
import sys
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.markup import escape

from cited_agent.agent import DEFAULT_MODEL, RunResult, load_model, run
from cited_agent.evals.cases import load_cases
from cited_agent.evals.report import build_report, passes_gate, regression_false_accept_rate, render, score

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


def require_env(name: str, where: str) -> None:
    if not os.getenv(name):
        console.print(f"[bold red]Missing {name}.[/bold red] Create a key at {where} and put it in .env")
        raise typer.Exit(code=1)


def print_result(result: RunResult) -> None:
    console.rule("Answer")
    console.print(escape(result.answer))
    console.rule("Sources")
    for source in result.sources:
        console.print(f"[bold]\\[{source.id}][/bold] {escape(source.title)}\n      {source.url}")
    console.rule("Citation check")
    if result.verdict.accepted:
        console.print("[green]Passed:[/green] every sentence cites a retrieved source and its numbers match.")
    else:
        console.print("[bold red]Failed. Treat the flagged sentences as unverified:[/bold red]")
        for issue in result.verdict.issues:
            console.print(f"  \\[{issue.kind}] {escape(issue.detail)}: {escape(issue.claim)}")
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
    max_searches: Annotated[int, typer.Option(min=1, help="Search budget per pass")] = 4,
    trace: Annotated[Path | None, typer.Option(help="Append OpenTelemetry spans as JSON lines")] = None,
    capture: Annotated[Path | None, typer.Option(help="Append this run as an unlabeled eval case")] = None,
    capture_set: Annotated[str, typer.Option(help="Eval set for --capture")] = "held_out",
) -> None:
    """Research a question and print an answer with checked citations."""
    load_dotenv()
    require_env("TAVILY_API_KEY", "https://app.tavily.com")
    if model.startswith("nebius:"):
        require_env("NEBIUS_API_KEY", "https://tokenfactory.nebius.com")

    from tavily import TavilyClient

    trace_file = None
    if trace:
        from cited_agent.tracing import export_to_file

        trace_file = export_to_file(trace)
    try:
        result = run(" ".join(question), load_model(model), TavilyClient(), max_searches=max_searches)
    except Exception as exc:
        console.print(f"[bold red]Run failed:[/bold red] {type(exc).__name__}: {escape(str(exc))}")
        raise typer.Exit(code=1) from None
    finally:
        if trace_file:
            trace_file.close()

    # Save before printing so a display error cannot lose a paid run.
    case_id = capture_case(result, capture, capture_set) if capture else None
    print_result(result)
    if case_id:
        console.print(f"Captured case {case_id} in {capture}")
    if not result.verdict.accepted:
        raise typer.Exit(code=2)


@app.command("eval")
def eval_command(
    cases: Annotated[Path, typer.Option(help="Labeled cases, one JSON object per line")] = DEFAULT_CASES,
    baseline: Annotated[Path, typer.Option(help="Stored regression false accept rate")] = DEFAULT_BASELINE,
    write_baseline: Annotated[bool, typer.Option(help="Store the current rate as the new baseline")] = False,
) -> None:
    """Replay labeled cases through the verifier. Exit 1 if regression false accepts rise."""
    report = build_report(score(load_cases(cases)))
    console.print(render(report), highlight=False, markup=False)

    current = regression_false_accept_rate(report)
    if write_baseline:
        baseline.write_text(json.dumps({"regression_false_accept_rate": current}) + "\n", encoding="utf-8")
        console.print(f"\nBaseline set to {current:.0%}")
        return
    stored = json.loads(baseline.read_text(encoding="utf-8"))["regression_false_accept_rate"]
    summary = f"regression false accept {current:.0%} vs baseline {stored:.0%}"
    if not passes_gate(report, stored):
        console.print(f"\n[bold red]Gate failed:[/bold red] {summary}")
        raise typer.Exit(code=1)
    console.print(f"\nGate passed: {summary}")
