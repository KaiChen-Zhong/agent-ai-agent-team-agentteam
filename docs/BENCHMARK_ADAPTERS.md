# Benchmark Adapters

Benchmark adapters convert external social-deduction logs into `agentteam.normalized_game.v1`.

## ONUW: KylJin-Werewolf

Implemented adapter:

- `tools/normalize_onuw_logs.py`

Default input:

- `repos/KylJin-Werewolf/dataset_process/gpt4_dataset`

Default output:

- `artifacts/normalized_onuw_logs`

Run normalization only:

```bash
./scripts/normalize-onuw-logs.sh
```

Run normalization, evaluation, and review dashboard:

```bash
./scripts/evaluate-onuw-benchmark.sh
```

Outputs:

- `artifacts/normalized_onuw_logs/index.json`
- `artifacts/onuw_evaluation_report/report.md`
- `artifacts/onuw_evaluation_report/report.json`
- `artifacts/onuw_review_dashboard/index.html`
- `artifacts/onuw_review_dashboard/dashboard.json`

Current local benchmark baseline:

- Games: 120
- Completed games: 120
- Winner counts: 70 village, 46 werewolf, 4 draw
- Source model/backend metadata: `chatgpt-4`

## Mapping Notes

ONUW is not the same ruleset as standard Werewolf, so comparisons must be grouped by `game_family`.

| ONUW Source Field | Normalized Field |
| --- | --- |
| `messages` | `events` |
| `evaluation.roles_ground_truth` | player final `role` |
| `evaluation.roles_assigned` | player `original_role` |
| `evaluation.player_backends` | player `provider` and `model` |
| `evaluation.voting_result` | vote metrics and player `votes_received` |
| `evaluation.winner` | `winner`: `village`, `werewolf`, or `draw` |

ONUW has no night kills and no multi-day rounds. The adapter sets `game_family` to `onuw` and `rounds` to `1`.

## Next Adapters

Recommended order:

1. Avalon logs or AgentBench-style `overall.json` outputs.
2. AIWolf NLP server match logs.
3. Any new mainline-compatible self-play logs.
