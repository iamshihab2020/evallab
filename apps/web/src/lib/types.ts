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
  created_at: string;
  updated_at: string;
  current_version: number;
};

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
};

export type RunListItem = Run & {
  test_set_name: string;
  agent_name: string;
  pass_rate: number | null;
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
  created_at: string;
  human_score: HumanScore | null;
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
  estimated_cost_usd: number;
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
  // The nine hashed fields, in hash order.
  provider: string;
  model: string;
  temperature: number;
  max_tokens: number;
  agent_version_id: string | null;
  judge_provider: string;
  judge_model: string;
  judge_rubric_id: string | null;
  test_set_id: string;
  // Display labels for the pinned ids above; not part of the digest.
  agent_version: number | null;
  judge_rubric_version: number | null;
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
