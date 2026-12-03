"""Deterministic citation checks. They run before any model judge because they are
cheap and reproducible. They check that claims are cited and that numbers appear in
the cited sources. They do not check meaning or which quantity a number belongs to;
see the known-gap tests in tests/test_verifier.py."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from cited_agent.registry import SourceRegistry

IssueKind = Literal["empty", "uncited", "fake_source", "number"]

CITATION = re.compile(r"\[(S\d+(?:\s*,\s*S\d+)*)\]")
# Nemotron drifts to OpenAI-style 【S2】 or 【S2†L3】 citations and kept them through
# a repair prompt that asked for [S2]. The ID is what matters, so read them as [S2].
FULLWIDTH_CITATION = re.compile(r"【\s*(S\d+(?:\s*,\s*S\d+)*)(?:†[^】]*)?】")
LEADING_CITATIONS = re.compile(rf"^(?:{CITATION.pattern}[\s.]*)+")
# A sign or a leading decimal point is part of the number: "-20%" is not "20%", and
# ".5" is not "5". A minus is a sign only at the start of a word; one right after
# anything else ("13.6-15.6%", "20%-30%", "$5-$7") is a range.
NUMBER = re.compile(r"(?:(?<![^\s(\[\"'“])[-−])?(?:\d[\d,]*(?:\.\d+)?|(?<![\w.])\.\d+)")
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=\S)")
# A break after these is never a sentence end ("e.g. Bing", "Dr. Lee").
NEVER_ENDS_SENTENCE = re.compile(r"\b(?:e\.g|i\.e|vs|approx|Dr|Mr|Mrs|Ms|No)\.$")
# These can end a sentence ("... grew in the U.S. Lumora is ..."), so a break after
# them only joins when the next word is lowercase or a number ("45% of U.S. adults").
# Joining on a capital would let an uncited sentence hide inside a cited one; splitting
# instead risks a false reject, which is the safer error.
MAY_END_SENTENCE = re.compile(r"(?:\b(?:[A-Za-z]\.){2,}|\b(?:etc|Inc|Ltd|Corp|Co)\.)$")
CONTINUES_SENTENCE = re.compile(r"^[a-z0-9]")
# Words after a sentence's last citation that make an uncited claim of their own
# ("... [S1], and Lumora will acquire Google."). Short tails like "in 2025." are fine.
MAX_UNCITED_TAIL_WORDS = 3
WORD = re.compile(r"[A-Za-z]+")
# A citation inside a leading attribution covers the rest of the sentence:
# "According to its annual report [S1], revenue rose 38%." A bare "In" is not an
# attribution ("In 2025 revenue grew [S1], and ..."), so it needs a named document.
DOCUMENT = r"(?:report|filing|study|survey|statement|release|article|paper|announcement|letter|analysis)s?"
ATTRIBUTION_LEAD = re.compile(
    r"^(?:(?:According to|As (?:reported|stated|noted|shown) (?:in|by)|Per(?! capita)|Citing)\b"
    r"[^\[\].!?]{0,80}"
    rf"|In\b[^\[\].!?]{{0,60}}\b{DOCUMENT}\s*){CITATION.pattern}\s*,"
)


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
        for part in _sentences(line):
            # A citation after the full stop ("... grew 20%. [S1] Next ...") belongs
            # to the sentence before it, not the one it precedes.
            leading = LEADING_CITATIONS.match(part)
            if claims and leading:
                claims[-1] = f"{claims[-1]} {leading.group().strip()}"
                part = part[leading.end() :]
            if part.strip():
                claims.append(part)
    return claims


def _sentences(line: str) -> list[str]:
    sentences: list[str] = []
    for part in SENTENCE_BREAK.split(line):
        if sentences and (
            NEVER_ENDS_SENTENCE.search(sentences[-1])
            or (MAY_END_SENTENCE.search(sentences[-1]) and CONTINUES_SENTENCE.match(part))
        ):
            sentences[-1] = f"{sentences[-1]} {part}"
        else:
            sentences.append(part)
    return sentences


def cited_ids(claim: str) -> list[str]:
    return [i.strip() for group in CITATION.findall(claim) for i in group.split(",")]


def _numbers(text: str) -> set[str]:
    numbers = set()
    for raw in NUMBER.findall(text):
        n = raw.replace(",", "").replace("−", "-").rstrip(".")
        sign, n = ("-", n[1:]) if n.startswith("-") else ("", n)
        numbers.add(sign + ("0" + n if n.startswith(".") else n))  # ".5" and "0.5" match
    return numbers


def verify(answer: str, registry: SourceRegistry) -> Verdict:
    """Check that every claim cites a registered source and that every number in a
    claim appears in at least one source it cites. Meaning is not checked."""
    claims = split_claims(FULLWIDTH_CITATION.sub(r"[\1]", answer))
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
        last_citation_end = [*CITATION.finditer(claim)][-1].end()
        lead = ATTRIBUTION_LEAD.match(claim)
        tail = claim[last_citation_end:]
        attributed = lead is not None and last_citation_end <= lead.end()
        if not attributed and len(WORD.findall(tail)) > MAX_UNCITED_TAIL_WORDS:
            issues.append(
                Issue("uncited", claim, f"text after the last citation is uncited: {tail.strip()!r}")
            )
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
