from __future__ import annotations

from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

# The global tracer provider can be set only once per process.
EXPORTER = InMemorySpanExporter()
_provider = TracerProvider()
_provider.add_span_processor(SimpleSpanProcessor(EXPORTER))
trace.set_tracer_provider(_provider)


@pytest.fixture
def spans():
    EXPORTER.clear()
    yield EXPORTER
    EXPORTER.clear()


class FakeModel(GenericFakeChatModel):
    """Scripted chat model. bind_tools is a no-op because the replies are fixed."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> FakeModel:
        return self


def fake_model(*replies: AIMessage) -> FakeModel:
    return FakeModel(messages=iter(replies))


def search_call(query: str, call_id: str = "call_1") -> AIMessage:
    return AIMessage(
        "",
        tool_calls=[{"name": "web_search", "args": {"query": query}, "id": call_id}],
        usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    )


def final(text: str) -> AIMessage:
    return AIMessage(text, usage_metadata={"input_tokens": 20, "output_tokens": 8, "total_tokens": 28})


class FakeTavily:
    def __init__(self, results: list[dict[str, str]], fail_times: int = 0) -> None:
        self.results = results
        self.fail_times = fail_times
        self.queries: list[str] = []

    def search(self, query: str, **kwargs: Any) -> dict[str, Any]:
        self.queries.append(query)
        if self.fail_times:
            self.fail_times -= 1
            raise TimeoutError("Tavily timed out")
        return {"query": query, "results": self.results}


RESULTS = [
    {"url": "https://a.example/report", "title": "Report A", "content": "Revenue grew 20% in 2025."},
    {"url": "https://b.example/news", "title": "News B", "content": "The company hired 1,200 people."},
]
