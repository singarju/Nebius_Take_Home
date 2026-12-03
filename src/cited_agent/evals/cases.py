"""Eval case schema and loader. One JSON object per line."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from cited_agent.registry import Source

SETS = {"regression", "held_out"}
ORIGINS = {"live", "synthetic"}
LABELS = {"correct", "incorrect"}
ERROR_TYPES = {"none", "number", "fake_source", "uncited", "wrong_meaning"}
FIELDS = [
    "id",
    "set",
    "origin",
    "question",
    "sources",
    "answer",
    "label",
    "error_type",
    "agent_label",
    "notes",
]


@dataclass(frozen=True)
class Case:
    id: str
    set: str
    origin: str
    question: str
    sources: list[Source]
    answer: str
    label: str
    error_type: str
    agent_label: str | None
    notes: str

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


class CaseError(ValueError):
    pass


def _check_choice(where: str, name: str, value: Any, allowed: set[str]) -> None:
    if value not in allowed:
        raise CaseError(f"{where}: {name} is {value!r}, expected one of {sorted(allowed)}")


def parse_case(raw: dict[str, Any], where: str) -> Case:
    missing = [f for f in FIELDS if f not in raw]
    if missing:
        raise CaseError(f"{where}: missing fields {missing}")
    _check_choice(where, "set", raw["set"], SETS)
    _check_choice(where, "origin", raw["origin"], ORIGINS)
    _check_choice(where, "label", raw["label"], LABELS)
    _check_choice(where, "error_type", raw["error_type"], ERROR_TYPES)
    if raw["agent_label"] is not None:
        _check_choice(where, "agent_label", raw["agent_label"], LABELS)
    # A correct answer has no error, and an incorrect one must say what is wrong,
    # so the report can break false accepts down by error type.
    if (raw["label"] == "correct") != (raw["error_type"] == "none"):
        raise CaseError(f"{where}: label {raw['label']!r} conflicts with error_type {raw['error_type']!r}")
    sources = [Source(**s) for s in raw["sources"]]
    return Case(**{**raw, "sources": sources})


def load_cases(path: Path) -> list[Case]:
    cases: list[Case] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            cases.append(parse_case(json.loads(line), f"{path.name}:{line_no}"))
    check_unique(cases)
    return cases


def check_unique(cases: list[Case]) -> None:
    """Reject duplicate IDs, and any question that appears in both sets, because a
    held-out case that repeats a regression case measures nothing new."""
    seen: set[str] = set()
    for case in cases:
        if case.id in seen:
            raise CaseError(f"Duplicate case id {case.id!r}")
        seen.add(case.id)
    by_set = {s: {c.question for c in cases if c.set == s} for s in SETS}
    leaked = by_set["regression"] & by_set["held_out"]
    if leaked:
        raise CaseError(f"Questions in both sets: {sorted(leaked)}")
