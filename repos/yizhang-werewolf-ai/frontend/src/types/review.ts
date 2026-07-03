export interface ReviewSource {
  source_id: string;
  label: string;
  description: string;
  path: string;
  available: boolean;
  game_count: number;
  generated_at: string;
  source_index?: string;
  source_report?: string;
}

export interface ReviewSourcesResponse {
  sources: ReviewSource[];
  default_source: string;
}

export type ReviewStatus = "unreviewed" | "reviewed" | "needs_fix" | "accepted";
export type ReviewSeverity = "none" | "low" | "medium" | "high";

export interface ReviewAnnotation {
  source_id: string;
  game_id: string;
  status: ReviewStatus;
  severity: ReviewSeverity;
  reviewer: string;
  tags: string[];
  note: string;
  created_at: string;
  updated_at: string;
}

export interface ReviewAnnotationPayload {
  status: ReviewStatus;
  severity: ReviewSeverity;
  reviewer: string;
  tags: string[];
  note: string;
}

export interface ReviewAnnotationsResponse {
  schema_version: string;
  annotations: ReviewAnnotation[];
}

export interface ExperimentDecisionSummary {
  status?: string;
  adoption_allowed_by_gate?: boolean;
  auto_adopt?: boolean;
  recommended_action?: string;
  [key: string]: unknown;
}

export interface ExperimentDecisionSide {
  label?: string;
  report_file?: string;
  template_id?: string;
  status?: string;
  game_count?: number;
  completed_game_count?: number;
  comparison_eligible_games?: number;
  high_priority_review_games?: number;
  provider_names?: string[];
  model_names?: string[];
  is_smoke?: boolean;
  [key: string]: unknown;
}

export interface ExperimentDecisionGate {
  ok?: boolean;
  eligible_balance?: number;
  baseline?: ExperimentDecisionSide;
  candidate?: ExperimentDecisionSide;
  failures?: string[];
  warnings?: string[];
  next_actions?: string[];
  [key: string]: unknown;
}

export interface ExperimentDecisionMetricDelta {
  metric: string;
  baseline: number;
  candidate: number;
  delta: number;
  relative_delta_percent?: number;
}

export interface ExperimentDecisionWinnerDelta {
  baseline: number;
  candidate: number;
  delta: number;
}

export interface ExperimentDecisionRoleDelta {
  role: string;
  metric: string;
  baseline: number;
  candidate: number;
  delta: number;
  relative_delta_percent?: number;
  is_rate?: boolean;
}

export interface ExperimentDecisionHighSignalDeltas {
  metrics?: ExperimentDecisionMetricDelta[];
  winner_counts?: Record<string, ExperimentDecisionWinnerDelta>;
  role_diagnostics?: ExperimentDecisionRoleDelta[];
}

export interface ExperimentDecisionResponse {
  path: string;
  available: boolean;
  generated_at: string;
  schema_version?: string;
  decision?: ExperimentDecisionSummary;
  gate?: ExperimentDecisionGate;
  high_signal_deltas?: ExperimentDecisionHighSignalDeltas;
  manual_checklist?: string[];
  inputs?: Record<string, unknown>;
}

export interface ExperimentDecisionHistoryRow {
  decision_id: string;
  generated_at: string;
  status: string;
  adoption_allowed_by_gate: boolean;
  gate_ok: boolean;
  failure_count: number;
  warning_count: number;
  eligible_balance?: number;
  baseline_label: string;
  candidate_label: string;
  baseline_report: string;
  candidate_report: string;
  archive_dir: string;
  decision_json: string;
  decision_md: string;
}

export interface ExperimentDecisionHistoryResponse {
  path: string;
  available: boolean;
  schema_version?: string;
  generated_at: string;
  decision_count: number;
  latest_decision?: ExperimentDecisionHistoryRow;
  decisions: ExperimentDecisionHistoryRow[];
}

export interface MainlineRuntimeProvider {
  name?: string;
  provider_type?: string;
  default_model?: string;
  key_status?: string;
  is_smoke?: boolean;
}

export interface MainlineOperatorStatus {
  generated_at: string;
  provider?: {
    default_provider?: string;
    provider_count?: number;
    runtime_provider?: MainlineRuntimeProvider;
    placeholder_provider_names?: string[];
  };
  strategy?: {
    strategy_id?: string;
    strategy_version?: string;
    prompt_version?: string;
    memory_mode?: string;
  };
  latest_batch?: {
    run_id?: string;
    status?: string;
    run_mode?: string;
    experiment_id?: string;
    requested_games?: number;
    completed?: number;
    failed?: number;
    timeouts?: number;
    total_llm_tokens?: number;
    max_total_llm_tokens?: number;
  };
  report?: {
    experiment_id?: string;
    status?: string;
    decision?: string;
    completed_game_count?: number;
    required_completed_games?: number;
    comparison_eligible_games?: number;
    high_priority_review_games?: number;
  };
  report_index?: {
    run_count?: number;
    ready_run_count?: number;
    canary_run_count?: number;
    baseline_run_count?: number;
  };
  gates?: {
    backend_running?: boolean;
    real_provider_ready?: boolean;
    canary_collected?: boolean;
    baseline_collected?: boolean;
    latest_batch_active?: boolean;
    latest_report_ready_for_comparison?: boolean;
    has_archived_runs?: boolean;
  };
  warnings?: string[];
  next_actions?: string[];
  ready_for_real_baseline_preflight?: boolean;
}

export interface ProjectStatusResponse {
  path: string;
  available: boolean;
  schema_version?: string;
  generated_at: string;
  phase: string;
  complete: boolean;
  ready_for_real_baseline_preflight: boolean;
  ready_for_candidate_ab: boolean;
  blockers?: string[];
  next_actions?: string[];
  important_artifacts?: string[];
  handoff?: {
    current_blockers?: string[];
    next_actions?: string[];
    important_artifacts?: string[];
  };
  handoff_bundle?: {
    available?: boolean;
    safe_to_share?: boolean;
    manifest?: string;
    generated_at?: string;
    output_dir?: string;
    readme?: string;
    copied_count?: number;
    missing_count?: number;
    status_summary?: Record<string, unknown>;
    share_check?: {
      ok?: boolean;
      checked_files?: number;
      issue_count?: number;
      issues?: Array<{
        path?: string;
        reason?: string;
      }>;
    };
    error?: string;
  };
  handoff_bundle_generation?: {
    ok?: boolean;
    generated_at?: string;
    stdout?: string;
  };
  handoff_bundle_verify?: {
    ok?: boolean;
    checked_at?: string;
    manifest?: string;
    checked_files?: number;
    expected_files?: number;
    share_ok?: boolean;
    exit_code?: number;
    failures?: string[];
    stderr?: string;
  };
  report_index?: {
    run_count?: number;
    ready_run_count?: number;
    experiment_count?: number;
  };
  decision_index?: {
    decision_count?: number;
  };
  refresh?: {
    ok?: boolean;
    refreshed_at?: string;
    stdout?: string;
  };
  local_config_write?: {
    ok?: boolean;
    generated_at?: string;
    force?: boolean;
    use_local_pricing?: boolean;
    pricing_file?: string;
    pricing_attached?: boolean;
    pricing_skipped_reason?: string;
    written_count?: number;
    skipped_count?: number;
    config_writes?: Array<{
      path?: string;
      written?: boolean;
      skipped?: boolean;
      reason?: string;
    }>;
    stdout?: string;
  };
  pricing?: {
    example_file?: string;
    example_exists?: boolean;
    local_file?: string;
    local_exists?: boolean;
    needs_review?: boolean;
    usable_for_runs?: boolean;
    price_count?: number;
    review_reason?: string;
    note?: string;
  };
  pricing_init?: {
    ok?: boolean;
    initialized_at?: string;
    force?: boolean;
    written?: boolean;
    skipped?: boolean;
    reason?: string;
    local_file?: string;
    example_file?: string;
    note?: string;
  };
  strategy_install?: {
    ok?: boolean;
    installed_at?: string;
    source_file?: string;
    target_file?: string;
    stdout?: string;
    active_strategy?: {
      file?: string;
      exists?: boolean;
      error?: string;
      strategy_id?: string;
      strategy_version?: string;
      prompt_version?: string;
      memory_mode?: string;
    };
  };
  baseline_preflight?: {
    ok?: boolean;
    exit_code?: number | null;
    checked_at?: string;
    config?: string;
    config_exists?: boolean;
    timed_out?: boolean;
    stdout?: string;
    stderr?: string;
    output_tail?: string;
  };
  result_gate_check?: {
    kind?: "canary" | "baseline" | string;
    ok?: boolean;
    exit_code?: number | null;
    checked_at?: string;
    timed_out?: boolean;
    stdout?: string;
    stderr?: string;
    output_tail?: string;
  };
  run_plan?: {
    status?: string;
    safe_to_run_now?: boolean;
    immediate_next_command?: string;
    blocker_count?: number;
    command_count?: number;
    commands?: Array<{
      id?: string;
      title?: string;
      command?: string;
      runnable_now?: boolean;
      purpose?: string;
    }>;
    canary_gate?: {
      ok?: boolean;
      failure_count?: number;
      warning_count?: number;
      report_file?: string;
      summary?: {
        completed_game_count?: number;
        comparison_eligible_games?: number;
        high_priority_review_games?: number;
        failed?: number;
        timeouts?: number;
      };
    };
    baseline_gate?: {
      ok?: boolean;
      failure_count?: number;
      warning_count?: number;
      report_file?: string;
      required_status?: string;
      required_completed_games?: number;
      required_eligible_games?: number;
      summary?: {
        completed_game_count?: number;
        comparison_eligible_games?: number;
        high_priority_review_games?: number;
        failed?: number;
        timeouts?: number;
      };
    };
    candidate_plan?: {
      ready?: boolean;
      strategy_id?: string;
      strategy_version?: string;
      strategy_file?: string;
      experiment_file?: string;
      experiment_id?: string;
      provider?: string;
      provider_type?: string;
      model?: string;
      pricing_file?: string;
      max_estimated_cost_usd?: number | null;
      max_total_llm_tokens?: number | null;
      baseline_report?: string;
      candidate_report_placeholder?: string;
    };
    provider_target?: {
      name?: string;
      provider_type?: string;
      model?: string;
      source?: string;
    };
    local_configs?: {
      canary?: string;
      baseline?: string;
      canary_status?: ProjectStatusLocalConfig;
      baseline_status?: ProjectStatusLocalConfig;
    };
  };
}

export interface ProjectStatusLocalConfig {
  path?: string;
  exists?: boolean;
  error?: string;
  experiment_id?: string;
  expected_provider?: string;
  expected_provider_type?: string;
  expected_model?: string;
  variable_provider?: string;
  variable_model?: string;
  pricing_file?: string;
  pricing_exists?: boolean;
  max_estimated_cost_usd?: number | null;
  max_total_llm_tokens?: number | null;
}

export interface ReviewOverview {
  winner_counts?: Record<string, number>;
  completed_game_rate?: number;
  avg_rounds?: number;
  avg_events_per_game?: number;
  avg_speeches_per_game?: number;
  total_public_speech_chars?: number;
  avg_public_speech_chars?: number;
  avg_speeches_per_player?: number;
  avg_votes_per_game?: number;
  avg_vote_participation_rate?: number;
  avg_votes_per_player?: number;
  avg_wolf_chats_per_game?: number;
  avg_wolf_chat_participation_rate?: number;
  avg_llm_calls_per_game?: number;
  total_llm_calls?: number;
  total_llm_tokens?: number;
  avg_llm_tokens_per_game?: number;
  total_llm_latency_ms?: number;
  avg_llm_latency_ms?: number;
  avg_llm_calls_per_speech?: number;
  avg_public_speech_chars_per_1k_tokens?: number;
  avg_llm_tokens_per_public_speech_char?: number;
  estimated_llm_cost_usd?: number | null;
  llm_cost_available_games?: number;
  sample_size_note?: string;
  [key: string]: unknown;
}

export interface ReviewReadiness {
  status?: string;
  decision?: string;
  required_completed_games?: number;
  game_count?: number;
  completed_game_count?: number;
  comparison_eligible_games?: number;
  comparison_ineligible_games?: number;
  high_priority_review_games?: number;
  medium_priority_review_games?: number;
  top_review_reasons?: Array<{ reason: string; count: number }>;
  comparison_eligible_game_ids?: string[];
  high_priority_review_game_ids?: string[];
  [key: string]: unknown;
}

export interface ReviewFilters {
  experiments: string[];
  families: string[];
  prompts: string[];
  strategies: string[];
  memory_modes: string[];
  winners: string[];
  flags: string[];
}

export interface ReviewQualityFlag {
  flag: string;
  count: number;
  game_ids: string[];
}

export interface ReviewLoadError {
  source?: string;
  game_id?: string;
  error: string;
}

export interface ReviewPlayer {
  name: string;
  role: string;
  faction: string;
  status: string;
  provider: string;
  model: string;
}

export interface ReviewEvent {
  index: number;
  round: number;
  phase: string;
  type: string;
  visibility: string;
  actor: string;
  target: string;
  text: string;
  private_thought: string;
}

export interface ReviewKeyMoment {
  event_index: number;
  round: number;
  phase: string;
  type: string;
  label: string;
  importance: "high" | "medium" | "low" | string;
  visibility: string;
  actor: string;
  target: string;
  summary: string;
  private_thought: string;
}

export interface ReviewGame {
  game_id: string;
  source: string;
  normalized_file: string;
  game_family: string;
  experiment_id: string;
  prompt_version: string;
  strategy_version: string;
  memory_mode: string;
  winner: string;
  rounds: number;
  player_count: number;
  event_count: number;
  speech_count: number;
  public_speech_chars?: number;
  avg_public_speech_chars?: number;
  vote_count: number;
  vote_participation_rate?: number;
  wolf_chat_count: number;
  wolf_chat_participation_rate?: number;
  llm_call_count: number;
  llm_total_tokens: number;
  llm_avg_latency_ms: number;
  public_speech_chars_per_1k_tokens?: number | null;
  llm_estimated_cost_usd?: number | null;
  comparison_eligible?: boolean;
  review_priority?: string;
  review_reasons?: string[];
  flags: string[];
  players: ReviewPlayer[];
  events: ReviewEvent[];
  key_moments?: ReviewKeyMoment[];
}

export interface ReviewDashboardData {
  schema_version: string;
  generated_at: string;
  source_index: string;
  source_report: string;
  overview: ReviewOverview;
  readiness?: ReviewReadiness;
  recommendations: string[];
  experiment: Record<string, unknown>;
  batch_run: Record<string, unknown>;
  game_count: number;
  quality_flags: ReviewQualityFlag[];
  load_errors: ReviewLoadError[];
  filters: ReviewFilters;
  games: ReviewGame[];
  source_meta?: ReviewSource;
}
