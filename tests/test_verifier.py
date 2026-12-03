import pytest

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


@pytest.mark.parametrize(
    "answer",
    [
        "Revenue grew 20% in 2025【S1】.",
        "Revenue grew 20% in 2025【S1†L2】.",
        "It hired 1,200 people【S1,S2】.",
    ],
)
def test_fullwidth_citations_are_read_as_ids(answer):
    # Seen in 3 of 3 live runs where the model drifted from [S1].
    assert verify(answer, REGISTRY).accepted


def test_fullwidth_citations_are_still_checked():
    assert kinds("Revenue grew 20%【S9】.") == ["fake_source"]
    assert kinds("Revenue grew 25%【S1†L2】.") == ["number"]


def test_uncited_claim():
    assert kinds("Revenue grew 20% [S1]. Profits doubled.") == ["uncited"]


def test_unknown_source_id():
    assert kinds("Revenue grew 20% [S9].") == ["fake_source"]


def test_number_must_appear_in_a_cited_source():
    assert kinds("Revenue grew 25% [S1].") == ["number"]
    # 1,200 is in S2, not S1: citing the wrong source fails too.
    assert kinds("The firm hired 1,200 people [S1].") == ["number"]
    assert kinds("The firm hired 1200 people [S1, S2].") == []


@pytest.mark.parametrize(
    "answer",
    [
        "Revenue grew 20% [S1]. then the firm bought a rival.",
        "Revenue grew 20% [S1]. (The firm plans to buy a rival.)",
        "Revenue grew 20% [S1], and the firm will acquire a rival.",
    ],
)
def test_uncited_text_cannot_hide_in_sentence_splitting(answer):
    # Each of these passed before an adversarial review found them.
    assert "uncited" in kinds(answer)


def test_abbreviations_do_not_split_sentences():
    assert split_claims("About 45% of U.S. adults use it [S2]. E.g. teens do [S2].") == [
        "About 45% of U.S. adults use it [S2].",
        "E.g. teens do [S2].",
    ]


def test_short_tail_after_citation_is_allowed():
    assert kinds("Revenue grew 20% [S1] in 2025.") == []


# Known gaps: the number check only asks whether each number appears somewhere in
# a cited source. These pass but are wrong. They are pinned here so a fix shows up
# as a test change, and they are listed in the README.


@pytest.mark.parametrize(
    "answer, what_is_wrong",
    [
        ("Revenue grew by $20 million [S1].", "unit changed: the source says 20%"),
        ("Revenue grew 2025% in 20 [S1].", "numbers swapped between quantities"),
        ("Revenue grew twenty-five percent [S1].", "numbers written as words are not checked"),
        ("The firm has 1,500 offices [S1].", "number matched by coincidence in an unrelated phrase"),
    ],
)
def test_known_gap_number_check_ignores_what_the_number_measures(answer, what_is_wrong):
    assert verify(answer, REGISTRY).accepted, what_is_wrong


def test_wrong_meaning_is_a_known_gap():
    # Reversed claim with matching numbers and a valid citation passes.
    assert verify("Revenue fell 20% in 2025 [S1].", REGISTRY).accepted
