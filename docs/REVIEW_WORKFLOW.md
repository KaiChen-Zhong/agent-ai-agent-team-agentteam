# Review Workflow

The Review Center is the product-facing review layer for personal and small-team experiments.

## Purpose

Use it to turn raw game samples into actionable engineering decisions:

- Identify games that should not be used for comparison.
- Mark games that expose prompt, strategy, memory, model, or rule issues.
- Use key moments to jump to votes, night actions, eliminations, and decisive reasoning.
- Check prompt, strategy, and memory versions before comparing samples.
- Check LLM call count, token usage, and latency before comparing model or prompt changes.
- Record concise human conclusions without modifying normalized logs.
- Keep a lightweight local review trail before adding heavier team infrastructure.

## Entry Point

Start the mainline app:

```bash
./scripts/run-mainline.sh
```

Open:

```text
http://127.0.0.1:5173/review
```

For a no-key end-to-end plumbing check before real sample collection, run:

```bash
./scripts/run-local-smoke-review-cycle.sh
```

This starts the backend if needed, runs the Smoke Local 6-player batch, evaluates and archives the result, refreshes project status, generates and verifies the handoff bundle, then stops any backend it started. Smoke output is only environment evidence, not model-quality evidence.

Before real canary or baseline collection, run the real-provider preflight cycle:

```bash
export MAINLINE_API_KEY="replace-with-your-real-key"
./scripts/run-real-preflight-cycle.sh
```

It stops after provider connectivity and baseline dry-run preflight pass; it does not collect games.

For the first real one-game canary, use:

```bash
./scripts/run-real-canary-cycle.sh
```

It runs the same preflight first, then collects the canary, checks the canary gate, refreshes status, and verifies the handoff bundle.

## Data Sources

The Review Center reads generated dashboard JSON:

| Source | Artifact |
| --- | --- |
| mainline | `artifacts/review_dashboard/dashboard.json` |
| ONUW | `artifacts/onuw_review_dashboard/dashboard.json` |

It also reads the latest experiment decision artifact when present:

```text
artifacts/project_status/status.json
artifacts/experiment_decision/decision.json
artifacts/experiment_decisions/index.json
artifacts/handoff/latest/manifest.json
```

Human annotations are stored separately:

```text
repos/yizhang-werewolf-ai/backend/data/review_annotations.json
```

Do not write human conclusions into normalized logs. Normalized logs are experiment evidence; annotations are review interpretation.
Generate a local handoff bundle before a small-team review with `scripts/generate-handoff-bundle.sh` or the `/review` Project Status `Generate Handoff` button. The bundle is written to `artifacts/handoff/latest`, intentionally omits provider settings and `.local.json` experiment files, and records `share_check`, file size, and SHA-256 data for copied and generated files in `manifest.json`. Verify a received bundle with `scripts/verify-handoff-bundle.sh` or the Project Status `Verify Handoff` button.

## Suggested Small-Team Flow

1. Generate or refresh evaluation artifacts.
2. Generate an experiment decision artifact when comparing two reports.
3. Open `/review`.
4. Check the experiment decision panel before interpreting deltas.
5. Filter to flagged games first.
6. Start from the key timeline before opening the full event table.
7. Review 2 to 3 representative games.
8. Mark each reviewed sample as `可采用`, `需修正`, or `已复盘`.
9. Add risk level, tags, and a concise note.
10. Only change prompts, strategies, memory, or model defaults after the evidence is clear.

Before collecting a strategy baseline, install the intended pack:

```bash
./scripts/install-mainline-strategy.sh configs/agent_strategy.baseline.v1.json
```

The Review Center filters use normalized `prompt_version`, `strategy_version`, and `memory_mode`, which are filled from runtime `agent_strategy` metadata and batch experiment variables.

## Key Moments

`tools/generate_review_dashboard.py` writes `key_moments` into each dashboard game record.

Current extracted moment types:

- night kill, day elimination, hunter revenge
- votes
- werewolf chat
- night/private actions
- representative speeches and discussion messages

The Review Center shows these before the full event stream so reviewers can locate likely failure points quickly.

## LLM Telemetry

New mainline games record per-call telemetry under `llm_calls`. Evaluation and Review Center aggregate:

- LLM call count
- prompt/completion/total tokens
- total and average latency
- nullable estimated cost
- public speech characters per 1k tokens
- vote and wolf-chat participation

Estimated cost remains `null` until a pricing source is configured. Do not interpret missing cost as zero cost.

Recommended local setup:

```bash
cp configs/model_pricing.example.json configs/model_pricing.local.json
./scripts/evaluate-mainline.sh --pricing configs/model_pricing.local.json
```

Update `configs/model_pricing.local.json` with current provider prices before using cost in model or prompt decisions. The example file only documents structure. Review Center treats files that still contain example markers as `需校准` and does not attach them to generated experiment configs by default.

## Behavior Metrics

Use behavior metrics to guide review, not to auto-rank agents:

- `avg_public_speech_chars`: whether a strategy produces enough visible reasoning.
- `avg_vote_participation_rate`: whether agents are participating in public decisions.
- `avg_wolf_chat_participation_rate`: whether wolf-side agents coordinate when they have access.
- `avg_public_speech_chars_per_1k_tokens`: whether token spend turns into visible table contribution.
- `role_diagnostics`: first-pass key-role review fields for seer checks, witch night actions, and hunter shots/deaths.

High volume can still be bad play. Always inspect key moments and a few representative games before changing defaults.
Role diagnostics are review aids, not standalone scores. A seer wolf-hit rate, witch poison count, or hunter wolf-shot count only becomes meaningful after checking the surrounding public claims, deaths, vote pressure, and sample size.

## Readiness Gate

Evaluation reports and Review Center expose a local-first readiness gate:

- `comparison_eligible`: whether a game is safe to include in model/prompt/strategy comparison.
- `review_priority`: `high`, `medium`, or `low`, based on blocking flags and caution signals.
- `readiness.status`: report-level status such as `smoke_only`, `needs_review`, or `ready_for_comparison`.

Do not use `smoke_only` or `needs_review` reports as final A/B evidence. Use them to find broken settings, bad logs, or samples that need manual annotation.

For scripts, CI, or small-team review meetings, use the command-line gate:

```bash
./scripts/check-evaluation-readiness.sh --report artifacts/evaluation_report/report.json
```

It fails until the report reaches `ready_for_comparison` with enough comparison-eligible games. Optional `--max-high-priority` turns unresolved high-priority samples into a hard blocker.

For A/B decisions, generate the pair-level decision artifact:

```bash
./scripts/generate-experiment-decision.sh \
  --baseline artifacts/reports/baseline/<run_id>/report.json \
  --candidate artifacts/reports/candidate/<run_id>/report.json
```

The `/review` page also shows the current project status and mainline operator status: phase, handoff blockers, real run-plan status, next command, full run-plan command sequence, provider target, local canary/baseline config existence, pricing file status, canary result gate, baseline result gate, candidate plan, handoff bundle status, default provider, real-baseline gate, canary/baseline archive counts, latest report readiness, strategy version, warnings, and next actions. Use the Provider Setup form to save one local OpenAI-compatible default provider; the API key is written to the existing backend settings file, and saving it does not run a model call. Use Run Setup Checks for the short setup sequence: initialize local pricing if needed, reinstall the baseline strategy, try to write provider-pinned local experiment configs, run a minimal provider test only when a real configured provider is available, and run baseline preflight only after the real provider and local baseline config are ready. It does not start canary or baseline collection. Use Generate Handoff to create `artifacts/handoff/latest` for review handoff without copying provider secrets; the Handoff tile reports whether the bundle share check passed. Use Verify Handoff to rerun the manifest hash and share-check verification from the same panel. Use the Refresh button in Project Status to regenerate the local status artifacts from the current workspace without running a model test. Use Init Pricing to create `configs/model_pricing.local.json` from the example template; update the copied prices before using cost estimates for decisions. Use Install Strategy to reinstall `configs/agent_strategy.baseline.v1.json` as the active backend strategy before collecting reproducible baseline samples. Use Write Configs after a real default provider is configured to generate the local canary/baseline experiment configs from the same run plan; if `configs/model_pricing.local.json` exists and no longer contains example markers, Write Configs attaches it to the generated configs, otherwise it reports why pricing was skipped. If the provider target is incomplete, it reports the reason and does not write files. Use Test Provider to run the existing minimal JSON provider connectivity check for the runtime default provider; Smoke Local and missing/placeholder keys are skipped because they are setup blockers, not real model checks. Use Run Preflight to run `scripts/check-mainline-baseline-ready.sh` from the same panel and show the pass/fail reason before collecting real samples. Use Check Canary and Check Baseline to rerun the archived-result gates without starting new games. This mirrors the key `mainline-status`, `test-mainline-provider`, `prepare-real-mainline-run`, `check-mainline-baseline-ready`, `check-real-canary-result`, and `check-real-baseline-result` checks.

The same page shows the latest experiment decision artifact as the experiment decision panel, including gate status, report-pair summaries, key metric deltas, winner deltas, and key-role diagnostic deltas. It also shows recent decision history from `artifacts/experiment_decisions/index.json`. A `blocked` status means the candidate should not be adopted; `review_required` means the gate passed but warnings still need human review.

## Annotation Fields

| Field | Use |
| --- | --- |
| 状态 | Review decision: pending, reviewed, needs fix, or accepted. |
| 风险 | Whether this sample should affect conclusions. |
| 复盘人 | Person or team who reviewed it. |
| 标签 | Short categories such as `vote`, `claim`, `memory`, `rules`, `prompt`. |
| 备注 | Specific evidence and the proposed follow-up. |

## Current Boundary

This is intentionally local-first:

- No login system.
- No central database.
- No threaded comments.
- No automatic metric changes from annotations.

Those should only be added after the team has real baseline samples and a stable review habit.
