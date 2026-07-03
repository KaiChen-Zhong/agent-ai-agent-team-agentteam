# Experiment Configs

Experiment configs make baseline runs reproducible for personal and small-team workflows.

Default example:

```bash
cp configs/experiments/mainline_9p_hunter_baseline.example.json configs/experiments/mainline_9p_hunter_baseline.local.json
cp configs/experiments/mainline_9p_hunter_canary.example.json configs/experiments/mainline_9p_hunter_canary.local.json
```

Preferred real-run preparation:

```bash
export MAINLINE_API_KEY="replace-with-your-real-key"
./scripts/run-real-preflight-cycle.sh
```

This is the shortest real-provider pre-sampling path. It configures or reuses a real default provider, starts the backend if needed, installs the baseline strategy, writes provider-pinned canary/baseline `.local.json` configs, runs the provider JSON connectivity test, and runs baseline dry-run preflight. It does not collect canary or baseline games.

Manual real-run preparation:

```bash
./scripts/prepare-real-mainline-run.sh
./scripts/prepare-real-mainline-run.sh \
  --provider "OpenAI Compatible" \
  --provider-type openai_compatible \
  --model gpt-4.1-mini \
  --write-local-configs
```

The first command writes `artifacts/run_plans/real_mainline/plan.md` and `plan.json` from the current runtime state. The second form writes `.local.json` canary/baseline configs pinned to the intended provider and model. It will not write a Smoke Local target unless you explicitly pass one.

Configure the backend default provider for a real baseline:

```bash
MAINLINE_API_KEY="replace-with-your-key" ./scripts/configure-mainline-provider.sh \
  --name "OpenAI Compatible" \
  --provider-type openai_compatible \
  --base-url "https://api.openai.com/v1" \
  --models "gpt-4.1-mini" \
  --api-key-env MAINLINE_API_KEY \
  --set-default
```

Use `--api-key-stdin` instead of `--api-key-env` if you prefer piping a secret from a local password manager.

No-key smoke example:

```bash
./scripts/install-smoke-provider.sh
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_6p_smoke.example.json
```

Smoke Local uses deterministic local JSON responses. It is useful for validating the runtime, logs, evaluation, archive, and report index without external API keys. Do not use smoke runs as model-quality or strategy-quality evidence.

Dry-run a config without starting games:

```bash
./scripts/mainline-status.sh
./scripts/prepare-real-mainline-run.sh
./scripts/install-mainline-strategy.sh configs/agent_strategy.baseline.v1.json
./scripts/test-mainline-provider.sh
./scripts/check-mainline-baseline-ready.sh
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_baseline.local.json --dry-run
```

`mainline-status.sh` is the low-cost operator view: it summarizes the default provider, canary/baseline configs, latest batch result, latest report readiness, archived run counts, and next commands. It does not call a real model unless `--provider-test` is supplied.
`test-mainline-provider.sh` runs a minimal JSON LLM call against the backend default provider. `check-mainline-baseline-ready.sh` runs local secret checks plus batch preflight; when `provider_test_before` is enabled, that preflight also tests the runtime provider. It should pass before collecting the 10-game `9p_hunter` baseline.

Run the one-game real-provider canary before spending a full baseline budget:

```bash
./scripts/run-real-canary-cycle.sh
```

Manual canary commands:

```bash
./scripts/run-mainline-canary.sh configs/experiments/mainline_9p_hunter_canary.local.json
./scripts/check-real-canary-result.sh
```

The canary uses the same non-smoke provider policy as the baseline, snapshots and resets memory, evaluates the result, and archives artifacts. Treat it as a wiring, cost, and log-quality check only; one game is not comparison evidence. `run-real-canary-cycle.sh` runs preflight, collection, gate check, status refresh, handoff generation, and handoff verification. `check-real-canary-result.sh` is the hard gate before the 10-game baseline; it rejects smoke/no-key reports, missing archives, missing memory snapshots, failed/time-out games, high-priority quality issues, and non-`9p_hunter` reports.

Run the configured experiment:

```bash
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_baseline.local.json
./scripts/check-real-baseline-result.sh
```

`check-real-baseline-result.sh` is the hard gate before candidate A/B work. It requires the latest `mainline_9p_hunter_baseline_v1` archive to be non-smoke, `9p_hunter`, complete, `ready_for_comparison`, memory-isolated, and free of failed/time-out games or high-priority review samples.

CLI arguments override config values, so a small smoke run can reuse the same file:

```bash
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_baseline.local.json --games 2
```

Optional model pricing:

```bash
cp configs/model_pricing.example.json configs/model_pricing.local.json
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_baseline.local.json --strategy-pack configs/agent_strategy.baseline.v1.json --pricing configs/model_pricing.local.json
```

Use `configs/model_pricing.local.json` for current provider/model prices. Do not treat the example values as real pricing.

## Fields

| Field | Meaning |
| --- | --- |
| `experiment_id` | Stable id used in batch and evaluation reports. |
| `description` | Human-readable purpose. |
| `owner` | Person or small team responsible for interpreting results. |
| `tags` | Search/grouping labels. |
| `base_url` | yizhang backend API base URL. |
| `template_id` | Game template passed to quick-start. |
| `games` | Number of sequential games. |
| `run_mode` | Preflight policy mode. Use `smoke` only for no-key plumbing runs; use `baseline` for accepted baseline data and `candidate` for real A/B candidate data. |
| `expected_provider` | Optional exact backend default provider name required by quick-start. Leave empty when the local default provider is the explicit run variable. |
| `expected_provider_type` | Optional required provider type, such as `claude`, `openai_compatible`, or `smoke_local`. |
| `expected_model` | Optional exact default model required for quick-start. |
| `allow_smoke_provider` | Whether the batch runner may use `smoke_local` as the backend default. Baseline configs should keep this `false`. |
| `allow_placeholder_keys` | Whether placeholder-looking API keys may pass preflight. Baseline configs should keep this `false`. |
| `allow_missing_provider_key` | Whether a non-smoke provider may pass with an empty key, only for trusted local no-key gateways. Baseline configs should keep this `false`. |
| `provider_test_before` | Whether to run a minimal provider JSON connectivity test before games start. Baseline configs should keep this `true`. |
| `memory_snapshot_before` | Whether to copy current agent memory JSON files into a per-run snapshot before starting games. |
| `memory_reset_before` | Whether to clear existing agent memory JSON files before starting games. The baseline example enables this after taking a snapshot. |
| `memory_snapshot_after` | Whether to copy agent memory JSON files again after all games finish. |
| `memory_snapshot_root` | Root directory for per-run memory snapshots. Default: `artifacts/memory_snapshots`. |
| `agent_memory_dir` | Agent memory directory, normally `repos/yizhang-werewolf-ai/backend/data/agents`. |
| `max_total_llm_tokens` | Batch-level token guard. If cumulative LLM tokens reach this value after a game, the runner stops before starting another game. Use `0` to disable. |
| `max_estimated_cost_usd` | Batch-level cost guard. Requires `pricing_file` or `--pricing`; stops before the next game when estimated cost reaches this USD value. Use `0` to disable. |
| `step_delay` | Backend per-step delay. |
| `poll_interval` | Batch polling interval. |
| `timeout_seconds` | Per-game timeout. |
| `evaluate` | Whether to run `evaluate-mainline.sh` after the batch. |
| `archive` | Whether to archive successful evaluation artifacts after `evaluate`. Defaults to enabled when evaluation is enabled. |
| `archive_root` | Root directory for immutable per-run report archives. Default: `artifacts/reports`. |
| `resume` | CLI-only path to an interrupted batch result JSON. The runner rechecks backend/provider policy, finalizes any recorded running game, then continues missing games without repeating pre-run memory reset. |
| `strategy_pack_file` | Optional strategy pack JSON expected to be active in the backend. The batch dry-run compares id/version fields with `/api/settings/strategy`. |
| `pricing_file` | Optional local pricing JSON passed into normalization/evaluation when estimating LLM cost. |
| `variables` | Provider/model/prompt/strategy/memory metadata for later comparison. |
| `notes` | Free-form run notes. |

Use `configs/experiments/mainline_6p_smoke.example.json` for plumbing checks and `configs/experiments/mainline_9p_hunter_baseline.example.json` for real baseline collection with actual providers.

The baseline example uses a clean-start memory policy: it snapshots existing agent memories, clears them before the batch, then snapshots the learned memories after the batch. This prevents old smoke or exploratory runs from contaminating the first real baseline while keeping the previous memories recoverable under `artifacts/memory_snapshots/<run_id>/before`.

Baseline preflight rejects accidental smoke or placeholder runs:

```bash
./scripts/check-mainline-baseline-ready.sh
```

Expected pass condition for real data: deployment health passes, the backend is running, the backend default provider is non-smoke, and its key status is `configured`. Unused placeholder provider templates may remain in settings.
With `provider_test_before: true`, the pass condition also includes one successful JSON-mode LLM response from the runtime provider.

Batch run outputs:

- `artifacts/batch_runs/<run_id>.json`
- `artifacts/batch_runs/latest.json`

The batch runner now writes progress checkpoints to both files at run start, after provider/memory setup, after a game id is allocated, after every game finishes, and during evaluation/archive. If the terminal dies after a game has started, resume with:

```bash
./scripts/run-mainline-batch.sh --resume artifacts/batch_runs/latest.json
```

The batch result includes `status`, `resume`, `budget_guard` with cumulative tokens, optional estimated cost, and any early-stop reason. Token guard works whenever runtime logs contain `llm_calls`; cost guard requires a pricing file whose rows match the runtime provider/model.

Evaluation outputs:

- `artifacts/evaluation_report/report.md`
- `artifacts/evaluation_report/report.json`
- `artifacts/review_dashboard/index.html`
- `artifacts/review_dashboard/dashboard.json`

Archive outputs:

- `artifacts/reports/<experiment_id>/<run_id>/report.json`
- `artifacts/reports/<experiment_id>/<run_id>/report.md`
- `artifacts/reports/<experiment_id>/<run_id>/dashboard.json`
- `artifacts/reports/<experiment_id>/<run_id>/review_dashboard.html`
- `artifacts/reports/<experiment_id>/<run_id>/batch_run.json`
- `artifacts/reports/<experiment_id>/<run_id>/memory_snapshots/before/`
- `artifacts/reports/<experiment_id>/<run_id>/memory_snapshots/after/`
- `artifacts/reports/<experiment_id>/<run_id>/normalized_index.json`
- `artifacts/reports/<experiment_id>/<run_id>/manifest.json`
- `artifacts/reports/<experiment_id>/latest.json`

Report index outputs:

- `artifacts/report_index/index.md`
- `artifacts/report_index/index.json`
- `artifacts/report_index/runs.csv`

Project status outputs:

- `artifacts/run_plans/real_mainline/plan.md`
- `artifacts/run_plans/real_mainline/plan.json`
- `artifacts/project_status/status.md`
- `artifacts/project_status/status.json`

The run plan includes canary, baseline, and candidate A/B stages. `run_baseline` is marked runnable only after `check-real-canary-result.sh` would pass. Candidate A/B commands, including the default `evidence_first.v1` scaffold, are marked ready only after `check-real-baseline-result.sh` would pass.

After the mainline app is running, the same dashboard JSON can be reviewed in the product UI at `/review`. The UI currently supports mainline and ONUW sources, categorical filters, search, flagged-only review, player inspection, key-moment timelines, event/private-thought inspection, and local human annotations.

When `run-mainline-batch.sh` runs with `evaluate: true` or `--evaluate`, the batch run path is passed into both normalization and evaluation:

- Matching normalized game logs receive `experiment`, `experiment_variables`, and `batch_run`.
- Runtime `agent_strategy` metadata is normalized from each game log and fills `prompt_version`, `strategy_version`, and `memory_mode` when experiment variables do not provide them.
- If memory snapshots are enabled, the batch result records the before/after snapshot directories and whether memory was reset before collection.
- New mainline logs also carry `llm_calls`; reports aggregate LLM call count, token usage, latency, and nullable cost estimates.
- If `max_total_llm_tokens` or `max_estimated_cost_usd` is configured, the batch runner checks the guard after each completed game and stops before launching the next game when the limit is reached.
- If a run is resumed, pre-run memory snapshot/reset is not repeated when the previous checkpoint already recorded it.
- If `pricing_file` or `--pricing` is supplied, normalization estimates cost from token telemetry. Without pricing, cost fields remain `null`.
- `artifacts/normalized_logs/index.json` records batch and experiment metadata.
- `artifacts/evaluation_report/report.json` records experiment metadata, pricing metadata, and per-game prompt/strategy/memory fields.
- `artifacts/review_dashboard/index.html` provides filters for experiment, prompt, strategy, memory, winner, and quality flags.
- Successful evaluated runs are archived under `artifacts/reports/<experiment_id>/<run_id>/` unless `--no-archive` or `archive: false` is used.
- Archive copies batch memory snapshots into the run directory when the batch result references them.
- `artifacts/report_index/index.md` is refreshed when `archive-evaluation.sh` succeeds; run `./scripts/generate-report-index.sh` to rebuild it from existing archives.
- `evaluate-mainline.sh --batch-run ...` isolates the report to game ids in that batch. Use `normalize-mainline-logs.sh --batch-run ...` directly without `--only-batch-run` only when you intentionally want a workspace-wide index with batch metadata attached to matching games.

Evaluation reports also include a readiness gate:

| Status | Meaning |
| --- | --- |
| `no_data` | No normalized games are available. |
| `smoke_only` | Some samples exist, but fewer than the confidence threshold are comparison-eligible. |
| `needs_review` | Enough games completed, but too many are blocked by quality issues. Review or rerun before comparison. |
| `ready_for_comparison` | At least the configured threshold of games are comparison-eligible. Still inspect representative samples before changing defaults. |

Per-game `comparison_eligible` is strict: missing winner, missing events, missing speeches, missing votes in 5+ player games, missing finish time, or missing provider/model metadata holds the sample out of comparison.

Use the readiness command as the hard gate before comparing or accepting a run:

```bash
./scripts/mainline-status.sh
./scripts/check-evaluation-readiness.sh
./scripts/check-evaluation-readiness.sh --report artifacts/onuw_evaluation_report/report.json
./scripts/check-evaluation-readiness.sh --report artifacts/reports/candidate/<run_id>/report.json --min-eligible 30
```

The command exits `0` only when `readiness.status` is `ready_for_comparison` and enough games are comparison-eligible. Add `--max-high-priority 0` only when the team wants unresolved high-priority review samples to block release decisions.

You can also run the two steps manually:

```bash
./scripts/normalize-mainline-logs.sh --batch-run artifacts/batch_runs/latest.json --only-batch-run --pricing configs/model_pricing.local.json
./scripts/evaluate-mainline.sh --batch-run artifacts/batch_runs/latest.json --pricing configs/model_pricing.local.json
./scripts/archive-evaluation.sh --batch-run artifacts/batch_runs/latest.json
./scripts/generate-report-index.sh
./scripts/prepare-real-mainline-run.sh
./scripts/generate-project-status.sh
```

Pricing matching uses exact `model` when possible, then exact `provider`, with `*` as a wildcard. Supported price keys are `input_per_1m_tokens` plus `output_per_1m_tokens`, or `total_per_1m_tokens` for blended rates.

## Strategy Packs

Strategy packs are local JSON assets that make prompt/strategy changes explicit.

Default baseline:

```bash
configs/agent_strategy.baseline.v1.json
```

Install a pack into the backend before starting or restarting the mainline service:

```bash
./scripts/install-mainline-strategy.sh configs/agent_strategy.baseline.v1.json
./scripts/run-mainline.sh
```

After the backend is running, inspect the active strategy:

```bash
curl http://127.0.0.1:8000/api/settings/strategy
```

For A/B work, copy the baseline pack, change `strategy_id` and `strategy_version`, install it, then run a separate experiment config. Do not compare strategy variants unless the batch dry-run reports the expected active strategy.

The safer path is to scaffold both files together:

```bash
./scripts/scaffold-strategy-experiment.sh \
  --strategy-id evidence_first \
  --strategy-version evidence_first.v1 \
  --description "Require stronger public evidence before accusations." \
  --provider "OpenAI Compatible" \
  --provider-type openai_compatible \
  --model "gpt-4.1-mini" \
  --pricing configs/model_pricing.local.json \
  --max-estimated-cost-usd 5
./scripts/install-mainline-strategy.sh configs/strategies/agent_strategy.evidence_first.v1.json
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_evidence_first.v1.example.json --dry-run
```

The scaffold command copies the baseline strategy directives, updates strategy/prompt/memory metadata, writes a matching experiment config, and refuses to overwrite existing files unless `--overwrite` is supplied. When the baseline was collected on a real provider, pass the same `--provider`, `--provider-type`, `--model`, and pricing/budget options so prompt or strategy A/B does not accidentally compare different model backends. Edit the new strategy pack before collecting candidate data.

## Comparing Experiments

Use `artifacts/report_index/index.md` to find archived report JSON files after each run, then gate and compare them:

```bash
./scripts/check-comparison-readiness.sh \
  --baseline artifacts/reports/baseline/<run_id>/report.json \
  --candidate artifacts/reports/candidate/<run_id>/report.json

./scripts/generate-experiment-decision.sh \
  --baseline artifacts/reports/baseline/<run_id>/report.json \
  --candidate artifacts/reports/candidate/<run_id>/report.json \
  --output artifacts/experiment_decision

./scripts/compare-experiments.sh \
  --baseline artifacts/reports/baseline/<run_id>/report.json \
  --candidate artifacts/reports/candidate/<run_id>/report.json \
  --output artifacts/evaluation_comparison
```

For prompt or strategy A/B, add `--require-same-provider --require-same-model` to the readiness gate. For provider or model comparisons, leave those flags off but keep same-template, non-smoke, readiness, and sample-balance checks enabled.

Decision outputs:

- `artifacts/experiment_decision/decision.md`
- `artifacts/experiment_decision/decision.json`
- `artifacts/experiment_decisions/<decision_id>/decision.md`
- `artifacts/experiment_decisions/<decision_id>/decision.json`
- `artifacts/experiment_decisions/index.json`

Comparison outputs:

- `artifacts/evaluation_comparison/comparison.md`
- `artifacts/evaluation_comparison/comparison.json`

The experiment decision report combines the comparison readiness gate, high-signal metric deltas, key-role diagnostic deltas, and a manual decision checklist. It writes a latest artifact and archives each generated decision into the history index unless `--no-archive` is supplied. It never auto-adopts a candidate. The comparison readiness gate fails on smoke/no-key reports, non-ready reports, insufficient eligible games, or badly imbalanced A/B samples. The comparison report includes readiness status, overview deltas, behavior/efficiency deltas, key-role diagnostic deltas, plus faction, role, provider, model, and player deltas. Treat comparisons with fewer than 10 completed or comparison-eligible games on either side as smoke-level signals.
