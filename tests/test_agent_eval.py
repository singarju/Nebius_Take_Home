from cited_agent.evals.agent_eval import AgentRecord, regressions, summarize


def record(passed_first: bool, passed_final: bool, empty: bool = False) -> AgentRecord:
    return AgentRecord("q", passed_first, passed_final, empty, [], 0, 1, 100, 10, 1.0)


def test_summary_rates():
    summary = summarize([record(True, True), record(False, True), record(False, False, empty=True)])
    assert summary["pass_rate_first_try"] == 0.333
    assert summary["pass_rate_final"] == 0.667
    assert summary["empty_answers"] == 1


def test_regressions_flag_lower_pass_rates_and_more_empty_answers():
    before = {"pass_rate_first_try": 0.5, "pass_rate_final": 1.0, "empty_answers": 0}
    same = dict(before)
    worse = {"pass_rate_first_try": 0.5, "pass_rate_final": 0.5, "empty_answers": 1}
    assert regressions(same, before) == []
    assert regressions(worse, before) == [
        "pass_rate_final fell from 100% to 50%",
        "empty answers rose from 0 to 1",
    ]
