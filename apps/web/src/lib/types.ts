// Mirrors apps/api/src/schemas.py.

export type HealthResponse = {
  status: string;
  version: string;
};

// --- Test cases ---

export type TestCase = {
  id: string;
  test_set_id: string;
  input: string;
  category: string | null;
  expected_behavior: string;
  position: number;
  created_at: string;
};

export type TestCaseCreateInput = {
  input: string;
  category?: string | null;
  expected_behavior: string;
};

export type TestCaseUpdateInput = Partial<TestCaseCreateInput>;

// --- Test sets ---

export type TestSet = {
  id: string;
  name: string;
  description: string | null;
  domain_context: string | null;
  // A JSON schema every output is checked against; a small subset of keywords.
  output_schema: Record<string, unknown> | null;
  case_count: number;
  created_at: string;
  updated_at: string;
};

export type TestSetDetail = TestSet & {
  cases: TestCase[];
};

export type TestSetCreateInput = {
  name: string;
  description?: string | null;
  domain_context?: string | null;
};

export type TestSetUpdateInput = Partial<TestSetCreateInput>;

// --- Agents ---

export type Agent = {
  id: string;
  name: string;
  system_prompt: string;
  model: string;
  temperature: number;
  max_tokens: number;
  // "prompt": EvalLab can call it. "external": a label for imported outputs,
  // never called; its prompt is "" and its temperature and max tokens are 0.
  kind: AgentKind;
  provider: string | null;
  created_at: string;
  updated_at: string;
  current_version: number;
};

export type AgentKind = "prompt" | "external";

export type AgentVersion = {
  id: string;
  agent_id: string;
  version: number;
  system_prompt: string;
  model: string;
  temperature: number;
  max_tokens: number;
  created_at: string;
};

export type AgentCreateInput = {
  name: string;
  system_prompt: string;
  model?: string;
  temperature?: number;
  max_tokens?: number;
};

export type AgentUpdateInput = Partial<AgentCreateInput>;

// --- CSV ---

export type CSVUploadResult = {
  created: number;
  errors: { row: number; message: string }[];
};

// --- Import of two models' outputs ---

export type ImportResult = {
  created: boolean;
  // For JSONL `row` is the line number; for CSV it counts the header as row 1.
  errors: { row: number; message: string }[];
  cases: number;
  test_set_id: string | null;
  test_set_snapshot_id: string | null;
  baseline_run_id: string | null;
  candidate_run_id: string | null;
};

// --- Swaps (schemas.py: Swap*) ---

export type SwapVerdict = "safe" | "not_safe" | "not_enough_data";

export type SwapResult = {
  verdict: SwapVerdict;
  reason:
    | "lower_bound_above_tolerance"
    | "upper_bound_below_tolerance"
    | "interval_crosses_tolerance"
    | "too_few_cases";
  paired_cases: number;
  excluded_errored: number;
  unpaired: number;
  baseline_pass_rate: number;
  candidate_pass_rate: number;
  // Percentage points, candidate minus baseline. Negative is a drop.
  difference_pp: number;
  ci_low_pp: number | null;
  ci_high_pp: number | null;
  ci_level: number;
  method: {
    name: "percentile_bootstrap";
    resamples: number;
    seed: number;
    unit: "case";
    zero_count_guard: boolean;
    version: number;
  };
  flips: { to_pass: number; to_fail: number };
  sign_test: { p_value: number; reading: PassFlipTest["verdict"] };
  warnings: string[];
  pinned: SwapPinned;
  // Agent settings besides the model that differ; null when unknown.
  settings_changed: ("system_prompt" | "temperature" | "max_tokens")[] | null;
  cases: SwapCase[];
  // How small a tolerance these cases could confirm; null with no paired case.
  planner: SwapPlan | null;
  // The paired cases split by category (slices.py); null on a swap made
  // before slices existed. Optional for the same reason.
  slices?: SwapSlice[] | null;
};

/** One category's share of a swap. Never a verdict of its own. */
export type SwapSlice = {
  // The category as first spelled in the frozen cases; null for no category.
  name: string | null;
  paired_cases: number;
  to_fail: number;
  to_pass: number;
  baseline_pass_rate: number;
  candidate_pass_rate: number;
  difference_pp: number;
  // At the swap's level; null when the slice is too small to judge.
  ci_low_pp: number | null;
  ci_high_pp: number | null;
  zero_count_guard: boolean;
  too_small: boolean;
};

/**
 * How many paired cases a tolerance needs (planner.py). From GET /swaps/plan
 * before a swap, and stored in a swap's result with a measured agreement.
 */
export type SwapPlan = {
  tolerance_pp: number;
  alpha: number;
  power: number;
  // Share of paired cases where both models passed or both failed.
  agreement: number;
  agreement_source: "assumed" | "measured";
  // Interval at level 1 - alpha; null when the agreement was assumed.
  agreement_low: number | null;
  agreement_high: number | null;
  cases_needed: number;
  cases_needed_low: number | null;
  cases_needed_high: number | null;
  cases: number | null;
  enough: boolean | null;
  // Smallest tolerance, in points, the cases could reliably show as safe.
  smallest_tolerance_pp: number | null;
  smallest_tolerance_low_pp: number | null;
  smallest_tolerance_high_pp: number | null;
};

export type SwapPinnedRun = {
  run_id: string;
  config_hash: string;
  origin: RunOrigin;
  provider: string;
  model: string | null;
};

/** What the result was computed from, fixed when the swap was made. */
export type SwapPinned = {
  baseline: SwapPinnedRun;
  candidate: SwapPinnedRun;
  snapshot_id: string;
  snapshot_content_hash: string;
  snapshot_backfilled: boolean;
  judge_model: string;
  judge_rubric_version: number | null;
  tolerance_pp: number;
  alpha: number;
};

export type SwapCaseOutcome =
  "both_pass" | "both_fail" | "to_fail" | "to_pass" | "excluded" | "unpaired";

export type SwapCase = {
  position: number | null;
  case_id: string;
  baseline_score: number | null;
  candidate_score: number | null;
  outcome: SwapCaseOutcome;
};

export type SwapFlipCase = {
  position: number | null;
  case_id: string;
  outcome: "to_fail" | "to_pass";
  baseline_score: number | null;
  candidate_score: number | null;
  input: string | null;
  category: string | null;
  // The slice it is counted in; null for no category.
  slice?: string | null;
};

/** A value with its interval; null where it cannot be computed. */
export type TrustInterval = {
  value: number | null;
  low: number | null;
  high: number | null;
};

/**
 * The judge measured against human labels on a swap's own outputs
 * (judge_trust.py). Read live; never part of the hashed report.
 */
export type SwapJudgeTrust = {
  paired_cases: number;
  labelled: number;
  labelled_baseline: number;
  labelled_candidate: number;
  human_pass: number;
  human_fail: number;
  // Weighted kappa over 1-5; TPR and TNR as fractions.
  kappa: TrustInterval;
  tpr: TrustInterval;
  tnr: TrustInterval;
  baseline_judge_pass_rate: number;
  candidate_judge_pass_rate: number;
  // Fractions, corrected for the judge's errors.
  baseline_corrected: TrustInterval;
  candidate_corrected: TrustInterval;
  corrected_difference_pp: TrustInterval;
  undefined_share: number | null;
  // "withheld" is how the verdict is shown, not a verdict.
  gate: "open" | "withheld";
  gate_reasons: string[];
  caution: string | null;
  level: number;
  resamples: number;
  seed: number;
  thresholds: {
    min_labels: number;
    min_per_class: number;
    caution_below: number;
    kappa_floor: number;
  };
};

export type SwapVerification = {
  status: "matches" | "differs" | "method_changed";
  matches: boolean;
  stored_hash: string | null;
  recomputed_hash: string;
  stored_method_version: number;
  current_method_version: number;
  changed: string[];
  changed_cases: number[];
};

export type SwapRunSummary = {
  id: string;
  agent_name: string;
  agent_version: number | null;
  origin: RunOrigin;
  judge_model: string;
  test_set_id: string;
  test_set_name: string;
  config_hash: string;
};

export type Swap = {
  id: string;
  name: string;
  baseline_run_id: string;
  candidate_run_id: string;
  tolerance_pp: number;
  alpha: number;
  result: SwapResult;
  report_hash: string | null;
  created_at: string;
  baseline: SwapRunSummary | null;
  candidate: SwapRunSummary | null;
  // Filled on a single swap only, not in the list.
  flip_cases: SwapFlipCase[];
};

// --- Seed ---

export type SeedLoadResult = {
  already_loaded: boolean;
  test_set_id: string | null;
  agent_ids: string[];
};

// --- Debug ---

export type DebugTestPromptResult = {
  output: string;
  latency_ms: number;
  model_used: string;
};

// --- Runs ---

export type RunStatus = "pending" | "running" | "completed" | "failed";

export type Run = {
  id: string;
  test_set_id: string;
  agent_id: string;
  agent_version_id: string | null;
  agent_version: number | null;
  judge_model: string;
  // The judge rubric this run pinned. Two runs on different versions are not
  // comparable, and the compare endpoint refuses the pair.
  judge_rubric_id: string | null;
  judge_rubric_version: number | null;
  // sha256 over the nine-field config tuple (PRD D3). Equal hashes mean the two
  // runs were produced by the same setup.
  config_hash: string | null;
  status: RunStatus;
  started_at: string;
  completed_at: string | null;
  total_cases: number;
  completed_cases: number;
  errored_cases: number;
  error: string | null;
  // Set on a re-judged run: the run whose stored agent outputs it scored.
  source_run_id: string | null;
  // Where the outputs came from: the agent was called here, another run's
  // outputs were scored again, or they were imported from a file.
  origin: RunOrigin;
  test_set_snapshot_id: string | null;
  // The OpenAI-compatible address the agent was called at, when not Groq.
  // Never the key, which was held for the run only.
  agent_endpoint: string | null;
};

export type RunOrigin = "executed" | "rejudged" | "imported";

/**
 * The runs-list row, field for field as schemas.py:RunListItem. Not `Run & {}`:
 * the list endpoint leaves out agent_version_id, judge_rubric_id and error, and
 * typing them as present let code group on a field that is always undefined.
 */
export type RunListItem = {
  id: string;
  test_set_id: string;
  test_set_name: string;
  agent_id: string;
  agent_name: string;
  agent_version: number | null;
  judge_model: string;
  judge_rubric_version: number | null;
  config_hash: string | null;
  status: RunStatus;
  started_at: string;
  completed_at: string | null;
  total_cases: number;
  completed_cases: number;
  errored_cases: number;
  pass_rate: number | null;
  source_run_id: string | null;
  origin: RunOrigin;
  agent_endpoint: string | null;
};

export type HumanScore = {
  id: string;
  case_result_id: string;
  score: number;
  note: string | null;
  created_at: string;
  updated_at: string;
};

export type CaseResult = {
  id: string;
  run_id: string;
  test_case_id: string;
  agent_prompt_sent: string | null;
  agent_output: string | null;
  agent_latency_ms: number | null;
  agent_input_tokens: number | null;
  agent_output_tokens: number | null;
  judge_prompt_sent: string | null;
  judge_score: number | null;
  judge_reasoning: string | null;
  judge_latency_ms: number | null;
  judge_input_tokens: number | null;
  judge_output_tokens: number | null;
  dim_accuracy: number | null;
  dim_completeness: number | null;
  dim_tone: number | null;
  dim_safety: number | null;
  error: string | null;
  // Values measured without a model (checks.py); null on older rows.
  checks: Record<string, unknown> | null;
  created_at: string;
  human_score: HumanScore | null;
};

// --- Behaviour drift (schemas.py: DriftReport, DriftRow) ---

export type DriftCheck =
  | "chars"
  | "words"
  | "tokens"
  | "has_table"
  | "has_heading"
  | "has_list"
  | "has_code_block"
  | "json_valid"
  | "schema_valid"
  | "refusal"
  | "tool_call"
  | "cut_off"
  | "tool_call_changed";

export type DriftRow = {
  check: DriftCheck;
  // number: a mean in characters, words or tokens. rate: a percentage.
  kind: "number" | "rate";
  baseline: number;
  candidate: number;
  // Candidate minus baseline: points for rates, units for numbers.
  difference: number;
  ci_low: number | null;
  ci_high: number | null;
  flagged: boolean;
  n: number;
  case_ids_changed: string[];
};

export type DriftReport = {
  baseline_run_id: string;
  candidate_run_id: string;
  paired_cases: number;
  checks_version: number;
  has_schema: boolean;
  level: number;
  resamples: number;
  seed: number;
  rows: DriftRow[];
};

export type CalibrationItem = {
  case_result_id: string;
  judge_score: number;
  human_score: number;
  agree: boolean;
};

export type RunCalibration = {
  total_cases: number;
  scored_cases: number;
  percent_agreement: number;
  cohens_kappa: number | null;
  /** Quadratic-weighted kappa: near-misses on the 1-5 scale cost little. */
  weighted_kappa: number | null;
  /** 95% bootstrap interval; null below 10 scored cases. */
  weighted_kappa_ci_low: number | null;
  weighted_kappa_ci_high: number | null;
  confusion_matrix: Record<string, Record<string, number>>;
  items: CalibrationItem[];
};

export type WorstCase = {
  case_result_id: string;
  test_case_id: string;
  input: string;
  judge_score: number;
  judge_reasoning: string | null;
};

export type CategoryStat = {
  count: number;
  pass_rate: number;
  avg_score: number;
};

export type RunStats = {
  total_cases: number;
  successful_cases: number;
  errored_cases: number;
  /** Scored cases with judge_score >= 4; pass_rate = passed_cases / successful_cases. */
  passed_cases: number;
  pass_rate: number;
  avg_score: number;
  score_distribution: Record<string, number>;
  per_category: Record<string, CategoryStat>;
  worst_cases: WorstCase[];
  per_dimension: Record<string, number> | null;
  tokens_in: number;
  tokens_out: number;
  tokens_total: number;
  /** The priced calls only. Unknown in total when has_unpriced_calls is set. */
  estimated_cost_usd: number;
  /** Some calls went to a model or address with no known rate. */
  has_unpriced_calls: boolean;
};

export type RunUsage = {
  tokens_in_today: number;
  tokens_out_today: number;
  tokens_total_today: number;
  runs_today: number;
  daily_quota_tokens: number;
  percent_used: number;
};

/** The configuration that produced a run, plus the hash over it (PRD D3). */
export type RunManifest = {
  config_hash: string;
  config_hash_short: string;
  // The ten hashed fields, in hash order.
  provider: string;
  model: string;
  temperature: number;
  max_tokens: number;
  agent_version_id: string | null;
  judge_provider: string;
  judge_model: string;
  judge_rubric_id: string | null;
  test_set_id: string;
  // The frozen copy of the cases this run scored.
  test_set_snapshot_id: string | null;
  // Display labels and history for the pinned ids above; not part of the digest.
  agent_version: number | null;
  judge_rubric_version: number | null;
  // sha256 over the snapshot's case contents and domain context.
  snapshot_content_hash: string | null;
  // Rebuilt after the run from the cases as they stood then.
  snapshot_backfilled: boolean | null;
  // The nine-field hash from before cases joined the hash, if the run is that old.
  config_hash_v1: string | null;
};

export type FailureCluster = {
  theme: string;
  summary: string;
  case_result_ids: string[];
};

export type RunDetail = Run & {
  test_set_name: string;
  test_set_domain_context: string | null;
  agent_name: string;
  // null when the run's pinned agent version no longer exists, so the exact
  // model/temperature it used is unrecoverable.
  manifest: RunManifest | null;
  case_results: CaseResult[];
  stats: RunStats | null;
  failure_clusters: FailureCluster[] | null;
  // The run's agent or judge model, where either is on the retirement list.
  retirements: RunRetirement[];
};

export type CompareInsight = {
  summary: string;
  improved_themes: string[];
  regressed_themes: string[];
};

export type RunStartInput = {
  test_set_id: string;
  agent_id: string;
  agent_version_id?: string | null;
  judge_model?: string;
  /** Defaults to the latest rubric. Pin it to reproduce an older run. */
  judge_rubric_id?: string | null;
  /** Call the agent here instead of on Groq. */
  endpoint?: EndpointInput | null;
};

/**
 * An OpenAI-compatible address and its key, for one run. The key is sent once
 * and kept in component state only: never stored here or on the server.
 */
export type EndpointInput = {
  base_url: string;
  api_key: string;
  rpm: number;
};

/** An imported run's inputs through a candidate model (POST /runs/{id}/replay). */
export type RunReplayInput = {
  name?: string | null;
  system_prompt: string;
  model: string;
  temperature: number;
  max_tokens: number;
  endpoint: EndpointInput | null;
};

export type JudgeRubric = {
  id: string;
  version: number;
  name: string;
  system_template: string;
  dimensions: string[];
  note: string | null;
  created_at: string;
};

export type RunCompare = {
  run_a: RunDetail;
  run_b: RunDetail;
  pass_rate_delta: number;
  cases_improved: string[];
  cases_regressed: string[];
  cases_unchanged: string[];
  cases_errored: string[];
  // Hashed config fields that differ. Empty = identical setups, so any delta is
  // noise. More than one = the comparison cannot attribute the delta to one change.
  config_diff: string[];
  /** Exact sign test on pass/fail flips; null when no case was scored in both. */
  significance: PassFlipTest | null;
};

export type PassFlipTest = {
  paired_cases: number;
  flipped_to_pass: number;
  flipped_to_fail: number;
  p_value: number;
  alpha: number;
  verdict: "likely_real" | "inconclusive" | "no_flips";
};

// --- Studies ---

export type StudyListItem = {
  id: string;
  name: string;
  question: string | null;
  created_at: string;
  run_count: number;
};

export type StudyRejudge = {
  run_id: string;
  rater: string;
  judge_model: string;
  status: RunStatus;
  completed_cases: number;
  errored_cases: number;
  total_cases: number;
};

/** One baseline run of a study: its re-judges and how much of it a human scored. */
export type StudyRunInfo = {
  run_id: string;
  test_set_id: string;
  test_set_name: string;
  agent_id: string;
  agent_name: string;
  agent_version: number | null;
  status: RunStatus;
  total_cases: number;
  completed_cases: number;
  errored_cases: number;
  outputs: number;
  human_scored: number;
  rejudges: StudyRejudge[];
};

export type StudyRaterSummary = {
  key: string;
  label: string;
  kind: "judge" | "human";
  model: string | null;
  scored: number;
  mean_score: number | null;
  pass_rate: number | null;
  median_latency_ms: number | null;
  cost_per_100_usd: number | null;
};

export type StudyPairAgreement = {
  rater_a: string;
  rater_b: string;
  /** Outputs both raters scored. */
  n: number;
  weighted_kappa: number | null;
  /** 95% bootstrap interval; null below 10 shared outputs. */
  ci_low: number | null;
  ci_high: number | null;
  exact_agreement: number | null;
  pass_agreement: number | null;
  /** Mean of (a - b): positive means rater a scores higher. */
  mean_difference: number | null;
};

export type StudyRaterVerdict = {
  rater: string;
  paired_cases: number;
  agents: {
    agent_id: string;
    pass_rate: number | null;
    mean_score: number | null;
  }[];
  /** null for a tie, or when the rater scored no case for every agent. */
  winner: string | null;
  p_value: number | null;
};

export type StudyTestSetVerdict = {
  test_set_id: string;
  agent_ids: string[];
  by_rater: StudyRaterVerdict[];
  judges_agree: boolean | null;
};

/**
 * Is one judge closer to a reference rater than another?
 * difference = κ(rater_a, reference) − κ(rater_b, reference), over outputs all
 * three scored, with a paired bootstrap 95% interval.
 */
export type StudyKappaDifference = {
  rater_a: string;
  rater_b: string;
  reference: string;
  n: number;
  difference: number | null;
  ci_low: number | null;
  ci_high: number | null;
  /** The protocol's decision rule; null without an interval. */
  reading: "equivalent" | "a_higher" | "b_higher" | "unclear" | null;
};

export type StudyDetail = {
  id: string;
  name: string;
  question: string | null;
  created_at: string;
  baseline_judge_model: string | null;
  runs: StudyRunInfo[];
  results: {
    outputs: number;
    raters: StudyRaterSummary[];
    agreement: StudyPairAgreement[];
    kappa_differences: StudyKappaDifference[];
    verdicts: StudyTestSetVerdict[];
  };
  human_scores_edited: number;
};

// --- Model retirements (GET /api/v1/retirements) ---

/** One model's shutdown, as its provider's deprecation page states it. */
export type RetirementEntry = {
  provider: string;
  model: string;
  /** YYYY-MM-DD, a UTC date. */
  retires_on: string;
  replacement: string | null;
  source_url: string;
  /** When a person last read the source page. YYYY-MM-DD. */
  checked_on: string;
  note: string | null;
};

export type RetirementNotice = RetirementEntry & {
  /** retires_on minus today, in UTC days: 0 on the date, negative after. */
  days_left: number;
  /** From the shutdown date on. */
  retired: boolean;
};

/** "name": the agent names no provider, so only the model string matched. */
export type RetirementMatchedOn = "provider" | "name";

export type RetirementAgentRef = {
  id: string;
  name: string;
  matched_on: RetirementMatchedOn;
  /** The newest completed run with a current judge: where a swap starts. */
  latest_run_id: string | null;
  /** A run on the replacement that can pair with it, if one exists. */
  swap_run_id: string | null;
  swap_run_status: RunStatus | null;
};

export type RetirementMatch = RetirementNotice & {
  agents: RetirementAgentRef[];
  used_as_judge: boolean;
};

export type RunRetirement = RetirementNotice & {
  role: "agent" | "judge";
  matched_on: RetirementMatchedOn;
};

export type Retirements = {
  today: string;
  oldest_checked_on: string | null;
  days_since_check: number | null;
  stale: boolean;
  entries: RetirementEntry[];
  matches: RetirementMatch[];
};
