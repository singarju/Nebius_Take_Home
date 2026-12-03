"""Source registry: the only sources an answer may cite."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    id: str
    url: str
    title: str
    content: str


class SourceRegistry:
    """Gives each retrieved URL a short stable ID such as S1.

    The model cites IDs, not URLs, so it cannot invent a plausible-looking link:
    any ID missing from the registry is caught by the verifier.
    """

    def __init__(self) -> None:
        self._by_id: dict[str, Source] = {}
        self._id_by_url: dict[str, str] = {}

    @classmethod
    def from_sources(cls, sources: list[Source]) -> SourceRegistry:
        registry = cls()
        for source in sources:
            if source.id in registry._by_id:
                raise ValueError(f"Duplicate source id {source.id!r}")
            registry._by_id[source.id] = source
            registry._id_by_url[source.url] = source.id
        return registry

    def add(self, url: str, title: str, content: str) -> Source:
        """Register a search result, merging snippets when a URL repeats across queries."""
        content = " ".join(content.split())
        existing_id = self._id_by_url.get(url)
        if existing_id is None:
            source = Source(f"S{len(self._by_id) + 1}", url, title, content)
        else:
            old = self._by_id[existing_id]
            merged = old.content if content in old.content else f"{old.content} ... {content}"
            source = Source(old.id, url, old.title, merged)
        self._by_id[source.id] = source
        self._id_by_url[url] = source.id
        return source

    def get(self, source_id: str) -> Source | None:
        return self._by_id.get(source_id)

    def all(self) -> list[Source]:
        return list(self._by_id.values())
