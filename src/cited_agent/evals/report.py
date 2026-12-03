"""Replay cases through the verifier and measure agreement with human labels.

No model calls: each case carries its own sources and answer, so the eval is
free, fast, and gives the same numbers on every run.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from cited_agent.evals.cases import Case
from cited_agent.registry import SourceRegistry
from cited_agent.verifier import Verdict, verify

Z95 = 1.96


@dataclass(frozen=True)
class Scored:
    case: Case
    verdict: Verdict

    @property
    def outcome(self) -> str:
        truth = "accept" if self.case.label == "correct" else "reject"
        said = "accept" if self.verdict.accepted else "reject"
        return f"{'true' if truth == said else 'false'}_{said}"


def score(cases: list[Case]) -> list[Scored]:
    return [Scored(c, verify(c.answer, SourceRegistry.from_sources(c.sources))) for c in cases]


def wilson(k: int, n: int) -> tuple[float, float]:
    """95% Wilson interval. Unlike the normal approximation it stays inside [0, 1]
    and is honest at the small n and zero counts this eval has."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + Z95**2 / n
    centre = (p + Z95**2 / (2 * n)) / denom
    half = Z95 * math.sqrt(p * (1 - p) / n + Z95**2 / (4 * n * n)) / denom
    return (round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3))


def _rate(scored: list[Scored], label: str, outcome: str) -> dict[str, Any]:
    pool = [s for s in scored if s.case.label == label]
    k = sum(s.outcome == outcome for s in pool)
    low, high = wilson(k, len(pool))
    return {
        "k": k,
        "n": len(pool),
        "rate": round(k / len(pool), 3) if pool else None,
        "low": low,
        "high": high,
    }


def _rates(scored: list[Scored]) -> dict[str, Any]:
    return {
        "false_accept": _rate(scored, "incorrect", "false_accept"),
        "false_reject": _rate(scored, "correct", "false_reject"),
    }


def build_report(scored: list[Scored]) -> dict[str, Any]:
    error_types = sorted({s.case.error_type for s in scored} - {"none"})
    return {
        "n": len(scored),
        "overall": _rates(scored),
        "by_set": {
            v: _rates([s for s in scored if s.case.set == v]) for v in sorted({s.case.set for s in scored})
        },
        "by_origin": {
            v: _rates([s for s in scored if s.case.origin == v])
            for v in sorted({s.case.origin for s in scored})
        },
        "false_accept_by_error_type": {
            t: _rate([s for s in scored if s.case.error_type == t], "incorrect", "false_accept")
            for t in error_types
        },
        "misjudged": [
            {
                "id": s.case.id,
                "set": s.case.set,
                "error_type": s.case.error_type,
                "outcome": s.outcome,
                "issues": [f"{i.kind}: {i.detail}" for i in s.verdict.issues],
            }
            for s in scored
            if s.outcome.startswith("false")
        ],
    }


def _format_rate(r: dict[str, Any]) -> str:
    if r["n"] == 0:
        return "n/a (n=0)"
    return f"{r['k']}/{r['n']} = {r['rate']:.0%}  [95% CI {r['low']:.0%}-{r['high']:.0%}]"


def render(report: dict[str, Any]) -> str:
    lines = [f"Cases: {report['n']}", ""]
    for title, groups in [
        ("Overall", {"all": report["overall"]}),
        ("By set", report["by_set"]),
        ("By origin", report["by_origin"]),
    ]:
        lines.append(title)
        for name, rates in groups.items():
            lines.append(f"  {name:<11} false accept {_format_rate(rates['false_accept'])}")
            lines.append(f"  {'':<11} false reject {_format_rate(rates['false_reject'])}")
        lines.append("")
    lines.append("False accept by error type")
    for name, r in report["false_accept_by_error_type"].items():
        lines.append(f"  {name:<14} {_format_rate(r)}")
    lines.append("")
    lines.append(f"Misjudged cases ({len(report['misjudged'])})")
    for m in report["misjudged"]:
        issues = "; ".join(m["issues"]) or "verifier found no issue"
        lines.append(f"  {m['id']} [{m['set']}, {m['error_type']}] {m['outcome']}: {issues}")
    return "\n".join(lines)


GATED_RATES = ("false_accept", "false_reject")


def regression_rates(report: dict[str, Any]) -> dict[str, float]:
    """Raises if either regression rate has no cases: no measurement is not 0%."""
    regression = report["by_set"].get("regression")
    missing = [name for name in GATED_RATES if regression is None or regression[name]["n"] == 0]
    if missing:
        raise ValueError(
            "the regression set has no cases to measure "
            + " or ".join(name.replace("_", " ") for name in missing)
        )
    return {name: regression[name]["rate"] for name in GATED_RATES}


def gate_failures(report: dict[str, Any], baseline: dict[str, float]) -> list[str]:
    """Both regression rates gate, because either one alone can be gamed: a verifier
    that rejects everything has no false accepts. The held-out set is reported only."""
    current = regression_rates(report)
    return [
        f"regression {name.replace('_', ' ')} {current[name]:.0%} > baseline {baseline[name]:.0%}"
        for name in GATED_RATES
        if current[name] > baseline[name]
    ]
