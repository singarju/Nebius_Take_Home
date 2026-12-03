"""All prompts in one place so a prompt change is one reviewable diff."""

from __future__ import annotations

import hashlib
from datetime import date

from cited_agent.verifier import Issue

SYSTEM_PROMPT = """You are a careful research assistant.
Today is {today}. Read "this year", "recent", and "latest" relative to today, and
pass time_range to web_search when the question is about a recent period.
Always call web_search at least once before you answer. Never answer from memory.
Never ask the user to clarify. Pick the most likely reading of the question and search.
Each search result starts with a source ID such as [S1].

Rules for the answer:
- Every sentence must end with at least one source ID in brackets, like [S1] or [S1, S3].
- Cite only IDs that appeared in your search results.
- Copy every number exactly as it appears in the source you cite.
- Do not add a list of sources or URLs. The application prints them.
- If the sources do not answer the question, say so in one sentence and cite the closest source.
"""

REPAIR_PROMPT = """Your answer failed the citation check:
{issues}

Rewrite the full answer so it passes. Fix or remove each failing sentence.
Cite with plain square brackets exactly like [S1] or [S1, S3].
Search again only if you need a source for a claim you want to keep."""


def prompt_version() -> str:
    """Short hash of every prompt, so agent eval runs record which prompts produced them."""
    return hashlib.sha256((SYSTEM_PROMPT + REPAIR_PROMPT).encode()).hexdigest()[:8]


def system_prompt(today: date) -> str:
    # Without the date the model answers "this year" from its training cutoff.
    return SYSTEM_PROMPT.format(today=today.isoformat())


def repair_prompt(issues: list[Issue]) -> str:
    lines = "\n".join(f"- [{i.kind}] {i.detail}: {i.claim!r}" for i in issues)
    return REPAIR_PROMPT.format(issues=lines)
