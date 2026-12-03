"""Agent loop: search, answer, verify citations, repair once if the check fails."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware, ToolRetryMiddleware
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage

from cited_agent.prompts import repair_prompt, system_prompt
from cited_agent.registry import Source, SourceRegistry
from cited_agent.tools import SEARCH_TOOL_NAME, SearchClient, make_search_tool
from cited_agent.tracing import TracingMiddleware, model_name, provider_name, tracer
from cited_agent.verifier import Verdict, verify

if TYPE_CHECKING:
    from langgraph.graph.state import CompiledStateGraph

DEFAULT_MODEL = "nebius:nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B"
DEFAULT_MAX_SEARCHES = 4
SEARCH_RETRIES = 2
SEARCH_RETRY_DELAY_SECONDS = 1.0


@dataclass(frozen=True)
class RunResult:
    question: str
    answer: str
    sources: list[Source]
    verdict: Verdict
    repair_passes: int
    search_count: int
    input_tokens: int
    output_tokens: int


def load_model(spec: str) -> BaseChatModel:
    """Build a chat model from "provider:model". Nebius needs its own class because
    init_chat_model does not know it; every other provider goes through LangChain."""
    provider, sep, name = spec.partition(":")
    if not sep:
        raise ValueError(f"Model must look like 'provider:model', got {spec!r}")
    if provider == "nebius":
        from langchain_nebius import ChatNebius

        # Hidden reasoning spent the whole output budget in a live run and left
        # the answer empty. The verifier and repair pass catch errors instead.
        return ChatNebius(model=name, extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    return init_chat_model(name, model_provider=provider)


def answer_text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")


def run(
    question: str,
    model: BaseChatModel,
    search_client: SearchClient,
    max_searches: int = DEFAULT_MAX_SEARCHES,
    max_repairs: int = 1,
    today: date | None = None,
) -> RunResult:
    """Answer a question with cited sources. Both loops are bounded: at most
    max_searches searches per pass and max_repairs repair passes."""
    registry = SourceRegistry()
    tracing = TracingMiddleware()
    agent = _build_agent(model, search_client, registry, tracing, max_searches, today or date.today())

    with tracer.start_as_current_span("invoke_agent cited_agent") as span:
        span.set_attribute("gen_ai.operation.name", "invoke_agent")
        span.set_attribute("gen_ai.agent.name", "cited_agent")
        span.set_attribute("gen_ai.request.model", model_name(model))
        span.set_attribute("gen_ai.provider.name", provider_name(model))

        messages, answer, verdict = _answer_and_verify(agent, [HumanMessage(question)], registry)
        repair_passes = 0
        while not verdict.accepted and repair_passes < max_repairs:
            repair_passes += 1
            repair_request = HumanMessage(repair_prompt(verdict.issues))
            messages, answer, verdict = _answer_and_verify(agent, [*messages, repair_request], registry)

        span.set_attribute("cited_agent.search_count", tracing.tool_calls)
        span.set_attribute("cited_agent.repair_passes", repair_passes)
        span.set_attribute("cited_agent.accepted", verdict.accepted)
        span.set_attribute("gen_ai.usage.input_tokens", tracing.input_tokens)
        span.set_attribute("gen_ai.usage.output_tokens", tracing.output_tokens)

    return RunResult(
        question=question,
        answer=answer,
        sources=registry.all(),
        verdict=verdict,
        repair_passes=repair_passes,
        search_count=tracing.tool_calls,
        input_tokens=tracing.input_tokens,
        output_tokens=tracing.output_tokens,
    )


def _build_agent(
    model: BaseChatModel,
    search_client: SearchClient,
    registry: SourceRegistry,
    tracing: TracingMiddleware,
    max_searches: int,
    today: date,
) -> CompiledStateGraph:
    return create_agent(
        model=model,
        tools=[make_search_tool(search_client, registry)],
        system_prompt=system_prompt(today),
        middleware=[
            tracing,
            ToolRetryMiddleware(max_retries=SEARCH_RETRIES, initial_delay=SEARCH_RETRY_DELAY_SECONDS),
            ToolCallLimitMiddleware(tool_name=SEARCH_TOOL_NAME, run_limit=max_searches),
        ],
    )


def _answer_and_verify(
    agent: CompiledStateGraph, messages: list[BaseMessage], registry: SourceRegistry
) -> tuple[list[BaseMessage], str, Verdict]:
    """Run the agent on the conversation so far, then check its final answer."""
    messages = agent.invoke({"messages": messages})["messages"]
    answer = answer_text(messages[-1])
    return messages, answer, _verify(answer, registry)


def _verify(answer: str, registry: SourceRegistry) -> Verdict:
    with tracer.start_as_current_span("verify_citations") as span:
        verdict = verify(answer, registry)
        span.set_attribute("cited_agent.accepted", verdict.accepted)
        span.set_attribute("cited_agent.issue_kinds", sorted({i.kind for i in verdict.issues}))
        return verdict
