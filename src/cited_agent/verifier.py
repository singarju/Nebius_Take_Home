"""Deterministic citation checks. They run before any model judge because they are
cheap, reproducible, and catch the most common failures with zero false accepts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from cited_agent.registry import SourceRegistry

IssueKind = Literal["empty", "uncited", "fake_source", "number"]

CITATION = re.compile(r"\[(S\d+(?:\s*,\s*S\d+)*)\]")
LEADING_CITATIONS = re.compile(rf"^(?:{CITATION.pattern}[\s.]*)+")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
# Split after sentence punctuation when the next sentence starts with a capital,
# a digit, or a citation bracket.
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[])")


@dataclass(frozen=True)
class Issue:
    kind: IssueKind
    claim: str
    detail: str


@dataclass(frozen=True)
class Verdict:
    issues: list[Issue] = field(default_factory=list)

    @property
    def accepted(self) -> bool:
        return not self.issues


def split_claims(answer: str) -> list[str]:
    """Split an answer into sentence-level claims. Headings and blank lines are not claims."""
    claims: list[str] = []
    for line in answer.splitlines():
        line = line.strip().lstrip("-*• ").strip()
        if not line or line.startswith("#"):
            continue
        for part in SENTENCE_BREAK.split(line):
            # A citation after the full stop ("... grew 20%. [S1] Next ...") belongs
            # to the sentence before it, not the one it precedes.
            leading = LEADING_CITATIONS.match(part)
            if claims and leading:
                claims[-1] = f"{claims[-1]} {leading.group().strip()}"
                part = part[leading.end() :]
            if part.strip():
                claims.append(part)
    return claims


def cited_ids(claim: str) -> list[str]:
    return [i.strip() for group in CITATION.findall(claim) for i in group.split(",")]


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUMBER.findall(text)}


def verify(answer: str, registry: SourceRegistry) -> Verdict:
    """Check that every claim cites a registered source and that every number in a
    claim appears in at least one source it cites. Meaning is not checked."""
    claims = split_claims(answer)
    if not claims:
        # "Every claim is cited" is vacuously true of nothing; an empty answer
        # must never pass.
        return Verdict([Issue("empty", "", "answer has no text")])
    issues: list[Issue] = []
    for claim in claims:
        ids = cited_ids(claim)
        if not ids:
            issues.append(Issue("uncited", claim, "claim has no citation"))
            continue
        unknown = [i for i in ids if registry.get(i) is None]
        if unknown:
            issues.append(Issue("fake_source", claim, f"unknown source ids: {', '.join(unknown)}"))
            continue
        source_numbers = set().union(*(_numbers(registry.get(i).content) for i in ids))
        missing = _numbers(CITATION.sub("", claim)) - source_numbers
        if missing:
            issues.append(
                Issue("number", claim, f"numbers not in cited sources: {', '.join(sorted(missing))}")
            )
    return Verdict(issues)
