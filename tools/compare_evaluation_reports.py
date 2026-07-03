#!/usr/bin/env python3
"""Compare two Werewolf AgentTeam evaluation reports."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


COMPARISON_SCHEMA_VERSION = "agentteam.evaluation_comparison.v1"
DEFAULT_OUTPUT_DIR = Path("artifacts/evaluation_comparison")
ROLE_DIAGNOSTIC_METRICS = [
    ("seer", "games", ("seer_games",), False),
    ("seer", "check_count", ("seer", "check_count"), False),
    ("seer", "wolf_hit_count", ("seer", "wolf_hit_count"), False),
    ("seer", "wolf_hit_rate", ("seer", "wolf_hit_rate"), True),
    ("seer", "known_good_count", ("seer", "known_good_count"), False),
    ("witch", "games", ("witch_games",), False),
    ("witch", "night_action_count", ("witch", "night_action_count"), False),
    ("witch", "poison_used_count", ("witch", "poison_used_count"), False),
    ("witch", "no_poison_count", ("witch", "no_poison_count"), False),
    ("witch", "save_used_count", ("witch", "save_used_count"), False),
    ("witch", "death_count", ("witch", "death_count"), False),
    ("hunter", "games", ("hunter_games",), False),
    ("hunter", "death_count", ("hunter", "death_count"), False),
    ("hunter", "shot_count", ("hunter", "shot_count"), False),
    ("hunter", "wolf_shot_count", ("hunter", "wolf_shot_count"), False),
    ("hunter", "wolf_shot_rate", ("hunter", "wolf_shot_rate"), True),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare two evaluation report JSON files.")
    parser.add_argument("--baseline", required=True, type=Path, help="Baseline report.json.")
    parser.add_argument("--candidate", required=True, type=Path, help="Candidate report.json.")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for comparison.md and comparison.json. Default: {DEFAULT_OUTPUT_DIR}",
    )
    parser.add_argument("--top", type=int, default=20, help="Maximum table rows per group. Default: 20")
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object JSON: {path}")
    return data


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def as_text(value: Any) -> str:
    return "" if value is None else str(value)


def pct_delta(candidate: float, baseline: float) -> float:
    if baseline == 0:
        return 0.0
    return round(100.0 * (candidate - baseline) / baseline, 2)


def experiment_id(report: dict[str, Any], fallback: str) -> str:
    experiment = report.get("experiment", {})
    if isinstance(experiment, dict) and experiment.get("experiment_id"):
        return str(experiment["experiment_id"])
    return fallback


def summarize_report(report: dict[str, Any], path: Path, fallback_label: str) -> dict[str, Any]:
    overview = report.get("overview", {}) if isinstance(report.get("overview"), dict) else {}
    readiness = report.get("readiness", {}) if isinstance(report.get("readiness"), dict) else {}
    return {
        "label": experiment_id(report, fallback_label),
        "report_file": str(path),
        "generated_at": report.get("generated_at", ""),
        "game_count": as_int(report.get("game_count")),
        "completed_game_count": as_int(report.get("completed_game_count")),
        "completed_game_rate": as_float(overview.get("completed_game_rate")),
        "winner_counts": overview.get("winner_counts", {}) if isinstance(overview.get("winner_counts"), dict) else {},
        "avg_rounds": as_float(overview.get("avg_rounds")),
        "avg_events_per_game": as_float(overview.get("avg_events_per_game")),
        "avg_speeches_per_game": as_float(overview.get("avg_speeches_per_game")),
        "avg_public_speech_chars": as_float(overview.get("avg_public_speech_chars")),
        "avg_speeches_per_player": as_float(overview.get("avg_speeches_per_player")),
        "avg_votes_per_game": as_float(overview.get("avg_votes_per_game")),
        "avg_vote_participation_rate": as_float(overview.get("avg_vote_participation_rate")),
        "avg_votes_per_player": as_float(overview.get("avg_votes_per_player")),
        "avg_wolf_chats_per_game": as_float(overview.get("avg_wolf_chats_per_game")),
        "avg_wolf_chat_participation_rate": as_float(overview.get("avg_wolf_chat_participation_rate")),
        "avg_public_speech_chars_per_1k_tokens": as_float(overview.get("avg_public_speech_chars_per_1k_tokens")),
        "avg_llm_tokens_per_public_speech_char": as_float(overview.get("avg_llm_tokens_per_public_speech_char")),
        "comparison_eligible_games": as_int(readiness.get("comparison_eligible_games")),
        "high_priority_review_games": as_int(readiness.get("high_priority_review_games")),
        "readiness_status": readiness.get("status", ""),
        "readiness_decision": readiness.get("decision", ""),
        "sample_size_note": overview.get("sample_size_note", ""),
    }


def numeric_delta(candidate: dict[str, Any], baseline: dict[str, Any], key: str) -> dict[str, Any]:
    base = as_float(baseline.get(key))
    cand = as_float(candidate.get(key))
    return {
        "metric": key,
        "baseline": base,
        "candidate": cand,
        "delta": round(cand - base, 2),
        "relative_delta_percent": pct_delta(cand, base),
    }


def group_rows(report: dict[str, Any], key: str) -> dict[str, dict[str, Any]]:
    rows = report.get(key, [])
    if not isinstance(rows, list):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict) and row.get("name"):
            result[str(row["name"])] = row
    return result


def compare_group(baseline: dict[str, Any], candidate: dict[str, Any], key: str) -> list[dict[str, Any]]:
    base_rows = group_rows(baseline, key)
    cand_rows = group_rows(candidate, key)
    names = sorted(set(base_rows) | set(cand_rows))
    rows: list[dict[str, Any]] = []
    for name in names:
        base = base_rows.get(name, {})
        cand = cand_rows.get(name, {})
        base_games = as_int(base.get("player_games"))
        cand_games = as_int(cand.get("player_games"))
        base_win = as_float(base.get("win_rate"))
        cand_win = as_float(cand.get("win_rate"))
        base_survival = as_float(base.get("survival_rate"))
        cand_survival = as_float(cand.get("survival_rate"))
        rows.append(
            {
                "name": name,
                "baseline_player_games": base_games,
                "candidate_player_games": cand_games,
                "baseline_win_rate": base_win,
                "candidate_win_rate": cand_win,
                "win_rate_delta": round(cand_win - base_win, 2),
                "baseline_survival_rate": base_survival,
                "candidate_survival_rate": cand_survival,
                "survival_rate_delta": round(cand_survival - base_survival, 2),
                "baseline_avg_speeches": as_float(base.get("avg_speeches_per_player_game")),
                "candidate_avg_speeches": as_float(cand.get("avg_speeches_per_player_game")),
                "avg_speeches_delta": round(
                    as_float(cand.get("avg_speeches_per_player_game"))
                    - as_float(base.get("avg_speeches_per_player_game")),
                    2,
                ),
            }
        )
    return sorted(
        rows,
        key=lambda row: (
            -max(row["baseline_player_games"], row["candidate_player_games"]),
            -abs(row["win_rate_delta"]),
            row["name"],
        ),
    )


def winner_count_delta(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, dict[str, int]]:
    base_counts = baseline.get("winner_counts", {})
    cand_counts = candidate.get("winner_counts", {})
    if not isinstance(base_counts, dict):
        base_counts = {}
    if not isinstance(cand_counts, dict):
        cand_counts = {}
    winners = sorted(set(base_counts) | set(cand_counts))
    return {
        winner: {
            "baseline": as_int(base_counts.get(winner)),
            "candidate": as_int(cand_counts.get(winner)),
            "delta": as_int(cand_counts.get(winner)) - as_int(base_counts.get(winner)),
        }
        for winner in winners
    }


def nested_value(data: dict[str, Any], path: tuple[str, ...]) -> Any:
    current: Any = data
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def role_diagnostic_deltas(baseline: dict[str, Any], candidate: dict[str, Any]) -> list[dict[str, Any]]:
    base_diagnostics = baseline.get("role_diagnostics", {})
    cand_diagnostics = candidate.get("role_diagnostics", {})
    if not isinstance(base_diagnostics, dict):
        base_diagnostics = {}
    if not isinstance(cand_diagnostics, dict):
        cand_diagnostics = {}

    rows: list[dict[str, Any]] = []
    for role, metric, path, is_rate in ROLE_DIAGNOSTIC_METRICS:
        base_value = as_float(nested_value(base_diagnostics, path))
        cand_value = as_float(nested_value(cand_diagnostics, path))
        rows.append(
            {
                "role": role,
                "metric": metric,
                "baseline": base_value,
                "candidate": cand_value,
                "delta": round(cand_value - base_value, 2),
                "relative_delta_percent": pct_delta(cand_value, base_value),
                "is_rate": is_rate,
            }
        )
    return rows


def build_comparison(baseline_path: Path, candidate_path: Path, baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    baseline_summary = summarize_report(baseline, baseline_path, "baseline")
    candidate_summary = summarize_report(candidate, candidate_path, "candidate")
    metric_keys = [
        "game_count",
        "completed_game_count",
        "completed_game_rate",
        "comparison_eligible_games",
        "high_priority_review_games",
        "avg_rounds",
        "avg_events_per_game",
        "avg_speeches_per_game",
        "avg_public_speech_chars",
        "avg_speeches_per_player",
        "avg_votes_per_game",
        "avg_vote_participation_rate",
        "avg_votes_per_player",
        "avg_wolf_chats_per_game",
        "avg_wolf_chat_participation_rate",
        "avg_public_speech_chars_per_1k_tokens",
        "avg_llm_tokens_per_public_speech_char",
    ]
    return {
        "schema_version": COMPARISON_SCHEMA_VERSION,
        "generated_at": utc_now(),
        "baseline": baseline_summary,
        "candidate": candidate_summary,
        "metric_deltas": [numeric_delta(candidate_summary, baseline_summary, key) for key in metric_keys],
        "winner_count_deltas": winner_count_delta(baseline_summary, candidate_summary),
        "role_diagnostic_deltas": role_diagnostic_deltas(baseline, candidate),
        "faction_deltas": compare_group(baseline, candidate, "faction_summary"),
        "role_deltas": compare_group(baseline, candidate, "role_summary"),
        "provider_deltas": compare_group(baseline, candidate, "provider_summary"),
        "model_deltas": compare_group(baseline, candidate, "model_summary"),
        "player_deltas": compare_group(baseline, candidate, "player_summary"),
        "notes": build_notes(baseline_summary, candidate_summary),
    }


def build_notes(baseline: dict[str, Any], candidate: dict[str, Any]) -> list[str]:
    notes = []
    if baseline["completed_game_count"] < 10 or candidate["completed_game_count"] < 10:
        notes.append("At least one side has fewer than 10 completed games; treat deltas as smoke-level signals only.")
    if baseline["completed_game_count"] != candidate["completed_game_count"]:
        notes.append("Completed game counts differ; prefer equal-sized reruns before drawing strong conclusions.")
    if baseline["sample_size_note"] != "sufficient" or candidate["sample_size_note"] != "sufficient":
        notes.append("At least one report marks sample size as insufficient.")
    if baseline.get("readiness_status") != "ready_for_comparison" or candidate.get("readiness_status") != "ready_for_comparison":
        notes.append("At least one report is not ready_for_comparison; inspect readiness gates before acting.")
    if not notes:
        notes.append("Samples meet the report-level confidence threshold; still inspect flagged games before acting.")
    return notes


def table(headers: list[str], rows: list[list[Any]]) -> str:
    if not rows:
        return "_No data._"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(as_text(item) for item in row) + " |")
    return "\n".join(lines)


def render_metric_table(comparison: dict[str, Any]) -> str:
    return table(
        ["Metric", "Baseline", "Candidate", "Delta", "Relative Delta"],
        [
            [
                item["metric"],
                item["baseline"],
                item["candidate"],
                item["delta"],
                f"{item['relative_delta_percent']}%",
            ]
            for item in comparison["metric_deltas"]
        ],
    )


def render_group_table(rows: list[dict[str, Any]], top: int) -> str:
    return table(
        [
            "Name",
            "Base Games",
            "Cand Games",
            "Base Win",
            "Cand Win",
            "Win Delta",
            "Base Survival",
            "Cand Survival",
            "Survival Delta",
            "Speech Delta",
        ],
        [
            [
                row["name"],
                row["baseline_player_games"],
                row["candidate_player_games"],
                f"{row['baseline_win_rate']}%",
                f"{row['candidate_win_rate']}%",
                f"{row['win_rate_delta']}%",
                f"{row['baseline_survival_rate']}%",
                f"{row['candidate_survival_rate']}%",
                f"{row['survival_rate_delta']}%",
                row["avg_speeches_delta"],
            ]
            for row in rows[:top]
        ],
    )


def format_metric_value(value: Any, is_rate: bool = False) -> str:
    number = as_float(value)
    if number.is_integer():
        formatted = str(int(number))
    else:
        formatted = str(round(number, 2))
    if is_rate:
        return f"{formatted}%"
    return formatted


def render_role_diagnostic_table(comparison: dict[str, Any]) -> str:
    return table(
        ["Role", "Metric", "Baseline", "Candidate", "Delta", "Relative Delta"],
        [
            [
                item["role"],
                item["metric"],
                format_metric_value(item["baseline"], item["is_rate"]),
                format_metric_value(item["candidate"], item["is_rate"]),
                format_metric_value(item["delta"], item["is_rate"]),
                f"{item['relative_delta_percent']}%",
            ]
            for item in comparison["role_diagnostic_deltas"]
        ],
    )


def render_report(comparison: dict[str, Any], output_dir: Path, top: int) -> str:
    baseline = comparison["baseline"]
    candidate = comparison["candidate"]
    winner_rows = [
        [winner, item["baseline"], item["candidate"], item["delta"]]
        for winner, item in comparison["winner_count_deltas"].items()
    ]
    return f"""# Werewolf AgentTeam Evaluation Comparison

Generated at: `{comparison['generated_at']}`

JSON comparison: `{output_dir / 'comparison.json'}`

## Compared Experiments

- Baseline: `{baseline['label']}` from `{baseline['report_file']}`
- Candidate: `{candidate['label']}` from `{candidate['report_file']}`
- Baseline readiness: {baseline.get('readiness_status', '-')}, eligible games: {baseline.get('comparison_eligible_games', 0)}
- Candidate readiness: {candidate.get('readiness_status', '-')}, eligible games: {candidate.get('comparison_eligible_games', 0)}

## Interpretation Notes

{chr(10).join(f"- {item}" for item in comparison['notes'])}

## Metric Deltas

{render_metric_table(comparison)}

## Winner Counts

{table(['Winner', 'Baseline', 'Candidate', 'Delta'], winner_rows)}

## Key Role Diagnostic Deltas

{render_role_diagnostic_table(comparison)}

## Faction Deltas

{render_group_table(comparison['faction_deltas'], top)}

## Role Deltas

{render_group_table(comparison['role_deltas'], top)}

## Provider Deltas

{render_group_table(comparison['provider_deltas'], top)}

## Model Deltas

{render_group_table(comparison['model_deltas'], top)}

## Player Deltas

{render_group_table(comparison['player_deltas'], top)}
"""


def main() -> int:
    args = parse_args()
    baseline = read_json(args.baseline)
    candidate = read_json(args.candidate)
    comparison = build_comparison(args.baseline, args.candidate, baseline, candidate)
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "comparison.json", comparison)
    write_text(args.output / "comparison.md", render_report(comparison, args.output, max(1, args.top)))
    print(f"Generated comparison report: {args.output / 'comparison.md'}")
    print(f"Generated comparison data: {args.output / 'comparison.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
