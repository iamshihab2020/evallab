from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)

from src.config import DEFAULT_MODEL

# --- Test cases ---


class TestCaseBase(BaseModel):
    input: str = Field(..., min_length=1)
    category: str | None = None
    expected_behavior: str = Field(..., min_length=1)


class TestCaseCreate(TestCaseBase):
    pass


class TestCaseUpdate(BaseModel):
    input: str | None = Field(default=None, min_length=1)
    category: str | None = None
    expected_behavior: str | None = Field(default=None, min_length=1)


class TestCaseRead(TestCaseBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    test_set_id: UUID
    position: int
    created_at: datetime


# --- Test sets ---


class TestSetCreate(BaseModel):
    name: str = Field(..., min_length=1)
    description: str | None = None
    domain_context: str | None = None


class TestSetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    description: str | None = None
    domain_context: str | None = None
    # A JSON schema the outputs are checked against (services/checks.py). Sent
    # as null, it is removed; left out, it is kept.
    output_schema: dict[str, Any] | None = None


class TestSetRead(BaseModel):
    """List/summary read model. Includes `updated_at` even though SPEC §"Pydantic schemas"
    omits it — the model has the column and the UI renders "last edited"."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    domain_context: str | None
    output_schema: dict[str, Any] | None = None
    case_count: int
    created_at: datetime
    updated_at: datetime


class TestSetDetail(TestSetRead):
    cases: list[TestCaseRead]


# --- Agents ---


class AgentBase(BaseModel):
    name: str = Field(..., min_length=1)
    system_prompt: str = Field(..., min_length=1)
    model: str = DEFAULT_MODEL
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=512, ge=1, le=8192)


class AgentCreate(AgentBase):
    pass


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    system_prompt: str | None = Field(default=None, min_length=1)
    model: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=8192)


class AgentRead(BaseModel):
    """Not derived from AgentBase on purpose: an external agent (a label for
    imported outputs) stores an empty prompt and zeros, which AgentBase's input
    limits would reject. Reads must not fail on rows the API itself wrote."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    system_prompt: str
    model: str
    temperature: float
    max_tokens: int
    # "prompt": EvalLab can call it. "external": a label; never called.
    kind: Literal["prompt", "external"] = "prompt"
    provider: str | None = None
    created_at: datetime
    updated_at: datetime
    current_version: int = 1


class AgentVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_id: UUID
    version: int
    system_prompt: str
    model: str
    temperature: float
    max_tokens: int
    created_at: datetime


# --- CSV bulk upload ---


class CSVUploadRowError(BaseModel):
    row: int
    message: str


class CSVUploadResult(BaseModel):
    created: int
    errors: list[CSVUploadRowError] = []


# --- Import of two models' outputs ---


class ImportRowError(BaseModel):
    # For JSONL this is the line number; for CSV the row number with the header
    # counted as row 1.
    row: int
    message: str


class ImportResult(BaseModel):
    """All or nothing: either everything was created, or ``errors`` says why not."""

    created: bool
    errors: list[ImportRowError] = []
    cases: int = 0
    test_set_id: UUID | None = None
    test_set_snapshot_id: UUID | None = None
    baseline_run_id: UUID | None = None
    candidate_run_id: UUID | None = None


# --- Swaps ---


class SwapCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    baseline_run_id: UUID
    candidate_run_id: UUID
    # The largest drop in pass rate the user will accept, in percentage points.
    tolerance_pp: float = Field(default=5.0, gt=0, le=100)
    alpha: float = Field(default=0.05, gt=0, lt=0.5)


class SwapMethod(BaseModel):
    name: Literal["percentile_bootstrap"] = "percentile_bootstrap"
    resamples: int
    seed: int
    unit: Literal["case"] = "case"
    # True when no case flipped to fail and the lower bound was replaced by the
    # exact bound for zero events (services/swap_verdict.py).
    zero_count_guard: bool
    version: int


class SwapFlips(BaseModel):
    to_pass: int
    to_fail: int


class SwapSignTest(BaseModel):
    p_value: float
    # The sign test's own reading. Not called a verdict: a swap has one verdict.
    reading: Literal["likely_real", "inconclusive", "no_flips"]


class SwapPinnedRun(BaseModel):
    """One side of a swap, as fixed at run time. Agent names are not here: they
    can be renamed, so they label the report without being part of it."""

    run_id: UUID
    config_hash: str
    origin: Literal["executed", "rejudged", "imported"]
    provider: str
    # From the run's pinned agent version; None if that version was deleted.
    model: str | None


class SwapPinned(BaseModel):
    """Everything the result was computed from, besides the scores themselves."""

    baseline: SwapPinnedRun
    candidate: SwapPinnedRun
    snapshot_id: UUID
    snapshot_content_hash: str
    snapshot_backfilled: bool
    judge_model: str
    judge_rubric_version: int | None
    tolerance_pp: float
    alpha: float


SwapCaseOutcome = Literal["both_pass", "both_fail", "to_fail", "to_pass", "excluded", "unpaired"]


class SwapCase(BaseModel):
    """One case with a result in either run, in snapshot order."""

    # Position in the frozen snapshot; None if the case is not in it.
    position: int | None
    case_id: UUID
    baseline_score: int | None
    candidate_score: int | None
    outcome: SwapCaseOutcome


class SwapPlan(BaseModel):
    """How many paired cases a tolerance needs (services/planner.py).

    Served by ``GET /swaps/plan`` before a swap, and stored in a swap's result
    with the agreement measured from its paired cases.
    """

    tolerance_pp: float
    alpha: float
    power: float
    # Share of paired cases where both models passed or both failed.
    agreement: float
    agreement_source: Literal["assumed", "measured"]
    # Wilson interval at level 1 - alpha; None when the agreement was assumed.
    agreement_low: float | None
    agreement_high: float | None
    # Paired cases needed at that agreement, and at the ends of its interval.
    cases_needed: int
    cases_needed_low: int | None
    cases_needed_high: int | None
    # The paired cases there are, when known, and whether they are enough.
    cases: int | None
    enough: bool | None
    # The smallest tolerance, in points, those cases could reliably show as
    # safe if the two models were equally good; None below 10 cases.
    smallest_tolerance_pp: float | None
    smallest_tolerance_low_pp: float | None
    smallest_tolerance_high_pp: float | None


class SwapSlice(BaseModel):
    """One category's share of a swap (services/slices.py). Never a verdict."""

    # The category as first spelled in the snapshot; None for no category.
    name: str | None
    paired_cases: int
    to_fail: int
    to_pass: int
    baseline_pass_rate: float
    candidate_pass_rate: float
    difference_pp: float
    # At the swap's level; None when the slice is too small to judge.
    ci_low_pp: float | None
    ci_high_pp: float | None
    zero_count_guard: bool
    too_small: bool


class SwapResult(BaseModel):
    """Computed once when the swap is created; never recomputed on read.

    Hashed whole into ``report_hash`` (services/swap_report.py), so every field
    here is a pure function of stored data: no clock, no model call, no live
    test case.
    """

    verdict: Literal["safe", "not_safe", "not_enough_data"]
    reason: Literal[
        "lower_bound_above_tolerance",
        "upper_bound_below_tolerance",
        "interval_crosses_tolerance",
        "too_few_cases",
    ]
    paired_cases: int
    # Scored in both runs but errored or unscored on at least one side.
    excluded_errored: int
    # In one run's results but not the other's.
    unpaired: int
    baseline_pass_rate: float
    candidate_pass_rate: float
    # Percentage points, candidate minus baseline over the paired cases.
    difference_pp: float
    ci_low_pp: float | None
    ci_high_pp: float | None
    ci_level: float
    method: SwapMethod
    flips: SwapFlips
    sign_test: SwapSignTest
    warnings: list[str] = []
    pinned: SwapPinned
    # Agent settings besides the model that differ between the two sides
    # ("system_prompt", "temperature", "max_tokens"); None if one side's
    # settings are no longer stored.
    settings_changed: list[str] | None
    cases: list[SwapCase]
    # How small a tolerance these cases could confirm; None with no paired case.
    planner: SwapPlan | None = None
    # The paired cases split by category, largest drop first; None on a swap
    # made before slices existed.
    slices: list[SwapSlice] | None = None


class SwapFlipCase(BaseModel):
    """A case whose pass/fail changed, with its frozen input, for the report."""

    position: int | None
    case_id: UUID
    outcome: Literal["to_fail", "to_pass"]
    baseline_score: int | None
    candidate_score: int | None
    input: str | None
    category: str | None
    # The slice the case is counted in (services/slices.py); None for no category.
    slice: str | None = None


class SwapVerification(BaseModel):
    """The stored report against one rebuilt from stored data now."""

    # matches: rebuilt, stored and hashed all agree. differs: something under
    # the report changed. method_changed: the statistics code is newer than the
    # report, so a bit-for-bit comparison cannot be made.
    status: Literal["matches", "differs", "method_changed"]
    matches: bool
    stored_hash: str | None
    recomputed_hash: str
    stored_method_version: int
    current_method_version: int
    # Top-level parts of the result that differ, and the positions of the cases.
    changed: list[str]
    changed_cases: list[int]


class TrustInterval(BaseModel):
    value: float | None
    low: float | None
    high: float | None


class JudgeTrustThresholds(BaseModel):
    min_labels: int
    min_per_class: int
    caution_below: int
    kappa_floor: float


class SwapJudgeTrust(BaseModel):
    """The judge measured against human labels on a swap's own outputs
    (services/judge_trust.py). Read live; never part of the hashed report."""

    paired_cases: int
    # Labelled outputs over both sides, and the human's pass/fail split.
    labelled: int
    labelled_baseline: int
    labelled_candidate: int
    human_pass: int
    human_fail: int
    # Quadratic-weighted kappa over 1-5; TPR and TNR as fractions.
    kappa: TrustInterval
    tpr: TrustInterval
    tnr: TrustInterval
    baseline_judge_pass_rate: float
    candidate_judge_pass_rate: float
    # Pass rates corrected for the judge's errors, as fractions; None when the
    # judge does no better than chance or a human class is empty.
    baseline_corrected: TrustInterval
    candidate_corrected: TrustInterval
    corrected_difference_pp: TrustInterval
    undefined_share: float | None
    # Whether the verdict is shown. "withheld" is a display state, not a verdict.
    gate: Literal["open", "withheld"]
    gate_reasons: list[str]
    caution: str | None
    level: float
    resamples: int
    seed: int
    thresholds: JudgeTrustThresholds


class SwapRunSummary(BaseModel):
    """How one side of a swap is labelled on screen. Read live; not part of the result."""

    id: UUID
    agent_name: str
    agent_version: int | None
    origin: Literal["executed", "rejudged", "imported"]
    judge_model: str
    test_set_id: UUID
    test_set_name: str
    config_hash: str


class SwapRead(BaseModel):
    id: UUID
    name: str
    baseline_run_id: UUID
    candidate_run_id: UUID
    tolerance_pp: float
    alpha: float
    result: SwapResult
    report_hash: str | None
    created_at: datetime
    baseline: SwapRunSummary | None
    candidate: SwapRunSummary | None
    # Filled on a single swap only, not in the list.
    flip_cases: list[SwapFlipCase] = []


# --- Seed loader ---


class SeedLoadResult(BaseModel):
    already_loaded: bool
    test_set_id: UUID | None = None
    agent_ids: list[UUID] = []


# --- Debug: test-prompt ---


class DebugTestPromptIn(BaseModel):
    agent_id: UUID | None = None
    system_prompt: str | None = None
    model: str | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=8192)
    input: str = Field(..., min_length=1)

    def validate_target(self) -> None:
        if self.agent_id is None:
            if not (self.system_prompt and self.model):
                raise ValueError(
                    "Provide either agent_id, or both system_prompt and model.",
                )


class DebugTestPromptOut(BaseModel):
    output: str
    latency_ms: int
    model_used: str


# --- Runs ---


class JudgeRubricRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version: int
    name: str
    system_template: str
    dimensions: list[str]
    note: str | None = None
    created_at: datetime


class JudgeRubricCreate(BaseModel):
    """Creates the NEXT version. The version number is assigned server-side —
    rubrics are an append-only ledger, so the caller does not get to pick."""

    name: str = Field(..., min_length=1)
    system_template: str = Field(..., min_length=1)
    dimensions: list[str] = Field(
        default_factory=lambda: ["accuracy", "completeness", "tone", "safety"],
    )
    note: str | None = None


class EndpointIn(BaseModel):
    """An OpenAI-compatible address to call the agent at, for one run.

    The key is a SecretStr, so it prints as stars. It is held in memory for the
    run and never stored or returned (services/keyvault.py).
    """

    base_url: str = Field(..., max_length=2048)
    api_key: SecretStr = Field(..., min_length=1, max_length=4096)
    # The calls per minute this run may make there. Its own limit, apart from
    # Groq's 28: the judge still runs on Groq.
    rpm: int = Field(default=60, ge=1, le=10_000)


class RunStart(BaseModel):
    test_set_id: UUID
    agent_id: UUID
    agent_version_id: UUID | None = None
    judge_model: str = DEFAULT_MODEL
    # Defaults to the latest rubric. Pin it explicitly to reproduce an older run.
    judge_rubric_id: UUID | None = None
    # Call the agent here instead of on Groq. Needs ALLOW_CUSTOM_ENDPOINTS.
    endpoint: EndpointIn | None = None


class RunRetry(BaseModel):
    """A retry of a run whose agent was called at a custom endpoint must bring
    the key again: it was dropped when the run ended. The address must be the
    run's own."""

    endpoint: EndpointIn | None = None


class RunReplay(BaseModel):
    """Run an imported run's frozen inputs through a candidate model.

    Makes a prompt agent from these fields and a run that pins the imported
    run's cases, judge and rubric, so the two runs can form a swap.
    """

    # The new agent's name. Defaults to the model's.
    name: str | None = Field(default=None, max_length=200)
    system_prompt: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1, max_length=200)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=512, ge=1, le=8192)
    # None calls the candidate on Groq.
    endpoint: EndpointIn | None = None


class RunRejudge(BaseModel):
    """Re-score a completed run's stored outputs with another judge."""

    judge_model: str = DEFAULT_MODEL
    # Defaults to the source run's rubric, so the two runs stay comparable.
    judge_rubric_id: UUID | None = None


class HumanScoreUpsert(BaseModel):
    score: int = Field(..., ge=1, le=5)
    note: str | None = None


class HumanScoreRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_result_id: UUID
    score: int
    note: str | None
    created_at: datetime
    updated_at: datetime


class CaseResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    test_case_id: UUID
    agent_prompt_sent: str | None
    agent_output: str | None
    agent_latency_ms: int | None
    agent_input_tokens: int | None = None
    agent_output_tokens: int | None = None
    judge_prompt_sent: str | None
    judge_score: int | None
    judge_reasoning: str | None
    judge_latency_ms: int | None
    judge_input_tokens: int | None = None
    judge_output_tokens: int | None = None
    dim_accuracy: int | None = None
    dim_completeness: int | None = None
    dim_tone: int | None = None
    dim_safety: int | None = None
    error: str | None
    # Values measured without a model (services/checks.py); null on rows written
    # before checks existed, which are computed on read where they are needed.
    checks: dict[str, Any] | None = None
    created_at: datetime
    human_score: HumanScoreRead | None = None


class WorstCase(BaseModel):
    case_result_id: UUID
    test_case_id: UUID
    input: str
    judge_score: int
    judge_reasoning: str | None


class CategoryStat(BaseModel):
    count: int
    pass_rate: float
    avg_score: float


class RunStats(BaseModel):
    total_cases: int
    successful_cases: int
    errored_cases: int
    # Scored cases with judge_score >= 4. pass_rate = passed_cases / successful_cases,
    # so errored cases are excluded from both sides of the fraction.
    passed_cases: int = 0
    pass_rate: float
    avg_score: float
    score_distribution: dict[int, int]
    per_category: dict[str, CategoryStat]
    worst_cases: list[WorstCase]
    # Per-dimension averages over successful cases that have all 4 dim columns
    # populated. None for older runs that pre-date dimensional scoring.
    per_dimension: dict[str, float] | None = None
    # Token + cost rollups. Sum across all case_results (including errored ones
    # that already spent agent tokens before the judge failed) so the dollar
    # figure reflects what the run actually cost.
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_total: int = 0
    # The cost of the priced calls only. When has_unpriced_calls is true, some
    # calls went to a model or address with no known rate and the total is
    # unknown: show it as unknown, never as this figure.
    estimated_cost_usd: float = 0.0
    has_unpriced_calls: bool = False


class RunUsage(BaseModel):
    """Daily quota meter aggregating token spend across today's runs."""

    tokens_in_today: int
    tokens_out_today: int
    tokens_total_today: int
    runs_today: int
    daily_quota_tokens: int = 100_000
    percent_used: float


class RunManifest(BaseModel):
    """Everything that produced a run, plus the hash over it (PRD §D3).

    The first ten fields are exactly what is hashed, in hash order. The fields
    after them are display labels and history for the pinned ids above, and are
    deliberately *not* part of the digest — the ids already identify them.
    """

    config_hash: str
    config_hash_short: str

    provider: str
    model: str
    temperature: float
    max_tokens: int
    agent_version_id: UUID | None
    judge_provider: str
    judge_model: str
    judge_rubric_id: UUID | None
    test_set_id: UUID
    # The frozen copy of the cases this run scored (migration 0013).
    test_set_snapshot_id: UUID | None = None

    agent_version: int | None = None
    judge_rubric_version: int | None = None
    # sha256 over the snapshot's case contents and domain context.
    snapshot_content_hash: str | None = None
    # True when the snapshot was rebuilt after the run from the cases as they
    # stood then, so it may not be exactly what the run saw.
    snapshot_backfilled: bool | None = None
    # The run's nine-field hash from before the snapshot joined the hash, if it
    # existed then. Kept because exports downloaded earlier quote it.
    config_hash_v1: str | None = None


class RunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    test_set_id: UUID
    agent_id: UUID
    agent_version_id: UUID | None = None
    agent_version: int | None = None
    judge_model: str
    judge_rubric_id: UUID | None = None
    judge_rubric_version: int | None = None
    config_hash: str | None = None
    status: str
    started_at: datetime
    completed_at: datetime | None
    total_cases: int
    completed_cases: int
    errored_cases: int
    error: str | None
    # Set when this run re-judged another run's stored outputs.
    source_run_id: UUID | None = None
    # executed: the agent was called here. rejudged: another run's outputs were
    # scored again. imported: the outputs came from a file.
    origin: Literal["executed", "rejudged", "imported"] = "executed"
    test_set_snapshot_id: UUID | None = None
    # The address the agent was called at, when not Groq. Never the key.
    agent_endpoint: str | None = None


class RunListItem(BaseModel):
    """List shape extends SPEC with denormalized names + computed pass_rate."""

    id: UUID
    test_set_id: UUID
    test_set_name: str
    agent_id: UUID
    agent_name: str
    agent_version: int | None = None
    judge_model: str
    judge_rubric_version: int | None = None
    config_hash: str | None = None
    status: str
    started_at: datetime
    completed_at: datetime | None
    total_cases: int
    completed_cases: int
    errored_cases: int
    pass_rate: float | None
    source_run_id: UUID | None = None
    origin: Literal["executed", "rejudged", "imported"] = "executed"
    agent_endpoint: str | None = None


class FailureCluster(BaseModel):
    theme: str
    summary: str
    case_result_ids: list[UUID]


class RunDetail(RunRead):
    test_set_name: str
    test_set_domain_context: str | None = None
    agent_name: str
    manifest: RunManifest | None = None
    case_results: list[CaseResultRead]
    stats: RunStats | None
    failure_clusters: list[FailureCluster] | None = None
    # The run's agent or judge model on the retirement list, if either is.
    retirements: list["RunRetirement"] = []


class CompareInsightContent(BaseModel):
    summary: str
    improved_themes: list[str]
    regressed_themes: list[str]


class CalibrationItem(BaseModel):
    case_result_id: UUID
    judge_score: int
    human_score: int
    agree: bool


class RunCalibration(BaseModel):
    """Judge-vs-human agreement metrics for a single run."""

    total_cases: int
    scored_cases: int
    percent_agreement: float
    cohens_kappa: float | None
    # Quadratic-weighted kappa (ordinal scale) with a 95% bootstrap interval. The
    # interval is None below calibration.MIN_CI_CASES scored cases.
    weighted_kappa: float | None = None
    weighted_kappa_ci_low: float | None = None
    weighted_kappa_ci_high: float | None = None
    confusion_matrix: dict[int, dict[int, int]]
    items: list[CalibrationItem]


class PassFlipTest(BaseModel):
    """Exact sign test on the cases whose pass/fail outcome flipped between runs."""

    paired_cases: int
    flipped_to_pass: int
    flipped_to_fail: int
    p_value: float
    alpha: float
    verdict: Literal["likely_real", "inconclusive", "no_flips"]


class DriftRow(BaseModel):
    """One check compared across two runs (services/drift.py)."""

    check: Literal[
        "chars",
        "words",
        "tokens",
        "has_table",
        "has_heading",
        "has_list",
        "has_code_block",
        "json_valid",
        "schema_valid",
        "refusal",
        "tool_call",
        "cut_off",
        "tool_call_changed",
    ]
    # number: a mean, in characters, words or tokens. rate: a percentage.
    kind: Literal["number", "rate"]
    baseline: float
    candidate: float
    # Candidate minus baseline: points for rates, units for numbers.
    difference: float
    ci_low: float | None
    ci_high: float | None
    flagged: bool
    n: int
    case_ids_changed: list[UUID]


class DriftReport(BaseModel):
    """How the two runs' outputs differ in behaviour, case by case. No judge involved."""

    baseline_run_id: UUID
    candidate_run_id: UUID
    # Cases with an output in both runs.
    paired_cases: int
    checks_version: int
    has_schema: bool
    level: float
    resamples: int
    seed: int
    rows: list[DriftRow]


class RunCompare(BaseModel):
    run_a: RunDetail
    run_b: RunDetail
    pass_rate_delta: float
    cases_improved: list[UUID]
    cases_regressed: list[UUID]
    cases_unchanged: list[UUID]
    cases_errored: list[UUID]
    # Hashed config fields that differ between the two runs, in hash order.
    # Empty means identical configs — any score delta is run-to-run noise, not
    # a change you made. More than one entry means the comparison is confounded.
    config_diff: list[str] = Field(default_factory=list)
    # Whether the pass-rate difference is distinguishable from noise. None when
    # no case was scored in both runs. The test pairs cases, so it covers only
    # cases scored in both runs, while each pass rate covers its whole run.
    significance: PassFlipTest | None = None


# --- Studies ---


class StudyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    question: str | None = Field(default=None, max_length=2000)
    # Baseline runs, one per (test set, agent), all with the same judge and rubric.
    # Re-judges of these runs are picked up automatically.
    run_ids: list[UUID] = Field(min_length=1, max_length=50)


class StudyListItem(BaseModel):
    id: UUID
    name: str
    question: str | None
    created_at: datetime
    run_count: int


class StudyRejudge(BaseModel):
    run_id: UUID
    rater: str
    judge_model: str
    status: str
    completed_cases: int
    errored_cases: int
    total_cases: int


class StudyRunInfo(BaseModel):
    """One baseline run of a study, with its re-judges and labelling progress."""

    run_id: UUID
    test_set_id: UUID
    test_set_name: str
    agent_id: UUID
    agent_name: str
    agent_version: int | None
    status: str
    total_cases: int
    completed_cases: int
    errored_cases: int
    # Outputs on this run a human has scored, out of the outputs it produced.
    outputs: int
    human_scored: int
    rejudges: list[StudyRejudge]


class StudyRaterSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    label: str
    kind: Literal["judge", "human"]
    model: str | None
    scored: int
    mean_score: float | None
    pass_rate: float | None
    median_latency_ms: float | None
    cost_per_100_usd: float | None


class StudyPairAgreement(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rater_a: str
    rater_b: str
    n: int
    weighted_kappa: float | None
    # 95% percentile bootstrap; None below calibration.MIN_CI_CASES shared outputs.
    ci_low: float | None
    ci_high: float | None
    exact_agreement: float | None
    pass_agreement: float | None
    mean_difference: float | None


class StudyKappaDifference(BaseModel):
    """kappa(rater_a, reference) - kappa(rater_b, reference), paired bootstrap 95% CI."""

    model_config = ConfigDict(from_attributes=True)

    rater_a: str
    rater_b: str
    reference: str
    n: int
    difference: float | None
    ci_low: float | None
    ci_high: float | None
    reading: Literal["equivalent", "a_higher", "b_higher", "unclear"] | None


class StudyAgentResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agent_id: UUID
    pass_rate: float | None
    mean_score: float | None


class StudyRaterVerdict(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rater: str
    paired_cases: int
    agents: list[StudyAgentResult]
    winner: UUID | None
    p_value: float | None


class StudyTestSetVerdict(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    test_set_id: UUID
    agent_ids: list[UUID]
    by_rater: list[StudyRaterVerdict]
    judges_agree: bool | None


class StudyResults(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    outputs: int
    raters: list[StudyRaterSummary]
    agreement: list[StudyPairAgreement]
    kappa_differences: list[StudyKappaDifference]
    verdicts: list[StudyTestSetVerdict]


class StudyDetail(BaseModel):
    id: UUID
    name: str
    question: str | None
    created_at: datetime
    baseline_judge_model: str | None
    runs: list[StudyRunInfo]
    results: StudyResults
    # Human scores changed after they were first saved. In blind mode the judge's
    # score is revealed on the first save, so these may have been anchored by it.
    human_scores_edited: int


# --- Model retirements (services/retirements.py, data/retirements.json) ---

# A model ID as a provider's API takes it: no spaces, or it could never match.
ModelId = Annotated[str, StringConstraints(pattern=r"^\S+$")]


class RetirementEntry(BaseModel):
    """One model's shutdown, as its provider's deprecation page states it.

    Unknown keys are refused, so a misspelt field fails loudly instead of being
    dropped. Both dates must be written YYYY-MM-DD.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    # As EvalLab names providers: "groq", "openai".
    provider: str = Field(pattern=r"^[a-z0-9]+$")
    model: ModelId
    retires_on: date
    # Required, but null when the provider names no replacement.
    replacement: ModelId | None
    # The provider's own deprecation page.
    source_url: str = Field(pattern=r"^https://\S+$")
    # When a person last read that page and confirmed this entry.
    checked_on: date
    note: str | None = None


class RetirementList(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    about: str = ""
    entries: list[RetirementEntry]

    @model_validator(mode="after")
    def _one_entry_per_model(self) -> "RetirementList":
        seen: set[tuple[str, str]] = set()
        for entry in self.entries:
            key = (entry.provider, entry.model)
            if key in seen:
                raise ValueError(f"{entry.provider} {entry.model} is listed twice")
            seen.add(key)
        return self


class RetirementNotice(RetirementEntry):
    """An entry as it stands today."""

    # retires_on minus today, in UTC days: 0 on the shutdown date, negative after.
    days_left: int
    # From the shutdown date on. A Groq model is refused from then.
    retired: bool


class RetirementAgentRef(BaseModel):
    id: UUID
    name: str
    # "provider": the agent's provider and model both matched. "name": the agent
    # names no provider (outputs imported without one), so only the model did.
    matched_on: Literal["provider", "name"]
    # The agent's newest completed run whose judge is still current: the one a
    # swap to the replacement starts from.
    latest_run_id: UUID | None
    # The newest run on the replacement model with the same frozen cases, judge
    # and rubric, so it can form a swap with latest_run_id.
    swap_run_id: UUID | None
    swap_run_status: str | None


class RetirementMatch(RetirementNotice):
    agents: list[RetirementAgentRef]
    # Some run was scored by this model as its judge.
    used_as_judge: bool


class RunRetirement(RetirementNotice):
    role: Literal["agent", "judge"]
    matched_on: Literal["provider", "name"]


class Retirements(BaseModel):
    today: date
    # The list is only as fresh as its least recently checked entry.
    oldest_checked_on: date | None
    days_since_check: int | None
    # Over 30 days since that check.
    stale: bool
    entries: list[RetirementEntry]
    # Entries some agent or judge uses, soonest first.
    matches: list[RetirementMatch]


RunDetail.model_rebuild()
