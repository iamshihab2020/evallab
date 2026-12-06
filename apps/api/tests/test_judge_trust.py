"""The judge against human labels: TPR, TNR, corrected pass rates, the gate."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from src.services.judge_trust import (
    CAUTION_BELOW,
    MIN_LABELS,
    TrustCase,
    assess,
    corrected_rate,
)


def _from_outputs(outputs: Sequence[tuple[int, int | None]]) -> list[TrustCase]:
    """(judge, human) per output, taken two at a time: baseline, then candidate."""
    assert len(outputs) % 2 == 0
    return [
        TrustCase(
            baseline_score=outputs[i][0],
            candidate_score=outputs[i + 1][0],
            baseline_label=outputs[i][1],
            candidate_label=outputs[i + 1][1],
        )
        for i in range(0, len(outputs), 2)
    ]


def _agreeing(cases: int, labelled: int) -> list[TrustCase]:
    """Judge scores alternate pass and fail; the first ``labelled`` outputs
    carry a human label equal to the judge's score."""
    outputs: list[tuple[int, int | None]] = []
    for i in range(cases * 2):
        judge = 5 if i % 2 == 0 else 2
        outputs.append((judge, judge if i < labelled else None))
    return _from_outputs(outputs)


def test_the_worked_check_recovers_the_humans_pass_rate() -> None:
    # gpt-oss-120b in the study: 108 outputs, the human passed 54, the judge 76,
    # and they agreed on 84.
    outputs = [(5, 5)] * 53 + [(3, 5)] + [(2, 2)] * 31 + [(4, 2)] * 23
    trust = assess(_from_outputs(outputs), alpha=0.05)
    assert trust.tpr.value == pytest.approx(53 / 54)
    assert trust.tnr.value == pytest.approx(31 / 54)
    assert (trust.human_pass, trust.human_fail) == (54, 54)
    judge = (trust.baseline_judge_pass_rate + trust.candidate_judge_pass_rate) / 2
    assert judge == pytest.approx(76 / 108)
    assert corrected_rate(76 / 108, 53 / 54, 31 / 54) == pytest.approx(0.5)
    assert trust.gate == "open"


def test_a_perfect_judge_needs_no_correction() -> None:
    trust = assess(_agreeing(cases=40, labelled=80), alpha=0.05)
    assert trust.tpr.value == 1 and trust.tnr.value == 1
    assert trust.baseline_corrected.value == trust.baseline_judge_pass_rate
    assert trust.candidate_corrected.value == trust.candidate_judge_pass_rate
    assert trust.kappa.value == 1


@pytest.mark.parametrize(("tpr", "tnr"), [(0.5, 0.5), (0.6, 0.3)])
def test_a_judge_no_better_than_chance_has_no_estimate(tpr: float, tnr: float) -> None:
    assert corrected_rate(0.7, tpr, tnr) is None


def test_a_chance_judge_withholds_the_verdict() -> None:
    # Of 40 human passes the judge passes 20; of 40 human fails it fails 20.
    outputs = [(5, 5), (2, 5)] * 20 + [(2, 2), (5, 2)] * 20
    trust = assess(_from_outputs(outputs), alpha=0.05)
    assert trust.tpr.value == 0.5 and trust.tnr.value == 0.5
    assert trust.baseline_corrected.value is None
    assert trust.corrected_difference_pp.value is None
    assert trust.gate == "withheld"
    assert any("no better than chance" in r for r in trust.gate_reasons)


def test_an_estimate_outside_zero_to_one_is_clipped() -> None:
    assert corrected_rate(0.1, 0.9, 0.8) == 0.0
    assert corrected_rate(0.99, 0.9, 0.9) == 1.0


def test_no_human_fail_closes_the_gate() -> None:
    outputs = [(5, 5)] * 40
    trust = assess(_from_outputs(outputs), alpha=0.05)
    assert trust.tnr.value is None
    assert trust.baseline_corrected.value is None
    assert trust.gate == "withheld"
    assert any("failed 0 of the labelled outputs" in r for r in trust.gate_reasons)


def test_no_labels_withholds_with_one_reason() -> None:
    trust = assess(_agreeing(cases=30, labelled=0), alpha=0.05)
    assert trust.gate == "withheld"
    assert trust.gate_reasons == ["No human labels on this swap's outputs yet."]
    assert trust.kappa.value is None and trust.undefined_share is None


def test_the_label_count_thresholds() -> None:
    short = assess(_agreeing(cases=40, labelled=MIN_LABELS - 1), alpha=0.05)
    assert short.gate == "withheld"
    assert short.gate_reasons == [
        f"Only {MIN_LABELS - 1} outputs are labelled; at least 30 are needed."
    ]

    enough = assess(_agreeing(cases=40, labelled=MIN_LABELS), alpha=0.05)
    assert enough.gate == "open" and enough.gate_reasons == []
    assert enough.caution is not None

    plenty = assess(_agreeing(cases=40, labelled=CAUTION_BELOW), alpha=0.05)
    assert plenty.gate == "open" and plenty.caution is None


def test_low_agreement_withholds_the_verdict() -> None:
    # The judge beats chance (TPR + TNR > 1), but calls a third of each human
    # class the other way, so kappa's lower end falls under 0.40.
    outputs = ([(5, 5)] * 2 + [(2, 5)]) * 10 + ([(1, 1)] * 2 + [(5, 1)]) * 10
    trust = assess(_from_outputs(outputs), alpha=0.05)
    assert trust.tpr.value == pytest.approx(2 / 3) and trust.tnr.value == pytest.approx(2 / 3)
    assert trust.kappa.low is not None and trust.kappa.low < 0.40
    assert trust.gate == "withheld"
    assert any("Agreement is too low" in r for r in trust.gate_reasons)


def test_the_corrected_difference_keeps_its_sign_and_grows() -> None:
    # The candidate's judge passes 10 points fewer; an imperfect judge means the
    # true drop is larger.
    outputs: list[tuple[int, int | None]] = []
    for i in range(50):
        base = 5 if i < 40 else 2
        cand = 5 if i < 35 else 2
        # Labels: the judge misses one human pass in ten and one fail in five.
        outputs += [(base, base if i % 10 else (2 if base == 5 else 5)), (cand, None)]
    trust = assess(_from_outputs(outputs), alpha=0.05)
    raw = (trust.candidate_judge_pass_rate - trust.baseline_judge_pass_rate) * 100
    corrected = trust.corrected_difference_pp.value
    assert raw == pytest.approx(-10)
    assert corrected is not None and corrected < raw


def test_the_same_cases_give_the_same_intervals() -> None:
    outputs = [(5, 5)] * 53 + [(3, 5)] + [(2, 2)] * 31 + [(4, 2)] * 23
    cases = _from_outputs(outputs)
    assert assess(cases, alpha=0.05) == assess(cases, alpha=0.05)


def test_a_wider_alpha_gives_a_narrower_interval() -> None:
    outputs = [(5, 5)] * 53 + [(3, 5)] + [(2, 2)] * 31 + [(4, 2)] * 23
    wide = assess(_from_outputs(outputs), alpha=0.05).kappa
    narrow = assess(_from_outputs(outputs), alpha=0.20).kappa
    assert wide.low is not None and narrow.low is not None
    assert wide.high is not None and narrow.high is not None
    assert wide.low <= narrow.low and narrow.high <= wide.high
