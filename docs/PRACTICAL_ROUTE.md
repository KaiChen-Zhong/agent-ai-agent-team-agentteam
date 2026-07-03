# Practical Route

## Decision

Do not rebuild a Werewolf AgentTeam system from scratch.

The broader product target for personal and small-team usage is documented in [FINAL_GOAL_AND_SMALL_TEAM_ROADMAP.md](FINAL_GOAL_AND_SMALL_TEAM_ROADMAP.md).
Benchmark adapter details are documented in [BENCHMARK_ADAPTERS.md](BENCHMARK_ADAPTERS.md).
The local review workflow is documented in [REVIEW_WORKFLOW.md](REVIEW_WORKFLOW.md).

Use the deployed systems as follows:

| Role | Primary Choice | Reason |
| --- | --- | --- |
| Main Chinese Werewolf product base | `repos/yizhang-werewolf-ai` | Already has FastAPI, React UI, game setup, replay, provider settings, agent memory, and SSE-oriented game flow. |
| UI/interaction reference | `repos/wolfcha` | More polished product UI and game feel, but it has heavier Supabase/provider coupling. |
| Social-deduction benchmark | `repos/Avalon-LLM`, `repos/KylJin-Werewolf`, `repos/kano-aiwolf-nlp-server` | Good for evaluation, self-play protocols, and research comparisons. |
| Agent-team framework reference | `repos/agentscope` | Useful for service/team concepts, not a Werewolf rules engine. |
| Legacy/reference implementations | `repos/werewolf_ai_agents`, `repos/werewolf-template`, Java AIWolf repos | Useful as implementation references; not the main product base. |

## Target Architecture

```mermaid
flowchart LR
  UI["React UI\nrepos/yizhang-werewolf-ai/frontend"] --> API["FastAPI API\nrepos/yizhang-werewolf-ai/backend"]
  API --> Engine["Werewolf GameManager\nroles, phases, votes, skills"]
  API --> Memory["Agent Memory\nlessons, role summaries"]
  API --> Providers["LLM Provider Registry\nOpenAI-compatible / Claude-compatible"]
  Providers --> Models["LLM APIs or local gateways"]

  Bench["Benchmarks\nONUW / Avalon / AIWolf"] --> Reports["Evaluation Reports"]
  Engine --> Reports
  Memory --> Reports
  Reports --> Decisions["Model / prompt / framework decisions"]
  Reports --> Review["Review Center\nstatic HTML + yizhang UI route"]

  Frameworks["Optional Framework Layer\nLangGraph / OpenAI Agents SDK / AgentScope"] -. only if needed .-> Engine
```

## What To Build Next

1. Stabilize the mainline:
   - Keep `yizhang-werewolf-ai` as the runnable product base.
   - Keep provider settings explicit and reproducible.
   - Use `tools/workspace_health.py` before and after changes.

2. Add evaluation instead of rewriting rules:
   - Export game logs from `yizhang-werewolf-ai/backend/data/games`.
   - Normalize logs into `agentteam.normalized_game.v1`.
   - Generate Markdown/JSON evaluation reports.
   - Collect sequential baseline batches through the existing backend API.
   - Use experiment configs for reproducible personal/small-team runs.
   - Propagate experiment variables into normalized logs and reports.
   - Compare two experiment reports before changing the default strategy or model.
   - Generate a local review dashboard for flagged-game inspection.
   - Use the yizhang `/review` route as the daily product entry for small-team review.
   - Store human review annotations separately from normalized logs.
   - Track LLM call count, token usage, latency, and nullable cost estimates for new mainline games.
   - Use a local model pricing file when cost should influence model or prompt decisions.
   - Install a versioned strategy pack before baseline collection so prompt/strategy changes are traceable.
   - Compare against ONUW / Avalon / AIWolf results after the mainline has enough completed games.

3. Add framework integration only where it creates value:
   - LangGraph: replace or wrap the game phase controller if explicit graph state is required.
   - OpenAI Agents SDK: replace individual player decision calls if tracing, sessions, guardrails, or tools are required.
   - AgentScope: use for service/team deployment patterns, not for core Werewolf rules.

4. Avoid for now:
   - Rewriting the full game engine.
   - Maintaining multiple product UIs.
   - Mixing all frameworks into the runtime at once.

## Near-Term Deliverables

| Deliverable | Status |
| --- | --- |
| Mainline backend/frontend scripts | Done |
| Mainline provider template | Done: `configs/yizhang-settings.example.json` |
| Unified workspace health check | Done: `tools/workspace_health.py` |
| Benchmark repos deployed | Done |
| Log normalizer | Done: `tools/normalize_yizhang_logs.py` |
| Evaluation report generator | Done: `tools/generate_evaluation_report.py` |
| Mainline baseline batch runner | Done: `tools/run_mainline_batch.py` |
| Batch checkpoint/resume | Done: progress checkpointing + `--resume artifacts/batch_runs/latest.json` |
| Experiment config support | Done: baseline and canary configs under `configs/experiments/` |
| Baseline preflight gate | Done: `scripts/check-mainline-baseline-ready.sh` + batch policy fields |
| Canary result gate | Done: `scripts/check-real-canary-result.sh` blocks baseline until the latest real canary has valid logs, archive files, and memory snapshots |
| Baseline result gate | Done: `scripts/check-real-baseline-result.sh` blocks candidate A/B until the latest real baseline is ready_for_comparison with valid archive and memory snapshots |
| Provider connectivity test | Done: `/api/settings/providers/{name}/test`, Settings UI button, `scripts/test-mainline-provider.sh`, batch `provider_test_before` |
| Local smoke review cycle | Done: `scripts/run-local-smoke-review-cycle.sh` runs a no-key backend smoke batch, evaluation, archive, project status, handoff generation, and handoff verification |
| Real preflight cycle | Done: `scripts/run-real-preflight-cycle.sh` configures or reuses a real provider, starts backend if needed, writes local canary/baseline configs, tests provider connectivity, and runs baseline dry-run preflight without collecting games |
| Real canary cycle | Done: `scripts/run-real-canary-cycle.sh` runs real preflight, collects the one-game 9p_hunter canary, checks the canary gate, refreshes status, and verifies handoff |
| Mainline operator status | Done: `scripts/mainline-status.sh` summarizes provider, configs, latest batch, readiness, and next actions |
| Real mainline run plan | Done: `scripts/prepare-real-mainline-run.sh` writes next-step canary/baseline/candidate A/B plan and optional `.local.json` configs |
| Batch budget guard | Done: `max_total_llm_tokens` and pricing-backed `max_estimated_cost_usd` in `tools/run_mainline_batch.py` |
| Experiment metadata propagation | Done: normalized logs and reports include experiment variables |
| Experiment comparison report | Done: `tools/compare_evaluation_reports.py` with key-role diagnostic deltas |
| Experiment artifact archive | Done: `tools/archive_evaluation_artifacts.py` + automatic batch archive after successful evaluation |
| Cross-run report index | Done: `tools/generate_report_index.py` + `artifacts/report_index` Markdown/JSON/CSV with key-role diagnostic fields |
| Static review dashboard | Done: `tools/generate_review_dashboard.py` |
| Product Review Center | Done: `repos/yizhang-werewolf-ai/frontend/src/components/Review/ReviewCenter.tsx` + `/api/review`, including project status, operator status, handoff generation/verification, latest decision artifact panel, decision history, and A/B delta summaries |
| Key moment timeline | Done: dashboard `key_moments` + `/review` timeline panel |
| Local review annotations | Done: `/api/review/annotations/*` + `backend/data/review_annotations.json` |
| LLM telemetry pipeline | Done: runtime `llm_calls`, normalized metrics, evaluation overview, Review Center metric cards |
| Model pricing config | Done: `configs/model_pricing.example.json` + `--pricing` normalization/evaluation path |
| Strategy pack baseline | Done: `configs/agent_strategy.baseline.v1.json`, runtime `agent_strategy`, `/api/settings/strategy` |
| Strategy A/B scaffold | Done: `scripts/scaffold-strategy-experiment.sh` creates a candidate strategy pack + experiment config |
| Experiment memory isolation | Done: batch runner before/after memory snapshots + optional pre-run reset |
| Behavior/efficiency metrics | Done: speech length, vote participation, wolf-chat participation, chars per 1k tokens |
| Key-role diagnostics | Done: first-pass seer, witch, and hunter diagnostics in report + Review Center |
| Experiment readiness gate | Done: per-game `comparison_eligible`, report-level `readiness`, Review Center gate cards, `scripts/check-evaluation-readiness.sh` |
| Experiment decision artifact | Done: `scripts/generate-experiment-decision.sh` combines gate, deltas, diagnostics, manual checklist, and indexed history |
| Project status report | Done: `scripts/generate-project-status.sh` creates a handoff report from status, report index, and decision index |
| Local handoff bundle | Done: `scripts/generate-handoff-bundle.sh` creates `artifacts/handoff/latest` with status, run plan, report index, latest decision, annotations, workflow docs, a share check, and file hashes while omitting local provider secrets |
| Handoff verification | Done: `scripts/verify-handoff-bundle.sh` verifies handoff file sizes, SHA-256 hashes, and share-check status |
| First benchmark adapter | Done: `tools/normalize_onuw_logs.py` |
| Optional LangGraph/OpenAI Agents adapter | Later, after log/eval baseline |

## Current Data Baseline

Use these commands from the workspace root:

```bash
./scripts/run-local-smoke-review-cycle.sh
./scripts/mainline-status.sh
./scripts/check-health.sh
./scripts/install-mainline-strategy.sh configs/agent_strategy.baseline.v1.json
./scripts/install-smoke-provider.sh
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_6p_smoke.example.json
./scripts/prepare-real-mainline-run.sh
./scripts/run-real-preflight-cycle.sh
./scripts/normalize-mainline-logs.sh
./scripts/evaluate-mainline.sh
./scripts/check-evaluation-readiness.sh
./scripts/archive-evaluation.sh
./scripts/generate-report-index.sh
cp configs/model_pricing.example.json configs/model_pricing.local.json
./scripts/evaluate-mainline.sh --pricing configs/model_pricing.local.json
./scripts/generate-review-dashboard.sh
./scripts/evaluate-onuw-benchmark.sh
./scripts/check-evaluation-readiness.sh --report artifacts/onuw_evaluation_report/report.json
./scripts/archive-evaluation.sh --report-dir artifacts/onuw_evaluation_report --dashboard-dir artifacts/onuw_review_dashboard --experiment-id onuw_benchmark
./scripts/generate-report-index.sh
./scripts/check-mainline-baseline-ready.sh
./scripts/run-real-canary-cycle.sh
./scripts/run-mainline-canary.sh configs/experiments/mainline_9p_hunter_canary.local.json
./scripts/check-real-canary-result.sh
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_baseline.example.json --dry-run
./scripts/generate-handoff-bundle.sh
./scripts/verify-handoff-bundle.sh artifacts/handoff/latest
```

`scripts/run-local-smoke-review-cycle.sh` is the shortest no-key personal/small-team self-check: it starts the backend if needed, installs the Smoke Local provider and baseline strategy, runs the 6-player smoke config, evaluates and archives the result, refreshes project status, generates a handoff bundle, verifies it, then stops any backend it started. It restores the previous default provider when one existed before the run.

`scripts/run-real-preflight-cycle.sh` is the shortest real-provider pre-sampling check. It uses `MAINLINE_API_KEY` by default to configure `OpenAI Compatible / gpt-4.1-mini`, or reuses an already configured non-smoke default provider. It does not collect canary or baseline games; it stops after provider connectivity and baseline dry-run preflight pass.

`scripts/run-real-canary-cycle.sh` is the shortest real canary path. It starts the backend if needed, runs the real preflight cycle, runs the pinned canary config, checks `check-real-canary-result.sh`, refreshes project status, regenerates the handoff bundle, and verifies the bundle. It stops before canary collection if the real provider preflight fails.

The log normalizer reads `repos/yizhang-werewolf-ai/backend/data/games` and writes `artifacts/normalized_logs/index.json`.
The normalized schema is documented in [NORMALIZED_LOG_SCHEMA.md](NORMALIZED_LOG_SCHEMA.md).
The evaluation report generator writes `artifacts/evaluation_report/report.md` and `artifacts/evaluation_report/report.json`.
The review dashboard generator writes `artifacts/review_dashboard/index.html` and `artifacts/review_dashboard/dashboard.json`.
Each dashboard game record includes a `key_moments` list for fast review of votes, night actions, eliminations, and representative reasoning.
The yizhang UI exposes the same mainline and ONUW dashboard JSON through `/review`, backed by `/api/review/*` endpoints; `/api/review/project-status` exposes the generated handoff status plus real run-plan, canary-gate, and baseline-gate summary, `/api/review/handoff/generate` and `/api/review/handoff/verify` wrap the local handoff scripts, `/api/review/operator-status` exposes baseline readiness, `/api/review/decision` exposes the latest experiment decision artifact, and `/api/review/decision-history` exposes the indexed decision trail.
Human review annotations are stored in `repos/yizhang-werewolf-ai/backend/data/review_annotations.json` and are intentionally kept out of normalized logs and evaluation reports.
New mainline games record strategy metadata under `agent_strategy` and LLM telemetry under `llm_calls`; normalized metrics and reports expose prompt/strategy/memory versions, behavior metrics, token-efficiency metrics, key-role diagnostics, readiness gates, call count, token totals, latency, and nullable cost estimates. Cost remains `null` unless normalization receives `--pricing configs/model_pricing.local.json`. Review Center only auto-attaches the local pricing file after it no longer contains example markers.
The baseline config snapshots current Agent memories, clears them before collection, and snapshots learned memories after the batch. This makes the first real baseline a clean-start long-term-memory run rather than a continuation of smoke data.
The baseline config also sets a token guard so a long run stops before launching another game after cumulative tokens hit the configured limit. Add a real `pricing_file` and `max_estimated_cost_usd` when cost needs to be capped directly.
The ONUW adapter writes `artifacts/normalized_onuw_logs`, `artifacts/onuw_evaluation_report`, and `artifacts/onuw_review_dashboard`.
The baseline batch runner writes `artifacts/batch_runs/latest.json` throughout real runs. If a long run is interrupted, resume it with `./scripts/run-mainline-batch.sh --resume artifacts/batch_runs/latest.json`.
Successful evaluated batch runs are archived under `artifacts/reports/<experiment_id>/<run_id>/` for later comparison and review.
The cross-run index is written to `artifacts/report_index/index.md`, `artifacts/report_index/index.json`, and `artifacts/report_index/runs.csv`; it includes compact seer, witch, and hunter diagnostic fields for historical scanning.
Experiment configs are documented in [EXPERIMENTS.md](EXPERIMENTS.md).
Experiment comparison reports are generated with `scripts/compare-experiments.sh` and include key-role diagnostic deltas alongside overview and group deltas.
Experiment adoption gates are checked with `scripts/check-comparison-readiness.sh` before reading comparison deltas.
Experiment decision artifacts are generated with `scripts/generate-experiment-decision.sh` for team review and archival.
Small-team handoff bundles are generated with `scripts/generate-handoff-bundle.sh` and written to `artifacts/handoff/latest`; they intentionally omit provider settings and `.local.json` experiment configs, and `manifest.json` records whether the share check passed plus file sizes and SHA-256 hashes for copied and generated files. Verify the bundle with `scripts/verify-handoff-bundle.sh artifacts/handoff/latest`.

`Smoke Local` is available for no-key end-to-end plumbing checks. It must not be treated as model-quality evidence; real prompt/model decisions still require a real provider and a report that passes readiness.
The real baseline preflight rejects `Smoke Local`, placeholder keys, and missing keys by default. Run `./scripts/check-mainline-baseline-ready.sh` before collecting baseline samples.
Baseline preflight also runs a minimal JSON provider test when `provider_test_before` is enabled in the experiment config.

## Practical Decision Gate

Do not add LangGraph, OpenAI Agents SDK, or AgentScope into the gameplay path until the report has enough completed games to expose a baseline.

Minimum useful baseline:

- 10 completed games for smoke-level comparison.
- 30+ completed games before comparing providers or prompt variants.
- `readiness.status` should be `ready_for_comparison` before acting on A/B deltas.
- `./scripts/check-evaluation-readiness.sh` should pass for every report used in comparison.
- `./scripts/check-comparison-readiness.sh` should pass for the report pair before accepting a candidate.
- Provider and model metadata populated for every AI player.
- No `no_events`, `no_speeches`, or `no_votes` quality flags in games used for comparison.

Recommended baseline command after the backend is running and real keys are configured:

```bash
./scripts/mainline-status.sh
./scripts/run-real-canary-cycle.sh
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_baseline.local.json --strategy-pack configs/agent_strategy.baseline.v1.json
./scripts/check-real-baseline-result.sh
```

The same pre-run state is visible in the yizhang `/review` Project Status panel. The Provider Setup form saves one local OpenAI-compatible default provider without running a model call. `Run Setup Checks` runs the short setup sequence without starting sample collection: pricing init, baseline strategy install, local canary/baseline config write, provider test when a real configured provider exists, and baseline preflight after the real provider and local baseline config are ready. `Generate Handoff` writes `artifacts/handoff/latest` for small-team review, intentionally omits provider settings and `.local.json` experiment files, and shows whether the share check passed. `Verify Handoff` reruns the manifest hash and share-check verification. `Refresh` regenerates status artifacts, `Init Pricing` creates the local pricing template for cost estimates, `Install Strategy` reinstalls the baseline strategy pack, `Write Configs` runs the local config generation path for canary/baseline configs after a real provider target is available and attaches `configs/model_pricing.local.json` only after it has been customized away from the example template, `Test Provider` runs the minimal runtime provider connectivity check, `Run Preflight` runs the baseline readiness check before real sample collection, and `Check Canary` / `Check Baseline` rerun the archived-result gates without starting new games.

First strategy A/B candidate after baseline:

```bash
./scripts/prepare-real-mainline-run.sh
./scripts/scaffold-strategy-experiment.sh \
  --strategy-id evidence_first \
  --strategy-version evidence_first.v1 \
  --provider "OpenAI Compatible" \
  --provider-type openai_compatible \
  --model "gpt-4.1-mini" \
  --pricing configs/model_pricing.local.json \
  --max-estimated-cost-usd 5
./scripts/install-mainline-strategy.sh configs/strategies/agent_strategy.evidence_first.v1.json
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_evidence_first.v1.example.json --dry-run
```

`prepare-real-mainline-run.sh` includes the same provider/model target in its candidate scaffold command when the target is known. For prompt or strategy A/B, keep provider and model identical between baseline and candidate; otherwise the comparison is a model/provider test, not a strategy test.
