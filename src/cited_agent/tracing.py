"""OpenTelemetry spans named and attributed per the GenAI semantic conventions.

Spans carry counts, IDs, and verdicts, never prompts, answers, or keys, so a
trace can be shared for debugging without leaking content.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, TextIO

from langchain.agents.middleware import AgentMiddleware
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor

tracer = trace.get_tracer("cited_agent")


def model_name(model: Any) -> str:
    return getattr(model, "model_name", None) or getattr(model, "model", None) or type(model).__name__


def provider_name(model: Any) -> str:
    """Provider from the LangChain integration package, e.g. langchain_nebius -> nebius."""
    return type(model).__module__.split(".")[0].removeprefix("langchain_")


class TracingMiddleware(AgentMiddleware):
    """Emits one span per model call and per tool call, and totals usage for the run."""

    def __init__(self) -> None:
        super().__init__()
        self.input_tokens = 0
        self.output_tokens = 0
        self.tool_calls = 0

    def wrap_model_call(self, request, handler):
        name = model_name(request.model)
        with tracer.start_as_current_span(f"chat {name}") as span:
            span.set_attribute("gen_ai.operation.name", "chat")
            span.set_attribute("gen_ai.request.model", name)
            span.set_attribute("gen_ai.provider.name", provider_name(request.model))
            response = handler(request)
            messages = getattr(response, "result", None) or [response]
            usage = getattr(messages[-1], "usage_metadata", None) or {}
            input_tokens = usage.get("input_tokens", 0)
            output_tokens = usage.get("output_tokens", 0)
            span.set_attribute("gen_ai.usage.input_tokens", input_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", output_tokens)
            self.input_tokens += input_tokens
            self.output_tokens += output_tokens
            return response

    def wrap_tool_call(self, request, handler):
        name = request.tool_call["name"]
        with tracer.start_as_current_span(f"execute_tool {name}") as span:
            span.set_attribute("gen_ai.operation.name", "execute_tool")
            span.set_attribute("gen_ai.tool.name", name)
            span.set_attribute("gen_ai.tool.call.id", request.tool_call.get("id") or "")
            self.tool_calls += 1
            result = handler(request)
            if getattr(result, "status", None) == "error":
                span.set_status(trace.StatusCode.ERROR)
            return result


def export_to_file(path: Path) -> TextIO:
    """Write finished spans as JSON lines. Returns the file so the caller can close it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = path.open("a", encoding="utf-8")
    provider = TracerProvider(resource=Resource.create({"service.name": "cited-agent"}))
    provider.add_span_processor(
        SimpleSpanProcessor(
            ConsoleSpanExporter(out=out, formatter=lambda span: span.to_json(indent=None) + "\n")
        )
    )
    trace.set_tracer_provider(provider)
    return out
