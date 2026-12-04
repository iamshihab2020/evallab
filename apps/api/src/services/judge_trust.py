"""How far a swap's judge can be trusted, from human labels on its own outputs.

A swap's verdict rests on the judge's pass/fail calls. Where a human has also
scored some of the same outputs, this module measures the judge against the
human and corrects each side's pass rate for the judge's errors.

Method
------
Pass is a score of PASS_SCORE or more, for judge and human alike. Over the
labelled outputs of both sides, pooled:

- TPR = judge pass and human pass / human pass
- TNR = judge fail and human fail / human fail

With q a side's judge pass rate over the swap's paired cases, the corrected
pass rate (Rogan and Gladen, *American Journal of Epidemiology*, 1978) is

    p = (q + TNR - 1) / (TPR + TNR - 1), clipped to [0, 1].

When TPR + TNR <= 1 the judge does no better than a coin: the denominator is
zero or negative and there is no estimate. Agreement is also reported as the
quadratic-weighted kappa over the 1-5 scores (services/calibration.py).

Uncertainty: one percentile bootstrap over the paired cases. A case carries
both outputs, both judge scores and any human labels, so each resample draws
the calibration sample and the cases together and keeps the pairing. Every
number is recomputed in every resample. A resample with no human pass, no
human fail, or TPR + TNR <= 1 has no estimate; their share is reported, and
above half no interval is given.

The gate decides whether the verdict is shown. It closes below MIN_LABELS
labelled outputs, below MIN_PER_CLASS of either human class, when the judge is
no better than chance, or when the lower end of kappa's interval is under
KAPPA_FLOOR. Below CAUTION_BELOW labels an open gate carries a caution.
Thresholds: Husain (hamel.dev/blog/posts/llm-judge) for 30 and 60; kappa 0.40
is the start of "moderate" (Landis and Koch, 1977), as the Calibrate page uses.

Nothing here is stored: labels arrive after a swap is made, so this is read
live and never enters the swap's hashed report.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from .calibration import BOOTSTRAP_SEED, percentile_interval, resamples_of, weighted_kappa
from .stats import PASS_SCORE
from .swap_verdict import MIN_PAIRED_CASES, RESAMPLES

MIN_LABELS = 30
MIN_PER_CLASS = 10
CAUTION_BELOW = 60
KAPPA_FLOOR = 0.40


@dataclass(frozen=True)
class TrustCase:
    """One paired case: both judge scores, and the human's where given."""

    baseline_score: int
    candidate_score: int
    baseline_label: int | None
    candidate_label: int | None


@dataclass(frozen=True)
class Interval:
    value: float | None
    low: float | None
    high: float | None


@dataclass(frozen=True)
class JudgeTrust:
    paired_cases: int
    labelled: int
    labelled_baseline: int
    labelled_candidate: int
    human_pass: int
    human_fail: int
    kappa: Interval
    tpr: Interval
    tnr: Interval
    baseline_judge_pass_rate: float
    candidate_judge_pass_rate: float
    baseline_corrected: Interval
    candidate_corrected: Interval
    # Percentage points, candidate minus baseline, of the corrected rates.
    corrected_difference_pp: Interval
    # Share of resamples with no corrected estimate; None with no bootstrap.
    undefined_share: float | None
    gate: Literal["open", "withheld"]
    gate_reasons: list[str]
    caution: str | None
    level: float
    resamples: int
    seed: int


def _passes(score: int) -> bool:
    return score >= PASS_SCORE


def corrected_rate(q: float, tpr: float, tnr: float) -> float | None:
    """Rogan-Gladen: the true pass rate behind an observed one; None if undefined."""
    youden = tpr + tnr - 1
    if youden <= 0:
        return None
    return min(1.0, max(0.0, (q + tnr - 1) / youden))


@dataclass(frozen=True)
class _Estimate:
    kappa: float | None
    tpr: float | None
    tnr: float | None
    baseline: float | None
    candidate: float | None

    @property
    def difference(self) -> float | None:
        if self.baseline is None or self.candidate is None:
            return None
        return self.candidate - self.baseline


def _estimate(cases: Sequence[TrustCase]) -> _Estimate:
    """Every number, from one sample of cases."""
    n = len(cases)
    pairs = [
        (judge, label)
        for c in cases
        for judge, label in (
            (c.baseline_score, c.baseline_label),
            (c.candidate_score, c.candidate_label),
        )
        if label is not None
    ]
    human_pass = [j for j, h in pairs if _passes(h)]
    human_fail = [j for j, h in pairs if not _passes(h)]
    tpr = sum(map(_passes, human_pass)) / len(human_pass) if human_pass else None
    tnr = sum(not _passes(j) for j in human_fail) / len(human_fail) if human_fail else None
    baseline = candidate = None
    if n and tpr is not None and tnr is not None:
        q_base = sum(_passes(c.baseline_score) for c in cases) / n
        q_cand = sum(_passes(c.candidate_score) for c in cases) / n
        baseline = corrected_rate(q_base, tpr, tnr)
        candidate = corrected_rate(q_cand, tpr, tnr)
    return _Estimate(weighted_kappa(pairs), tpr, tnr, baseline, candidate)


def _gate(
    labelled: int, human_pass: int, human_fail: int, point: _Estimate, kappa_low: float | None
) -> tuple[list[str], str | None]:
    """Why the verdict is withheld (empty when open), and any caution."""
    if labelled == 0:
        return ["No human labels on this swap's outputs yet."], None
    reasons: list[str] = []
    if labelled < MIN_LABELS:
        reasons.append(f"Only {labelled} outputs are labelled; at least {MIN_LABELS} are needed.")
    for count, word in ((human_pass, "passed"), (human_fail, "failed")):
        if count < MIN_PER_CLASS:
            reasons.append(
                f"The human {word} {count} of the labelled outputs; at least "
                f"{MIN_PER_CLASS} are needed to measure the judge there."
            )
    if point.tpr is not None and point.tnr is not None and point.tpr + point.tnr <= 1:
        reasons.append(
            f"The judge does no better than chance: TPR + TNR is "
            f"{point.tpr + point.tnr:.2f}, and it must be above 1."
        )
    if kappa_low is not None and kappa_low < KAPPA_FLOOR:
        reasons.append(
            f"Agreement is too low: weighted κ could be as low as {kappa_low:.2f}, "
            f"under {KAPPA_FLOOR:.2f}."
        )
    elif kappa_low is None and not reasons:
        reasons.append("Agreement could not be measured on these labels.")
    caution = (
        f"Fewer than {CAUTION_BELOW} labelled outputs: these intervals are wide."
        if not reasons and labelled < CAUTION_BELOW
        else None
    )
    return reasons, caution


def assess(cases: Sequence[TrustCase], *, alpha: float) -> JudgeTrust:
    """The judge measured against the human on a swap's paired cases.

    ``cases`` must come in a fixed order (the swap's snapshot order): the
    bootstrap is seeded, so the same cases give the same intervals.
    """
    level = 1 - alpha
    n = len(cases)
    point = _estimate(cases)
    labels = [
        label for c in cases for label in (c.baseline_label, c.candidate_label) if label is not None
    ]
    human_pass = sum(map(_passes, labels))

    draws: list[_Estimate] = []
    if n >= MIN_PAIRED_CASES and labels:
        draws = [
            _estimate(sample)
            for sample in resamples_of(cases, resamples=RESAMPLES, seed=BOOTSTRAP_SEED)
        ]

    def interval(value: float | None, pick: str) -> Interval:
        values = [v for d in draws if (v := getattr(d, pick)) is not None]
        bounds = percentile_interval(values, level=level, resamples=RESAMPLES) if draws else None
        return Interval(
            value=value,
            low=bounds[0] if bounds else None,
            high=bounds[1] if bounds else None,
        )

    kappa = interval(point.kappa, "kappa")
    difference = interval(point.difference, "difference")
    reasons, caution = _gate(len(labels), human_pass, len(labels) - human_pass, point, kappa.low)
    return JudgeTrust(
        paired_cases=n,
        labelled=len(labels),
        labelled_baseline=sum(c.baseline_label is not None for c in cases),
        labelled_candidate=sum(c.candidate_label is not None for c in cases),
        human_pass=human_pass,
        human_fail=len(labels) - human_pass,
        kappa=kappa,
        tpr=interval(point.tpr, "tpr"),
        tnr=interval(point.tnr, "tnr"),
        baseline_judge_pass_rate=(sum(_passes(c.baseline_score) for c in cases) / n if n else 0.0),
        candidate_judge_pass_rate=(
            sum(_passes(c.candidate_score) for c in cases) / n if n else 0.0
        ),
        baseline_corrected=interval(point.baseline, "baseline"),
        candidate_corrected=interval(point.candidate, "candidate"),
        corrected_difference_pp=Interval(
            value=None if difference.value is None else difference.value * 100,
            low=None if difference.low is None else difference.low * 100,
            high=None if difference.high is None else difference.high * 100,
        ),
        undefined_share=(sum(d.difference is None for d in draws) / len(draws) if draws else None),
        gate="withheld" if reasons else "open",
        gate_reasons=reasons,
        caution=caution,
        level=level,
        resamples=RESAMPLES,
        seed=BOOTSTRAP_SEED,
    )
