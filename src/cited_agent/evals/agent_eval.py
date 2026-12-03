"""Agent-level eval: run the live agent on fixed questions and record how its answers
fare, per prompt version and model, so a prompt or model change can be compared.

This measures citation discipline (does the answer pass the verifier, on the first
try or after repair, and at what cost), not truth: the verifier eval shows the
verifier passes most wrong-meaning answers. Truth needs the captured answers to be
labeled and added to evals/cases.jsonl.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from statistics import mean
from typing import Any

from cited_agent.agent import RunResult


@dataclass(frozen=True)
class AgentRecord:
    question: str
    passed_first_try: bool
    passed_final: bool
    empty: bool
    issue_kinds: list[str]
    repair_passes: int
    searches: int
    input_tokens: int
    output_tokens: int
    seconds: float

    @classmethod
    def from_result(cls, result: RunResult, seconds: float) -> AgentRecord:
        kinds = sorted({i.kind for i in result.verdict.issues})
        return cls(
            question=result.question,
            # The agent repairs only after a failed check, so no repair means the
            # first answer passed.
            passed_first_try=result.verdict.accepted and result.repair_passes == 0,
            passed_final=result.verdict.accepted,
            empty="empty" in kinds,
            issue_kinds=kinds,
            repair_passes=result.repair_passes,
            searches=result.search_count,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            seconds=round(seconds, 2),
        )


def timed[T](fn: Callable[..., T], *args: Any, **kwargs: Any) -> tuple[T, float]:
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, time.perf_counter() - start


def summarize(records: list[AgentRecord]) -> dict[str, float]:
    return {
        "n": len(records),
        "pass_rate_first_try": round(mean(r.passed_first_try for r in records), 3),
        "pass_rate_final": round(mean(r.passed_final for r in records), 3),
        "empty_answers": sum(r.empty for r in records),
        "mean_searches": round(mean(r.searches for r in records), 2),
        "mean_input_tokens": round(mean(r.input_tokens for r in records)),
        "mean_output_tokens": round(mean(r.output_tokens for r in records)),
        "mean_seconds": round(mean(r.seconds for r in records), 2),
    }


def regressions(current: dict[str, float], previous: dict[str, float]) -> list[str]:
    """Changes that make answers less trustworthy. Cost and latency are reported, not gated."""
    found = [
        f"{name} fell from {previous[name]:.0%} to {current[name]:.0%}"
        for name in ("pass_rate_first_try", "pass_rate_final")
        if current[name] < previous[name]
    ]
    if current["empty_answers"] > previous["empty_answers"]:
        found.append(f"empty answers rose from {previous['empty_answers']} to {current['empty_answers']}")
    return found
