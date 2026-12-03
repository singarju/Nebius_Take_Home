import json
from pathlib import Path

import pytest
from conftest import RESULTS, FakeTavily, fake_model, final, search_call
from typer.testing import CliRunner

from cited_agent.cli import app
from cited_agent.evals.cases import FIELDS, CaseError, load_cases

FIXTURES = Path(__file__).parent / "fixtures"
runner = CliRunner()


@pytest.fixture
def offline(monkeypatch):
    """Run `ask` against a scripted model and a fake Tavily client."""
    monkeypatch.setenv("TAVILY_API_KEY", "test")
    monkeypatch.setenv("NEBIUS_API_KEY", "test")
    monkeypatch.setattr("tavily.TavilyClient", lambda: FakeTavily(RESULTS))

    def use(*replies):
        monkeypatch.setattr("cited_agent.cli.load_model", lambda spec: fake_model(*replies))

    return use


def test_ask_prints_answer_sources_and_check(offline):
    offline(search_call("revenue"), final("Revenue grew 20% in 2025 [S1]."))
    result = runner.invoke(app, ["ask", "How", "did", "revenue", "change?"])
    assert result.exit_code == 0, result.output
    assert "Revenue grew 20% in 2025 [S1]." in result.output
    assert "[S1] Report A" in result.output
    assert "Passed" in result.output


def test_ask_exits_2_when_check_fails(offline):
    offline(search_call("q"), final("Revenue grew 50% [S1]."), final("Still 70% [S1]."))
    result = runner.invoke(app, ["ask", "q"])
    assert result.exit_code == 2
    assert "Failed" in result.output and "[number]" in result.output


def test_ask_requires_keys(monkeypatch):
    monkeypatch.setattr("cited_agent.cli.load_dotenv", lambda: None)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    result = runner.invoke(app, ["ask", "q"])
    assert result.exit_code == 1
    assert "Missing TAVILY_API_KEY" in result.output


def test_capture_writes_unlabeled_live_case(offline, tmp_path):
    offline(search_call("revenue"), final("Revenue grew 20% in 2025 [S1]."))
    path = tmp_path / "captured.jsonl"
    result = runner.invoke(app, ["ask", "q", "--capture", str(path)])
    assert result.exit_code == 0, result.output

    case = json.loads(path.read_text(encoding="utf-8"))
    assert list(case) == FIELDS
    assert (case["origin"], case["set"], case["label"]) == ("live", "held_out", None)
    assert case["sources"][0] == {
        "id": "S1",
        "url": "https://a.example/report",
        "title": "Report A",
        "content": "Revenue grew 20% in 2025.",
    }
    # Unlabeled captures cannot enter the eval until a human labels them.
    with pytest.raises(CaseError, match="label"):
        load_cases(path)


def test_capture_survives_a_display_error(offline, tmp_path, monkeypatch):
    offline(search_call("revenue"), final("Revenue grew 20% in 2025 [S1]."))

    def broken_print(result):
        raise UnicodeEncodeError("charmap", " ", 0, 1, "undefined")

    monkeypatch.setattr("cited_agent.cli.print_result", broken_print)
    path = tmp_path / "captured.jsonl"
    runner.invoke(app, ["ask", "q", "--capture", str(path)])
    assert path.exists()


def eval_args(baseline):
    return ["eval", "--cases", str(FIXTURES / "report_cases.jsonl"), "--baseline", str(baseline)]


def test_eval_passes_gate(tmp_path):
    baseline = tmp_path / "baseline.json"
    baseline.write_text('{"false_accept": 0.5, "false_reject": 0.0}')
    result = runner.invoke(app, eval_args(baseline))
    assert result.exit_code == 0, result.output
    assert "Misjudged cases (2)" in result.output
    assert "Gate passed" in result.output


def test_eval_fails_gate_when_false_accepts_rise(tmp_path):
    baseline = tmp_path / "baseline.json"
    baseline.write_text('{"false_accept": 0.0, "false_reject": 0.0}')
    result = runner.invoke(app, eval_args(baseline))
    assert result.exit_code == 1
    assert "Gate failed" in result.output


def test_eval_needs_a_baseline(tmp_path):
    result = runner.invoke(app, eval_args(tmp_path / "missing.json"))
    assert result.exit_code == 1
    assert "No baseline" in result.output


def test_eval_writes_baseline(tmp_path):
    baseline = tmp_path / "baseline.json"
    assert runner.invoke(app, [*eval_args(baseline), "--write-baseline"]).exit_code == 0
    assert json.loads(baseline.read_text()) == {"false_accept": 0.5, "false_reject": 0.0}


def test_write_baseline_refuses_to_raise_a_rate_without_force(tmp_path):
    baseline = tmp_path / "baseline.json"
    baseline.write_text('{"false_accept": 0.0, "false_reject": 0.0}')
    result = runner.invoke(app, [*eval_args(baseline), "--write-baseline"])
    assert result.exit_code == 1
    assert "Refusing to raise baseline for false_accept" in result.output
    assert json.loads(baseline.read_text())["false_accept"] == 0.0

    assert runner.invoke(app, [*eval_args(baseline), "--write-baseline", "--force"]).exit_code == 0
    assert json.loads(baseline.read_text())["false_accept"] == 0.5
