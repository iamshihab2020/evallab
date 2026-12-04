import random
from uuid import UUID, uuid4

import pytest

from src.services.pricing import estimate_cost
from src.services.study import (
    HUMAN,
    CallUsage,
    Rater,
    ScoredOutput,
    analyse_study,
    kappa_difference,
    pair_agreement,
)

BIG = "openai/gpt-oss-120b"
SMALL = "openai/gpt-oss-20b"
RATERS = [
    Rater(BIG, "gpt-oss-120b", "judge", BIG),
    Rater(SMALL, "gpt-oss-20b", "judge", SMALL),
    Rater(HUMAN, "Human", "human"),
]

TEST_SET = uuid4()
AGENT_A = uuid4()
AGENT_B = uuid4()


def _out(
    agent: UUID, case: UUID, big: int | None, small: int | None, human: int | None = None
) -> ScoredOutput:
    return ScoredOutput(TEST_SET, agent, case, {BIG: big, SMALL: small, HUMAN: human})


def test_identical_raters_agree_perfectly() -> None:
    outputs = [_out(AGENT_A, uuid4(), s, s) for s in (1, 2, 3, 4, 5)]
    pair = pair_agreement(BIG, SMALL, outputs)
    assert pair.n == 5
    assert pair.weighted_kappa == pytest.approx(1.0)
    assert pair.exact_agreement == 1.0
    assert pair.pass_agreement == 1.0
    assert pair.mean_difference == 0


def test_agreement_skips_outputs_a_rater_did_not_score() -> None:
    outputs = [
        _out(AGENT_A, uuid4(), 5, 4),
        _out(AGENT_A, uuid4(), 3, None),  # re-judge errored on this one
        _out(AGENT_A, uuid4(), None, 2),
    ]
    pair = pair_agreement(BIG, SMALL, outputs)
    assert pair.n == 1
    # 5 vs 4: different score, same pass/fail side, big judge one point higher.
    assert pair.exact_agreement == 0.0
    assert pair.pass_agreement == 1.0
    assert pair.mean_difference == 1


def test_no_shared_outputs_gives_empty_agreement() -> None:
    pair = pair_agreement(BIG, HUMAN, [_out(AGENT_A, uuid4(), 5, 5)])
    assert pair.n == 0
    assert pair.weighted_kappa is None
    assert pair.exact_agreement is None


def test_interval_only_from_ten_shared_outputs() -> None:
    nine = [_out(AGENT_A, uuid4(), s, s) for s in (1, 2, 3, 4, 5, 1, 2, 3, 4)]
    assert pair_agreement(BIG, SMALL, nine).ci_low is None
    ten = [*nine, _out(AGENT_A, uuid4(), 5, 4)]
    pair = pair_agreement(BIG, SMALL, ten)
    assert pair.ci_low is not None and pair.ci_high is not None
    assert pair.ci_low <= pair.weighted_kappa <= pair.ci_high  # type: ignore[operator]


def test_rater_summary_reports_scores_latency_and_cost() -> None:
    outputs = [_out(AGENT_A, uuid4(), s, None) for s in (5, 4, 2)]
    usage = {
        BIG: [CallUsage(800, 1000, 200), CallUsage(1200, 1000, 200), CallUsage(1000, 1000, 200)]
    }
    big = analyse_study(outputs, RATERS, usage).raters[0]
    assert big.scored == 3
    assert big.mean_score == pytest.approx(11 / 3)
    assert big.pass_rate == pytest.approx(2 / 3)
    assert big.median_latency_ms == 1000
    assert big.cost_per_100_usd == pytest.approx(estimate_cost(BIG, 1000, 200) * 100)


def test_agreement_lists_every_rater_pair_in_order() -> None:
    results = analyse_study([_out(AGENT_A, uuid4(), 5, 5, 5)], RATERS)
    assert [(p.rater_a, p.rater_b) for p in results.agreement] == [
        (BIG, SMALL),
        (BIG, HUMAN),
        (SMALL, HUMAN),
    ]


def test_judges_disagree_on_the_winner() -> None:
    cases = [uuid4() for _ in range(4)]
    outputs = [
        # The big judge passes A everywhere and B nowhere; the small judge the reverse.
        *(_out(AGENT_A, c, 5, 2) for c in cases),
        *(_out(AGENT_B, c, 2, 5) for c in cases),
    ]
    verdict = analyse_study(outputs, RATERS).verdicts[0]
    big, small, human = verdict.by_rater
    assert verdict.agent_ids == [AGENT_A, AGENT_B]
    assert big.winner == AGENT_A and small.winner == AGENT_B
    assert verdict.judges_agree is False
    # 4 of 4 flips go one way: two-sided exact p = 2 / 16.
    assert big.p_value == pytest.approx(0.125)
    assert human.paired_cases == 0 and human.winner is None


def test_verdict_counts_only_cases_scored_for_every_agent() -> None:
    c1, c2, c3 = uuid4(), uuid4(), uuid4()
    outputs = [
        _out(AGENT_A, c1, 5, 5, human=5),
        _out(AGENT_A, c2, 5, 5, human=1),
        _out(AGENT_A, c3, 5, 5, human=None),
        _out(AGENT_B, c1, 2, 2, human=2),
        _out(AGENT_B, c2, 2, 2, human=None),  # the human skipped this one
        _out(AGENT_B, c3, 2, 2, human=4),
    ]
    human = analyse_study(outputs, RATERS).verdicts[0].by_rater[2]
    # Only c1 was scored by the human for both agents.
    assert human.paired_cases == 1
    assert [a.pass_rate for a in human.agents] == [1.0, 0.0]
    assert human.winner == AGENT_A


def test_equal_pass_rates_are_a_tie() -> None:
    c = uuid4()
    outputs = [_out(AGENT_A, c, 4, 4), _out(AGENT_B, c, 5, 4)]
    verdict = analyse_study(outputs, RATERS).verdicts[0]
    big, small, _ = verdict.by_rater
    assert big.winner is None and small.winner is None
    assert verdict.judges_agree is True  # both judges call it a tie


def test_judges_agree_needs_two_judges_with_cases() -> None:
    c = uuid4()
    outputs = [_out(AGENT_A, c, 5, None), _out(AGENT_B, c, 2, None)]
    assert analyse_study(outputs, RATERS).verdicts[0].judges_agree is None


def test_a_repeat_judge_does_not_vote_on_whether_judges_agree() -> None:
    repeat = Rater(f"{BIG} (repeat)", "gpt-oss-120b (repeat)", "judge", BIG)
    raters = [RATERS[0], RATERS[1], repeat, RATERS[2]]
    outputs = []
    for c in (uuid4() for _ in range(4)):
        # Both judges pass A and fail B; the big judge's repeat says the reverse.
        outputs.append(ScoredOutput(TEST_SET, AGENT_A, c, {BIG: 5, SMALL: 5, repeat.key: 2}))
        outputs.append(ScoredOutput(TEST_SET, AGENT_B, c, {BIG: 2, SMALL: 2, repeat.key: 5}))
    assert analyse_study(outputs, raters).verdicts[0].judges_agree is True


def test_off_scale_scores_are_left_out() -> None:
    outputs = [_out(AGENT_A, uuid4(), s, s, s) for s in (1, 2, 3, 4, 5)]
    outputs.append(_out(AGENT_A, uuid4(), 0, 5, 9))
    pair = pair_agreement(BIG, SMALL, outputs)
    assert pair.n == 5 and pair.weighted_kappa == pytest.approx(1.0)


def test_identical_judges_are_equivalent_against_the_human() -> None:
    scores = (1, 2, 3, 4, 5, 1, 2, 3, 4, 5, 2, 4)
    humans = (1, 3, 3, 5, 5, 2, 2, 4, 4, 5, 1, 4)
    outputs = [_out(AGENT_A, uuid4(), s, s, h) for s, h in zip(scores, humans, strict=True)]
    diff = kappa_difference(outputs, BIG, SMALL, HUMAN)
    assert diff.n == 12
    assert diff.difference == 0
    assert (diff.ci_low, diff.ci_high) == (0, 0)
    assert diff.reading == "equivalent"


def test_a_judge_that_matches_the_human_is_closer() -> None:
    humans = (1, 2, 3, 4, 5) * 3
    # The big judge copies the human; the small judge's scores run backwards.
    outputs = [_out(AGENT_A, uuid4(), h, 6 - h, h) for h in humans]
    diff = kappa_difference(outputs, BIG, SMALL, HUMAN)
    assert diff.difference == pytest.approx(2.0)
    assert diff.ci_low is not None and diff.ci_low > 0
    assert diff.reading == "a_higher"
    flipped = kappa_difference(outputs, SMALL, BIG, HUMAN)
    assert flipped.reading == "b_higher"


def test_flipping_the_pair_negates_the_interval_exactly() -> None:
    # H1 is stored as (large, small) and read as small - large, so the flip must
    # not move the bounds, even in the third decimal.
    rng = random.Random(1)
    outputs = []
    for _ in range(40):
        human = rng.randint(1, 5)
        big = min(5, max(1, human + rng.choice((-1, 0, 0, 1))))
        small = min(5, max(1, human + rng.choice((-2, -1, 0, 1, 2))))
        outputs.append(_out(AGENT_A, uuid4(), big, small, human))
    forward = kappa_difference(outputs, BIG, SMALL, HUMAN)
    backward = kappa_difference(outputs, SMALL, BIG, HUMAN)
    assert forward.ci_low is not None and forward.ci_high is not None
    assert backward.difference == pytest.approx(-forward.difference)
    assert backward.ci_low == pytest.approx(-forward.ci_high)
    assert backward.ci_high == pytest.approx(-forward.ci_low)


def test_kappa_difference_needs_ten_outputs_for_an_interval() -> None:
    outputs = [_out(AGENT_A, uuid4(), s, s, s) for s in (1, 2, 3, 4, 5)]
    diff = kappa_difference(outputs, BIG, SMALL, HUMAN)
    assert diff.n == 5
    assert diff.ci_low is None and diff.reading is None


def test_kappa_differences_compare_judge_pairs_against_each_reference() -> None:
    repeat = Rater(f"{BIG} (repeat)", "gpt-oss-120b (repeat)", "judge", BIG)
    raters = [RATERS[0], RATERS[1], repeat, RATERS[2]]
    results = analyse_study([_out(AGENT_A, uuid4(), 5, 5, 5)], raters)
    assert [(d.rater_a, d.rater_b, d.reference) for d in results.kappa_differences] == [
        (BIG, SMALL, HUMAN),
        (BIG, repeat.key, HUMAN),
        (SMALL, repeat.key, HUMAN),
        (SMALL, repeat.key, BIG),
    ]
