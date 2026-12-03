import json
from collections import Counter
from pathlib import Path

import pytest

from cited_agent.evals.cases import CaseError, check_unique, load_cases, parse_case
from cited_agent.evals.report import build_report, gate_failures, score, wilson
from cited_agent.verifier import Issue, Verdict

FIXTURES = Path(__file__).parent / "fixtures"
SOURCE = {"id": "S1", "url": "https://a", "title": "A", "content": "Revenue grew 20% in 2025."}


def raw(**overrides):
    case = {
        "id": "c1",
        "set": "regression",
        "origin": "synthetic",
        "question": "How did revenue change?",
        "sources": [SOURCE],
        "answer": "Revenue grew 20% in 2025 [S1].",
        "label": "correct",
        "error_type": "none",
        "agent_label": "correct",
        "notes": "",
    }
    return {**case, **overrides}


def write(tmp_path, *cases):
    path = tmp_path / "cases.jsonl"
    path.write_text("\n".join(json.dumps(c) for c in cases), encoding="utf-8")
    return path


# Loader rejections


def test_rejects_missing_field():
    case = raw()
    del case["answer"]
    with pytest.raises(CaseError, match=r"missing fields \['answer'\]"):
        parse_case(case, "x")


@pytest.mark.parametrize(
    "field, value",
    [("label", "maybe"), ("label", None), ("set", "train"), ("origin", "web"), ("error_type", "typo")],
)
def test_rejects_unknown_choice(field, value):
    with pytest.raises(CaseError, match=field):
        parse_case(raw(**{field: value}), "x")


def test_rejects_label_error_type_conflict():
    with pytest.raises(CaseError, match="conflicts"):
        parse_case(raw(label="incorrect", error_type="none"), "x")


def test_rejects_duplicate_ids(tmp_path):
    with pytest.raises(CaseError, match="Duplicate case id 'c1'"):
        load_cases(write(tmp_path, raw(), raw(question="other")))


# The real eval set

REAL_CASES = Path(__file__).parents[1] / "evals" / "cases.jsonl"


def test_real_cases_composition():
    cases = load_cases(REAL_CASES)
    assert Counter(c.set for c in cases) == {"regression": 12, "held_out": 10}
    assert Counter(c.origin for c in cases) == {"synthetic": 20, "live": 2}
    assert Counter(c.label for c in cases) == {"correct": 10, "incorrect": 12}
    errors = Counter(c.error_type for c in cases if c.label == "incorrect")
    assert set(errors) == {"number", "fake_source", "uncited", "wrong_meaning"}
    assert min(errors.values()) >= 2


def test_real_cases_have_settled_labels():
    """Every case has a second-reviewer label and a recorded human decision, so no label
    rests on model judgment alone."""
    for case in load_cases(REAL_CASES):
        assert case.agent_label is not None, case.id
        assert "human:" in case.notes, f"{case.id}: no human sign-off"


# Set separation


def test_real_cases_keep_sets_separate():
    check_unique(load_cases(REAL_CASES))


def test_planted_cross_set_question_fails(tmp_path):
    with pytest.raises(CaseError, match="Questions in both sets"):
        load_cases(write(tmp_path, raw(), raw(id="c2", set="held_out")))


# Scorer: one hand-built case per outcome


@pytest.mark.parametrize(
    "answer, label, error_type, outcome",
    [
        ("Revenue grew 20% in 2025 [S1].", "correct", "none", "true_accept"),
        ("Revenue grew 35% in 2025 [S1].", "incorrect", "number", "true_reject"),
        ("Revenue fell 20% in 2025 [S1].", "incorrect", "wrong_meaning", "false_accept"),
        ("Revenue grew 20% in 2025.", "correct", "none", "false_reject"),
    ],
)
def test_scorer_outcomes(answer, label, error_type, outcome):
    case = parse_case(raw(answer=answer, label=label, error_type=error_type), "x")
    assert score([case])[0].outcome == outcome


# Report


def test_wilson_interval():
    assert wilson(0, 10) == (0.0, 0.278)
    assert wilson(5, 10) == (0.237, 0.763)
    assert wilson(0, 0) == (0.0, 1.0)


def test_report_matches_fixture():
    report = build_report(score(load_cases(FIXTURES / "report_cases.jsonl")))
    expected = json.loads((FIXTURES / "report_expected.json").read_text(encoding="utf-8"))
    assert report == expected


# Gate


def test_gate_checks_both_regression_rates():
    report = build_report(score(load_cases(FIXTURES / "report_cases.jsonl")))
    # Fixture regression set: false accept 1/2, false reject 0/1.
    assert gate_failures(report, {"false_accept": 0.5, "false_reject": 0.0}) == []
    assert gate_failures(report, {"false_accept": 0.0, "false_reject": 0.0}) == [
        "regression false accept 50% > baseline 0%"
    ]


def test_gate_fails_a_verifier_that_rejects_everything(monkeypatch):
    """Rejecting everything drives false accepts to zero; only the false reject
    gate catches it."""
    monkeypatch.setattr(
        "cited_agent.evals.report.verify", lambda answer, registry: Verdict([Issue("uncited", answer, "x")])
    )
    report = build_report(score(load_cases(REAL_CASES)))
    baseline = json.loads((REAL_CASES.parent / "baseline.json").read_text(encoding="utf-8"))
    failures = gate_failures(report, baseline)
    assert len(failures) == 1 and failures[0].startswith("regression false reject 100%")
