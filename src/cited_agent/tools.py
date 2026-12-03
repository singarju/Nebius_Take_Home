"""Tavily search exposed as a LangChain tool that registers every result."""

from __future__ import annotations

from typing import Any, Literal, Protocol

from langchain_core.tools import BaseTool, tool

from cited_agent.registry import SourceRegistry

SEARCH_TIMEOUT_SECONDS = 20
# The agent's search budget counts calls by this name, so it must match the tool.
SEARCH_TOOL_NAME = "web_search"
TimeRange = Literal["day", "week", "month", "year"]


class SearchClient(Protocol):
    def search(self, query: str, **kwargs: Any) -> dict[str, Any]: ...


def make_search_tool(client: SearchClient, registry: SourceRegistry, max_results: int = 5) -> BaseTool:
    @tool(SEARCH_TOOL_NAME)
    def web_search(query: str, time_range: TimeRange | None = None) -> str:
        """Search the web. Returns results, each starting with a source ID to cite.

        Args:
            query: What to search for.
            time_range: Only return results from the last day, week, month, or year.
        """
        filters = {"time_range": time_range} if time_range else {}
        response = client.search(query, max_results=max_results, timeout=SEARCH_TIMEOUT_SECONDS, **filters)
        results = response.get("results", [])
        if not results:
            return f"No results for {query!r}. Try a different query."
        # Compact text, not raw JSON: the model needs ID, title, URL, and the
        # snippet; scores and metadata only cost tokens.
        blocks = []
        for result in results:
            source = registry.add(result["url"], result.get("title", ""), result.get("content", ""))
            blocks.append(f"[{source.id}] {source.title}\n{source.url}\n{source.content}")
        return "\n\n".join(blocks)

    return web_search
