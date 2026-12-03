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


@pytest.mark.parametrize(
    "answer",
    [
        "Most growth came from the U.S. Revenue grew 20% in 2025 [S1].",
        "The firm sells chips, servers, etc. Revenue grew 20% in 2025 [S1].",
        "It was bought by Acme Inc. Revenue grew 20% in 2025 [S1].",
    ],
)
def test_uncited_sentence_cannot_hide_behind_an_abbreviation(answer):
    # Found by an adversarial review: "U.S." used to join the next sentence.
    assert "uncited" in kinds(answer)


def test_initialism_mid_sentence_does_not_split():
    assert split_claims("Revenue in the U.S. rose 20% [S1].") == ["Revenue in the U.S. rose 20% [S1]."]


def test_short_tail_after_citation_is_allowed():
    assert kinds("Revenue grew 20% [S1] in 2025.") == []


@pytest.mark.parametrize(
    "answer",
    [
        "According to its annual report [S1], revenue grew 20% in 2025.",
        "As reported by the company [S1], revenue grew 20% in 2025.",
        "In its 2025 report [S1], the firm said revenue grew 20%.",
    ],
)
def test_citation_in_a_leading_attribution_covers_the_sentence(answer):
    # Found by an adversarial review: the uncited-tail rule rejected these.
    assert kinds(answer) == []


def test_leading_attribution_still_checks_numbers():
    assert kinds("According to its annual report [S1], revenue grew 30% in 2025.") == ["number"]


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


def test_quoted_sentence_after_a_citation_is_its_own_claim():
    assert kinds('Revenue grew 20% in 2025 [S1]. "Profits doubled."') == ["uncited"]


def test_sign_and_leading_decimal_are_part_of_the_number():
    registry = SourceRegistry.from_sources(
        [
            Source(
                "S1", "https://a", "A", "The change was -20% and the rate was .5 points, a 13.6-15.6% range."
            )
        ]
    )

    def check(answer):
        return [i.kind for i in verify(answer, registry).issues]

    assert check("The change was 20% [S1].") == ["number"]
    assert check("The rate was 5 points [S1].") == ["number"]
    assert check("The change was -20% and the rate was 0.5 points [S1].") == []
    assert check("Growth was 13.6-15.6% [S1].") == []  # a range, not a negative number


@pytest.mark.parametrize(
    "answer",
    [
        "In 2025 revenue grew 20% [S1], and the firm will acquire a rival.",
        "Per capita revenue grew 20% [S1], and the firm will acquire a rival.",
    ],
)
def test_opening_phrase_that_is_not_an_attribution_does_not_cover_the_sentence(answer):
    # Found by Greptile: any sentence starting with "In" skipped the uncited-tail rule.
    assert kinds(answer) == ["uncited"]


def test_range_after_a_unit_is_not_a_negative_number():
    # Found by Greptile: "20%-30%" read the upper end as -30.
    registry = SourceRegistry.from_sources(
        [Source("S1", "https://a", "A", "Growth ranged from 20%-30%, or $5-$7 a share.")]
    )
    assert verify("The upper end was 30% [S1], or $7 a share.", registry).accepted
