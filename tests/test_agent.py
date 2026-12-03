from datetime import date

import pytest
from conftest import RESULTS, FakeTavily, fake_model, final, search_call

from cited_agent.agent import load_model, run
from cited_agent.registry import SourceRegistry
from cited_agent.tools import make_search_tool
from cited_agent.tracing import provider_name


def test_search_tool_registers_results_and_returns_ids():
    registry = SourceRegistry()
    output = make_search_tool(FakeTavily(RESULTS), registry).invoke({"query": "q"})
    assert output.startswith("[S1] Report A\nhttps://a.example/report\nRevenue grew 20% in 2025.")
    assert "[S2] News B" in output
    assert [s.id for s in registry.all()] == ["S1", "S2"]


def test_search_tool_passes_time_range_only_when_set():
    tavily = FakeTavily(RESULTS)
    search = make_search_tool(tavily, SourceRegistry())
    search.invoke({"query": "q"})
    search.invoke({"query": "q", "time_range": "year"})
    assert "time_range" not in tavily.kwargs[0]
    assert tavily.kwargs[1]["time_range"] == "year"


def test_system_prompt_states_today():
    model = fake_model(search_call("q"), final("Revenue grew 20% in 2025 [S1]."))
    run("q", model, FakeTavily(RESULTS), today=date(2026, 12, 2))
    first_call = model.seen[0]
    assert first_call[0].type == "system"
    assert "Today is 2026-12-02." in first_call[0].content


def test_search_tool_reports_empty_results():
    assert "No results" in make_search_tool(FakeTavily([]), SourceRegistry()).invoke({"query": "q"})


def test_cited_answer_is_accepted_without_repair(spans):
    model = fake_model(search_call("revenue"), final("Revenue grew 20% in 2025 [S1]."))
    result = run("How did revenue change?", model, FakeTavily(RESULTS))

    assert result.verdict.accepted
    assert result.repair_passes == 0
    assert result.search_count == 1
    assert (result.input_tokens, result.output_tokens) == (30, 13)
    assert [s.id for s in result.sources] == ["S1", "S2"]


def test_bad_answer_triggers_exactly_one_repair():
    model = fake_model(
        search_call("revenue"),
        final("Revenue grew 50% [S1]."),
        final("Revenue grew 20% in 2025 [S1]."),
    )
    result = run("q", model, FakeTavily(RESULTS))
    assert result.repair_passes == 1
    assert result.verdict.accepted


def test_repair_prompt_lists_issues_and_the_citation_format():
    model = fake_model(search_call("q"), final("Revenue grew 50% [S1]."), final("x [S1]."))
    run("q", model, FakeTavily(RESULTS))
    repair_message = model.seen[-1][-1].content
    assert "[number]" in repair_message
    assert "exactly like [S1]" in repair_message


def test_repair_stops_after_limit():
    model = fake_model(search_call("q"), final("Wrong 50% [S1]."), final("Still wrong 70% [S1]."))
    result = run("q", model, FakeTavily(RESULTS), max_repairs=1)
    assert result.repair_passes == 1
    assert not result.verdict.accepted
    assert result.verdict.issues[0].kind == "number"


def test_search_count_is_bounded():
    model = fake_model(
        search_call("a", "c1"),
        search_call("b", "c2"),
        search_call("c", "c3"),
        final("Revenue grew 20% in 2025 [S1]."),
    )
    tavily = FakeTavily(RESULTS)
    run("q", model, tavily, max_searches=2)
    assert len(tavily.queries) == 2


def test_tool_failure_is_retried(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    tavily = FakeTavily(RESULTS, fail_times=1)
    model = fake_model(search_call("q"), final("Revenue grew 20% in 2025 [S1]."))
    assert run("q", model, tavily).verdict.accepted
    assert len(tavily.queries) == 2


def test_spans_follow_genai_conventions(spans):
    model = fake_model(search_call("revenue"), final("Revenue grew 20% in 2025 [S1]."))
    run("q", model, FakeTavily(RESULTS))

    finished = spans.get_finished_spans()
    assert [s.name for s in finished] == [
        "chat FakeModel",
        "execute_tool web_search",
        "chat FakeModel",
        "verify_citations",
        "invoke_agent cited_agent",
    ]
    chat_tokens = [s.attributes["gen_ai.usage.output_tokens"] for s in finished if s.name.startswith("chat")]
    assert chat_tokens == [5, 8]
    tool = finished[1].attributes
    assert (tool["gen_ai.operation.name"], tool["gen_ai.tool.name"]) == ("execute_tool", "web_search")
    root = finished[-1].attributes
    assert root["gen_ai.operation.name"] == "invoke_agent"
    assert root["gen_ai.provider.name"] == "conftest"  # the fake model's module
    assert root["cited_agent.search_count"] == 1
    assert root["gen_ai.usage.input_tokens"] == 30
    assert root["cited_agent.accepted"] is True
    # Every child span belongs to the run's trace.
    assert {s.context.trace_id for s in finished} == {finished[-1].context.trace_id}


def test_spans_carry_no_content(spans):
    model = fake_model(search_call("secret query"), final("Revenue grew 20% in 2025 [S1]."))
    run("secret question", model, FakeTavily(RESULTS))
    for span in spans.get_finished_spans():
        for value in span.attributes.values():
            assert "secret" not in str(value)
            assert "Revenue" not in str(value)


def test_empty_answer_triggers_repair():
    model = fake_model(search_call("q"), final(""), final("Revenue grew 20% in 2025 [S1]."))
    result = run("q", model, FakeTavily(RESULTS))
    assert result.repair_passes == 1
    assert result.verdict.accepted


def test_nebius_model_has_reasoning_off_and_provider_name(monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "test")
    model = load_model("nebius:org/model")
    assert model.model_name == "org/model"
    assert model.extra_body == {"chat_template_kwargs": {"enable_thinking": False}}
    assert provider_name(model) == "nebius"


def test_load_model_requires_provider():
    with pytest.raises(ValueError, match="provider:model"):
        load_model("gpt-4o")


def test_export_otlp_flushes_spans_to_the_exporter():
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from cited_agent.tracing import export_otlp

    memory = InMemorySpanExporter()
    provider = export_otlp(memory)
    with provider.get_tracer("t").start_as_current_span("x"):
        pass
    provider.shutdown()
    assert [s.name for s in memory.get_finished_spans()] == ["x"]
