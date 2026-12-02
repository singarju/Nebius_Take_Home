from cited_agent.registry import Source, SourceRegistry
from cited_agent.verifier import split_claims, verify

REGISTRY = SourceRegistry.from_sources(
    [
        Source("S1", "https://a", "A", "Revenue grew 20% in 2025 to $1,500 million."),
        Source("S2", "https://b", "B", "The firm hired 1,200 people."),
    ]
)


def kinds(answer: str) -> list[str]:
    return [i.kind for i in verify(answer, REGISTRY).issues]


def test_accepts_fully_cited_answer():
    assert verify("Revenue grew 20% in 2025 [S1]. It hired 1,200 people [S2].", REGISTRY).accepted


def test_citation_after_full_stop_attaches_to_sentence():
    assert split_claims("Revenue grew 20%. [S1] It hired staff. [S2]") == [
        "Revenue grew 20%. [S1]",
        "It hired staff. [S2]",
    ]


def test_headings_and_bullets():
    assert split_claims("# Summary\n\n- Revenue grew [S1].") == ["Revenue grew [S1]."]


def test_empty_answer_is_rejected():
    # A live reasoning model once spent its whole budget thinking and returned "".
    assert kinds("") == ["empty"]
    assert kinds("## Summary\n\n") == ["empty"]


def test_uncited_claim():
    assert kinds("Revenue grew 20% [S1]. Profits doubled.") == ["uncited"]


def test_unknown_source_id():
    assert kinds("Revenue grew 20% [S9].") == ["fake_source"]


def test_number_must_appear_in_a_cited_source():
    assert kinds("Revenue grew 25% [S1].") == ["number"]
    # 1,200 is in S2, not S1: citing the wrong source fails too.
    assert kinds("The firm hired 1,200 people [S1].") == ["number"]
    assert kinds("The firm hired 1200 people [S1, S2].") == []


def test_wrong_meaning_is_a_known_gap():
    # Reversed claim with matching numbers and a valid citation passes.
    assert verify("Revenue fell 20% in 2025 [S1].", REGISTRY).accepted
