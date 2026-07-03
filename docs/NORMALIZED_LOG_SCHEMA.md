# Normalized Game Log Schema

The workspace uses `agentteam.normalized_game.v1` as the shared analysis format for social-deduction game logs.

Current producer:

- `tools/normalize_yizhang_logs.py`

Default paths:

- Input: `repos/yizhang-werewolf-ai/backend/data/games`
- Output: `artifacts/normalized_logs`
- Index: `artifacts/normalized_logs/index.json`

## Top-Level Fields

| Field | Meaning |
| --- | --- |
| `schema_version` | Schema identifier. Current value: `agentteam.normalized_game.v1`. |
| `source` | Source runtime or benchmark name. |
| `game_family` | Ruleset family, such as `werewolf` or `onuw`. |
| `source_file` | Original log path. |
| `game_id` | Stable game identifier. |
| `created_at`, `finished_at` | Source timestamps when available. |
| `winner` | Winning faction or source winner value. |
| `rounds` | Final source round number. |
| `phase` | Final source phase. |
| `player_count` | Number of normalized players. |
| `role_counts` | Role frequency map. |
| `rules` | Source rules payload when available. |
| `agent_strategy` | Optional runtime strategy-pack metadata from the source game. |
| `experiment` | Optional experiment metadata injected from a batch run. |
| `experiment_variables` | Optional flattened experiment variables such as provider, model, prompt version, strategy version, and memory mode. |
| `batch_run` | Optional batch run metadata for the matching `game_id`. |
| `pricing` | Optional pricing metadata when normalization received a model pricing file. |
| `players` | Normalized player records. |
| `events` | Chronological-ish normalized event stream. |
| `llm_calls` | Optional mainline LLM call telemetry records. |
| `metrics` | Basic aggregate counts used by report generation. |

## Metrics

`metrics` includes count, behavior, and efficiency fields. Important examples:

| Field | Meaning |
| --- | --- |
| `speech_count`, `public_speech_count` | Speech events and non-empty public speeches. |
| `public_speech_chars`, `avg_public_speech_chars` | Public speech volume and average length. |
| `avg_speeches_per_player` | Speech count divided by player count. |
| `vote_count`, `unique_voter_count` | Vote events and distinct voters observed in normalized vote events. |
| `vote_participation_rate` | Distinct voters divided by player count, as a percentage. This is a lightweight participation signal, not a rules-perfect eligibility calculation. |
| `avg_votes_per_player` | Vote events divided by player count. |
| `max_votes_received`, `top_vote_target` | Highest vote pressure in the normalized vote events. |
| `wolf_chat_count`, `wolf_chat_speaker_count` | Werewolf-team chat volume and distinct speakers. |
| `wolf_chat_participation_rate` | Distinct wolf-chat speakers divided by werewolf player count, as a percentage. |
| `llm_calls_per_speech` | LLM calls divided by speech count. |
| `llm_tokens_per_public_speech_char` | Token spend per public speech character. Lower is usually more efficient, but can reflect shorter/shallower reasoning. |
| `public_speech_chars_per_1k_tokens` | Public speech characters generated per 1,000 LLM tokens. Higher means more visible output per token, not necessarily better play. |

## Player Record

```json
{
  "name": "player name",
  "role": "werewolf",
  "faction": "werewolf",
  "status": "alive",
  "is_ai": true,
  "provider": "provider id",
  "model": "model name",
  "vote_right": true
}
```

`faction` is derived from role:

- `werewolf`: werewolf-side roles.
- `village`: all known non-werewolf roles.
- `unknown`: missing or unrecognized empty role.

## Agent Strategy

Mainline games may record the active strategy pack:

```json
{
  "schema_version": "agentteam.strategy_pack.v1",
  "strategy_id": "baseline",
  "strategy_version": "baseline.v1",
  "prompt_version": "yizhang-agentcontext-current",
  "memory_mode": "long_term_retrieval",
  "source_file": "repos/yizhang-werewolf-ai/backend/data/strategy_pack.json",
  "description": "Default lightweight strategy pack"
}
```

The normalizer copies this object into `agent_strategy` and uses it to fill `experiment_variables.prompt_version`, `experiment_variables.strategy_version`, and `experiment_variables.memory_mode` when those values are not already supplied by a batch run.

## Event Record

All events include:

```json
{
  "index": 0,
  "round": 1,
  "phase": "day_discuss",
  "type": "speech",
  "visibility": "public",
  "source_collection": "speeches",
  "source_index": 0
}
```

Supported yizhang event types:

| Type | Extra Fields |
| --- | --- |
| `history` | `event`, `payload` |
| `speech` | `speaker`, `public_speech`, `private_thought`, `skill_info` |
| `wolf_chat` | `speaker`, `message`, `kill_target`, `visible_to` |
| `vote` | `voter`, `target` |
| `night_kill` | `player` |
| `day_elimination` | `player` |

Use `--redact-private` to remove `private_thought` and werewolf-team chat messages from normalized output.

## LLM Call Record

New mainline games can include per-call telemetry:

```json
{
  "call_id": "game_..._abc123",
  "call_type": "agent_action",
  "player": "阿尔法",
  "role": "werewolf",
  "phase": "day_discuss",
  "round": 1,
  "provider": "Zhipu GLM",
  "requested_model": "glm-5.1",
  "response_model": "glm-5.1",
  "prompt_version": "yizhang-agentcontext-current",
  "strategy_version": "baseline.v1",
  "memory_mode": "long_term_retrieval",
  "status": "ok",
  "latency_ms": 1234.56,
  "prompt_tokens": 1000,
  "completion_tokens": 200,
  "total_tokens": 1200,
  "estimated_cost_usd": null,
  "pricing_source": "",
  "raw_usage": {}
}
```

Cost is intentionally nullable. A game may have token and latency telemetry but no cost estimate if provider pricing is not configured.

When pricing is configured, pass it during normalization:

```bash
./scripts/normalize-mainline-logs.sh --pricing configs/model_pricing.local.json
```

Pricing files use `agentteam.model_pricing.v1`; start from `configs/model_pricing.example.json`. Matching prefers exact `model`, then exact `provider`; `*` is supported as a wildcard. A price row may use `input_per_1m_tokens` plus `output_per_1m_tokens`, or `total_per_1m_tokens` when a provider exposes a blended token price.

## Index File

`index.json` summarizes one normalization run:

```json
{
  "schema_version": "agentteam.normalized_game.v1",
  "source": "yizhang-werewolf-ai",
  "generated_at": "2026-07-01T00:00:00Z",
  "experiment": {},
  "batch_run": {},
  "pricing": {
    "schema_version": "agentteam.model_pricing.v1",
    "pricing_file": "configs/model_pricing.local.json",
    "currency": "USD",
    "unit": "per_1m_tokens"
  },
  "game_count": 0,
  "error_count": 0,
  "winner_counts": {},
  "aggregate_metrics": {
    "llm_estimated_cost_usd": null,
    "llm_cost_available_count": 0
  },
  "games": [],
  "errors": []
}
```

When `tools/normalize_yizhang_logs.py` receives `--batch-run artifacts/batch_runs/<run_id>.json`, matching games also include:

```json
{
  "experiment": {
    "experiment_id": "mainline_9p_hunter_baseline_v1",
    "variables": {
      "provider": "backend-default",
      "model": "backend-default",
      "prompt_version": "yizhang-agentcontext-current",
      "strategy_version": "baseline.v1",
      "memory_mode": "long_term_retrieval"
    }
  },
  "experiment_variables": {
    "provider": "backend-default",
    "model": "backend-default",
    "prompt_version": "yizhang-agentcontext-current",
    "strategy_version": "baseline.v1",
    "memory_mode": "long_term_retrieval"
  },
  "batch_run": {
    "run_id": "mainline_batch_mainline_9p_hunter_baseline_v1_20260702_120000",
    "game_index": 1,
    "game_status": "completed",
    "duration_seconds": 123.45
  }
}
```

Add `--only-batch-run` to normalize only the game ids listed in that batch. `scripts/evaluate-mainline.sh --batch-run ...` enables this automatically so experiment reports stay isolated.

## Evaluation Role Diagnostics

Evaluation reports and the Review Center add `role_diagnostics` derived from normalized `events` and `players`.

These fields are report-level diagnostics, not part of the normalized source schema. They are intended to speed up manual review:

| Field | Meaning |
| --- | --- |
| `role_diagnostics.seer.checks` | Per-check records from `history.payload.type == "seer_check"`, including target role/faction and whether the target was marked wolf. |
| `role_diagnostics.seer.wolf_hit_rate` | Wolf checks divided by all seer checks. This is a visibility signal, not a proof of good play. |
| `role_diagnostics.witch.actions` | Night-witch action snippets from `night_witch` speech events or skill text mentioning poison/save/wolf target. |
| `role_diagnostics.witch.poison_used_count` | Count of witch action snippets that appear to use poison. Text extraction is conservative and should be manually reviewed. |
| `role_diagnostics.hunter.shots` | Hunter shot/revenge events when present in normalized events or skill text. |
| `role_diagnostics.hunter.wolf_shot_rate` | Hunter shots that targeted a werewolf divided by all detected hunter shots. |

If a source log does not expose a role action, the corresponding count remains `0`; this should be interpreted as “not observed in the log,” not necessarily “did not happen.”
