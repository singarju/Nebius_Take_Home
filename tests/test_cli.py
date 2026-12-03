import json
import sys
from datetime import datetime
from pathlib import Path

import pytest
from conftest import RESULTS, FakeTavily, fake_model, final, search_call
from typer.testing import CliRunner

from cited_agent.cli import app
from cited_agent.evals.cases import FIELDS, CaseError, load_cases
from cited_agent.prompts import prompt_version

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


def test_agent_eval_saves_a_versioned_run_and_compares(offline, tmp_path):
    questions = tmp_path / "questions.txt"
    questions.write_text("How did revenue change?\nHow many people were hired?\n")
    runs = tmp_path / "runs"
    args = ["agent-eval", "--questions", str(questions), "--out-dir", str(runs)]

    offline(search_call("q"), final("Revenue grew 20% in 2025 [S1]."))
    result = runner.invoke(app, [*args, "--capture", str(tmp_path / "captured.jsonl")])
    assert result.exit_code == 0, result.output
    [saved] = list(runs.iterdir())
    good = json.loads(saved.read_text())
    assert good["prompt_version"] == prompt_version()
    assert good["summary"]["pass_rate_final"] == 1.0
    assert len((tmp_path / "captured.jsonl").read_text().splitlines()) == 2

    # Same questions, worse answers: the comparison fails the run.
    saved.rename(tmp_path / "good.json")
    offline(search_call("q"), final("Revenue grew 50% [S1]."), final("Still 70% [S1]."))
    result = runner.invoke(app, [*args, "--compare", str(tmp_path / "good.json")])
    assert result.exit_code == 1
    assert "pass_rate_final fell from 100% to 0%" in result.output


def test_agent_eval_refuses_to_compare_different_questions(offline, tmp_path):
    questions = tmp_path / "questions.txt"
    questions.write_text("New question?\n")
    previous = tmp_path / "previous.json"
    previous.write_text(json.dumps({"questions": ["Old question?"], "summary": {}}))
    result = runner.invoke(app, ["agent-eval", "--questions", str(questions), "--compare", str(previous)])
    assert result.exit_code == 1
    assert "different questions" in result.output


def test_repeat_agent_eval_runs_do_not_overwrite(offline, tmp_path, monkeypatch):
    questions = tmp_path / "questions.txt"
    questions.write_text("How did revenue change?\n")
    runs = tmp_path / "runs"
    offline(search_call("q"), final("Revenue grew 20% in 2025 [S1]."))
    for second in (1, 2):
        stamp = datetime(2026, 12, 3, 10, 0, second)
        monkeypatch.setattr(
            "cited_agent.cli.datetime", type("Clock", (), {"now": staticmethod(lambda s=stamp: s)})
        )
        args = ["agent-eval", "--questions", str(questions), "--out-dir", str(runs)]
        assert runner.invoke(app, args).exit_code == 0
    assert len(list(runs.iterdir())) == 2


def test_agent_eval_records_the_time_before_the_questions_run(offline, tmp_path, monkeypatch):
    questions = tmp_path / "questions.txt"
    questions.write_text("How did revenue change?\n")
    runs = tmp_path / "runs"
    offline(search_call("q"), final("Revenue grew 20% in 2025 [S1]."))
    clock = iter([datetime(2026, 12, 3, 10, 0, 0), datetime(2026, 12, 3, 10, 5, 0)])
    monkeypatch.setattr(
        "cited_agent.cli.datetime", type("Clock", (), {"now": staticmethod(lambda: next(clock))})
    )
    args = ["agent-eval", "--questions", str(questions), "--out-dir", str(runs)]
    assert runner.invoke(app, args).exit_code == 0
    [out] = runs.iterdir()
    assert json.loads(out.read_text())["started"] == "2026-12-03T10:00:00"
    assert out.name.startswith("2026-12-03T100000_")


def test_source_url_is_printed_as_text_not_markup(offline, monkeypatch):
    hostile = [{**RESULTS[0], "url": "https://evil.example/a[/bold][red]x[/red]"}]
    monkeypatch.setattr("tavily.TavilyClient", lambda: FakeTavily(hostile))
    offline(search_call("q"), final("Revenue grew 20% in 2025 [S1]."))
    result = runner.invoke(app, ["ask", "q"])
    assert result.exit_code == 0, result.output
    assert "https://evil.example/a[/bold][red]x[/red]" in result.output


def test_trace_creates_its_directory(offline, tmp_path):
    offline(search_call("q"), final("Revenue grew 20% in 2025 [S1]."))
    path = tmp_path / "traces" / "run.jsonl"
    assert runner.invoke(app, ["ask", "q", "--trace", str(path)]).exit_code == 0
    assert path.exists()


def test_gate_refuses_a_regression_set_with_no_incorrect_answers(tmp_path):
    rows = [json.loads(line) for line in (FIXTURES / "report_cases.jsonl").read_text().splitlines()]
    only_correct = [r for r in rows if r["label"] == "correct"]
    for r in only_correct:
        r["set"] = "regression"
    cases = tmp_path / "cases.jsonl"
    cases.write_text("".join(json.dumps(r) + "\n" for r in only_correct))
    result = runner.invoke(app, ["eval", "--cases", str(cases), "--baseline", str(tmp_path / "b.json")])
    assert result.exit_code == 1
    assert "Cannot gate" in result.output and "false accept" in result.output


def test_agent_eval_keeps_finished_questions_when_a_later_one_fails(offline, tmp_path, monkeypatch):
    questions = tmp_path / "questions.txt"
    questions.write_text("First?\nSecond?\n")
    runs = tmp_path / "runs"
    models = iter([fake_model(search_call("q"), final("Revenue grew 20% in 2025 [S1]."))])

    def load(spec):
        try:
            return next(models)
        except StopIteration:
            raise RuntimeError("provider down") from None

    offline()
    monkeypatch.setattr("cited_agent.cli.load_model", load)
    result = runner.invoke(app, ["agent-eval", "--questions", str(questions), "--out-dir", str(runs)])
    assert result.exit_code != 0
    [out] = runs.iterdir()
    saved = json.loads(out.read_text())
    assert saved["complete"] is False
    assert len(saved["records"]) == 1

    compared = runner.invoke(
        app, ["agent-eval", "--questions", str(questions), "--out-dir", str(runs), "--compare", str(out)]
    )
    assert compared.exit_code == 1
    assert "stopped before every question ran" in compared.output


def test_terminal_escapes_in_web_text_are_not_printed(offline, monkeypatch):
    # Found by Greptile: an ESC sequence in a page title could rewrite the screen.
    hostile = [{**RESULTS[0], "title": "Report\x1b[2J\x1b]52;c;ZXZpbA==\x07 A"}]
    monkeypatch.setattr("tavily.TavilyClient", lambda: FakeTavily(hostile))
    offline(search_call("q"), final("Revenue grew 20% in 2025 [S1].\x1bc"))
    result = runner.invoke(app, ["ask", "q"])
    assert result.exit_code == 0, result.output
    assert "\x1b" not in result.output
    assert "Report[2J]52;c;ZXZpbA== A" in result.output


def test_otlp_without_the_extra_exits_with_a_hint(offline, monkeypatch):
    offline(search_call("q"), final("Revenue grew 20% in 2025 [S1]."))
    monkeypatch.setitem(sys.modules, "opentelemetry.exporter.otlp.proto.http.trace_exporter", None)
    result = runner.invoke(app, ["ask", "q", "--otlp"])
    assert result.exit_code == 1
    assert "uv sync --extra otlp" in result.output
