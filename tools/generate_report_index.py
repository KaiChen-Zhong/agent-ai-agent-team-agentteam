#!/usr/bin/env python3
"""Generate an index across archived Werewolf AgentTeam evaluation reports."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REPORT_INDEX_SCHEMA_VERSION = "agentteam.report_index.v1"
DEFAULT_ARCHIVE_ROOT = Path("artifacts/reports")
DEFAULT_OUTPUT_DIR = Path("artifacts/report_index")


CSV_FIELDS = [
    "experiment_id",
    "run_id",
    "report_generated_at",
    "archive_dir",
    "report_file",
    "dashboard_file",
    "readiness_status",
    "readiness_decision",
    "game_count",
    "completed_game_count",
    "completed_game_rate",
    "comparison_eligible_games",
    "comparison_ineligible_games",
    "high_priority_review_games",
    "medium_priority_review_games",
    "winner_village",
    "winner_werewolf",
    "winner_draw",
    "seer_games",
    "seer_checks",
    "seer_wolf_hits",
    "seer_wolf_hit_rate",
    "seer_known_goods",
    "witch_games",
    "witch_actions",
    "witch_poison_used",
    "witch_no_poison",
    "witch_save_used",
    "witch_deaths",
    "hunter_games",
    "hunter_deaths",
    "hunter_shots",
    "hunter_wolf_shots",
    "hunter_wolf_shot_rate",
    "avg_rounds",
    "avg_public_speech_chars",
    "avg_vote_participation_rate",
    "avg_wolf_chat_participation_rate",
    "total_llm_calls",
    "total_llm_tokens",
    "estimated_llm_cost_usd",
    "prompt_version",
    "strategy_version",
    "memory_mode",
    "memory_policy",
    "sample_size_note",
    "previous_run_id",
    "completed_game_delta",
    "comparison_eligible_delta",
    "village_win_rate_delta",
    "werewolf_win_rate_delta",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a Markdown/JSON/CSV index for archived evaluation reports.")
    parser.add_argument(
        "--archive-root",
        type=Path,
        default=DEFAULT_ARCHIVE_ROOT,
        help=f"Archive root to scan. Default: {DEFAULT_ARCHIVE_ROOT}",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for index.md, index.json, and runs.csv. Default: {DEFAULT_OUTPUT_DIR}",
    )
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


def as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def as_text(value: Any) -> str:
    return "" if value is None else str(value)


def pct(part: int | float, total: int | float) -> float:
    if not total:
        return 0.0
    return round(100.0 * float(part) / float(total), 2)


def round_delta(candidate: Any, baseline: Any) -> float:
    return round(as_float(candidate) - as_float(baseline), 2)


def resolve_path(raw: Any, fallback: Path) -> Path:
    if raw:
        return Path(str(raw))
    return fallback


def first_non_empty_game_value(report: dict[str, Any], key: str) -> str:
    game_summaries = report.get("game_summaries", [])
    if not isinstance(game_summaries, list):
        return ""
    for game in game_summaries:
        if isinstance(game, dict) and game.get(key):
            return str(game[key])
    return ""


def experiment_variable(report: dict[str, Any], key: str) -> str:
    experiment = report.get("experiment", {})
    if isinstance(experiment, dict):
        variables = experiment.get("variables", {})
        if isinstance(variables, dict) and variables.get(key):
            return str(variables[key])
    return first_non_empty_game_value(report, key)


def winner_count(report: dict[str, Any], winner: str) -> int:
    overview = report.get("overview", {})
    if not isinstance(overview, dict):
        return 0
    counts = overview.get("winner_counts", {})
    if not isinstance(counts, dict):
        return 0
    return as_int(counts.get(winner))


def winner_rate(row: dict[str, Any], winner: str) -> float:
    return pct(as_int(row.get(f"winner_{winner}")), as_int(row.get("completed_game_count")))


def nested_value(data: dict[str, Any], path: tuple[str, ...]) -> Any:
    current: Any = data
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def role_diagnostic_value(report: dict[str, Any], path: tuple[str, ...]) -> Any:
    diagnostics = report.get("role_diagnostics", {})
    if not isinstance(diagnostics, dict):
        return None
    return nested_value(diagnostics, path)


def manifest_paths(archive_root: Path) -> list[Path]:
    if not archive_root.exists():
        return []
    return sorted(
        path
        for path in archive_root.glob("*/*/manifest.json")
        if path.is_file() and path.parent.name != "latest"
    )


def summarize_manifest(manifest_path: Path) -> dict[str, Any]:
    manifest = read_json(manifest_path)
    archive_dir = Path(str(manifest.get("archive_dir") or manifest_path.parent))
    files = manifest.get("files", {}) if isinstance(manifest.get("files"), dict) else {}
    report_file = resolve_path(files.get("report_json"), archive_dir / "report.json")
    dashboard_file = resolve_path(files.get("review_dashboard_html"), archive_dir / "review_dashboard.html")
    report = read_json(report_file)

    readiness = report.get("readiness", {}) if isinstance(report.get("readiness"), dict) else {}
    overview = report.get("overview", {}) if isinstance(report.get("overview"), dict) else {}
    experiment = report.get("experiment", {}) if isinstance(report.get("experiment"), dict) else {}

    experiment_id = as_text(manifest.get("experiment_id")) or as_text(experiment.get("experiment_id")) or archive_dir.parent.name
    run_id = as_text(manifest.get("run_id")) or archive_dir.name
    completed_game_count = as_int(report.get("completed_game_count"))

    row = {
        "experiment_id": experiment_id,
        "run_id": run_id,
        "archive_generated_at": as_text(manifest.get("generated_at")),
        "report_generated_at": as_text(report.get("generated_at")),
        "archive_dir": str(archive_dir),
        "manifest_file": str(manifest_path),
        "report_file": str(report_file),
        "dashboard_file": str(dashboard_file) if dashboard_file.exists() else "",
        "normalized_index_file": as_text(files.get("normalized_index_json")),
        "batch_run_file": as_text(files.get("batch_run_json")),
        "readiness_status": as_text(readiness.get("status")),
        "readiness_decision": as_text(readiness.get("decision")),
        "game_count": as_int(report.get("game_count")),
        "completed_game_count": completed_game_count,
        "completed_game_rate": as_float(overview.get("completed_game_rate")),
        "comparison_eligible_games": as_int(readiness.get("comparison_eligible_games")),
        "comparison_ineligible_games": as_int(readiness.get("comparison_ineligible_games")),
        "high_priority_review_games": as_int(readiness.get("high_priority_review_games")),
        "medium_priority_review_games": as_int(readiness.get("medium_priority_review_games")),
        "winner_village": winner_count(report, "village"),
        "winner_werewolf": winner_count(report, "werewolf"),
        "winner_draw": winner_count(report, "draw"),
        "seer_games": as_int(role_diagnostic_value(report, ("seer_games",))),
        "seer_checks": as_int(role_diagnostic_value(report, ("seer", "check_count"))),
        "seer_wolf_hits": as_int(role_diagnostic_value(report, ("seer", "wolf_hit_count"))),
        "seer_wolf_hit_rate": as_float(role_diagnostic_value(report, ("seer", "wolf_hit_rate"))),
        "seer_known_goods": as_int(role_diagnostic_value(report, ("seer", "known_good_count"))),
        "witch_games": as_int(role_diagnostic_value(report, ("witch_games",))),
        "witch_actions": as_int(role_diagnostic_value(report, ("witch", "night_action_count"))),
        "witch_poison_used": as_int(role_diagnostic_value(report, ("witch", "poison_used_count"))),
        "witch_no_poison": as_int(role_diagnostic_value(report, ("witch", "no_poison_count"))),
        "witch_save_used": as_int(role_diagnostic_value(report, ("witch", "save_used_count"))),
        "witch_deaths": as_int(role_diagnostic_value(report, ("witch", "death_count"))),
        "hunter_games": as_int(role_diagnostic_value(report, ("hunter_games",))),
        "hunter_deaths": as_int(role_diagnostic_value(report, ("hunter", "death_count"))),
        "hunter_shots": as_int(role_diagnostic_value(report, ("hunter", "shot_count"))),
        "hunter_wolf_shots": as_int(role_diagnostic_value(report, ("hunter", "wolf_shot_count"))),
        "hunter_wolf_shot_rate": as_float(role_diagnostic_value(report, ("hunter", "wolf_shot_rate"))),
        "avg_rounds": as_float(overview.get("avg_rounds")),
        "avg_public_speech_chars": as_float(overview.get("avg_public_speech_chars")),
        "avg_vote_participation_rate": as_float(overview.get("avg_vote_participation_rate")),
        "avg_wolf_chat_participation_rate": as_float(overview.get("avg_wolf_chat_participation_rate")),
        "total_llm_calls": as_int(overview.get("total_llm_calls")),
        "total_llm_tokens": as_int(overview.get("total_llm_tokens")),
        "estimated_llm_cost_usd": overview.get("estimated_llm_cost_usd"),
        "prompt_version": experiment_variable(report, "prompt_version"),
        "strategy_version": experiment_variable(report, "strategy_version"),
        "memory_mode": experiment_variable(report, "memory_mode"),
        "memory_policy": experiment_variable(report, "memory_policy"),
        "sample_size_note": as_text(overview.get("sample_size_note")),
        "top_review_reasons": readiness.get("top_review_reasons", []) if isinstance(readiness.get("top_review_reasons"), list) else [],
        "previous_run_id": "",
        "completed_game_delta": 0.0,
        "comparison_eligible_delta": 0.0,
        "village_win_rate_delta": 0.0,
        "werewolf_win_rate_delta": 0.0,
    }
    return row


def add_trend_deltas(rows: list[dict[str, Any]]) -> None:
    by_experiment: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_experiment.setdefault(row["experiment_id"], []).append(row)

    for experiment_rows in by_experiment.values():
        experiment_rows.sort(key=lambda row: (row.get("report_generated_at", ""), row.get("run_id", "")))
        previous: dict[str, Any] | None = None
        for row in experiment_rows:
            if previous:
                row["previous_run_id"] = previous["run_id"]
                row["completed_game_delta"] = round_delta(row.get("completed_game_count"), previous.get("completed_game_count"))
                row["comparison_eligible_delta"] = round_delta(
                    row.get("comparison_eligible_games"),
                    previous.get("comparison_eligible_games"),
                )
                row["village_win_rate_delta"] = round(winner_rate(row, "village") - winner_rate(previous, "village"), 2)
                row["werewolf_win_rate_delta"] = round(winner_rate(row, "werewolf") - winner_rate(previous, "werewolf"), 2)
            previous = row


def summarize_experiments(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    by_experiment: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_experiment.setdefault(row["experiment_id"], []).append(row)

    for experiment_id, experiment_rows in sorted(by_experiment.items()):
        sorted_rows = sorted(
            experiment_rows,
            key=lambda row: (row.get("report_generated_at", ""), row.get("run_id", "")),
            reverse=True,
        )
        latest = sorted_rows[0]
        result.append(
            {
                "experiment_id": experiment_id,
                "run_count": len(sorted_rows),
                "ready_run_count": sum(1 for row in sorted_rows if row.get("readiness_status") == "ready_for_comparison"),
                "latest_run_id": latest["run_id"],
                "latest_report_file": latest["report_file"],
                "latest_readiness_status": latest["readiness_status"],
                "latest_comparison_eligible_games": latest["comparison_eligible_games"],
                "latest_completed_game_count": latest["completed_game_count"],
                "latest_game_count": latest["game_count"],
                "latest_report_generated_at": latest["report_generated_at"],
            }
        )
    return result


def build_index(archive_root: Path) -> dict[str, Any]:
    warnings: list[str] = []
    rows: list[dict[str, Any]] = []
    for path in manifest_paths(archive_root):
        try:
            rows.append(summarize_manifest(path))
        except Exception as exc:  # noqa: BLE001 - keep the index useful with partial archives.
            warnings.append(f"{path}: {exc}")

    add_trend_deltas(rows)
    rows.sort(key=lambda row: (row.get("report_generated_at", ""), row.get("experiment_id", ""), row.get("run_id", "")), reverse=True)
    experiments = summarize_experiments(rows)
    return {
        "schema_version": REPORT_INDEX_SCHEMA_VERSION,
        "generated_at": utc_now(),
        "archive_root": str(archive_root),
        "experiment_count": len(experiments),
        "run_count": len(rows),
        "ready_run_count": sum(1 for row in rows if row.get("readiness_status") == "ready_for_comparison"),
        "experiments": experiments,
        "runs": rows,
        "warnings": warnings,
    }


def csv_value(value: Any) -> str | int | float:
    if value is None:
        return ""
    if isinstance(value, (int, float, str)):
        return value
    return json.dumps(value, ensure_ascii=False)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: csv_value(row.get(field, "")) for field in CSV_FIELDS})


def md_link(label: str, path: str) -> str:
    if not path:
        return "-"
    return f"[{label}]({path})"


def role_summary(row: dict[str, Any]) -> str:
    seer = f"Seer {row['seer_wolf_hits']}/{row['seer_checks']} wolf ({row['seer_wolf_hit_rate']}%)"
    witch = f"Witch act {row['witch_actions']}, poison {row['witch_poison_used']}, save {row['witch_save_used']}"
    hunter = f"Hunter shot {row['hunter_shots']}, wolf {row['hunter_wolf_shots']} ({row['hunter_wolf_shot_rate']}%)"
    return f"{seer}; {witch}; {hunter}"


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


def render_markdown(index: dict[str, Any], output_dir: Path) -> str:
    experiment_rows = [
        [
            item["experiment_id"],
            item["run_count"],
            item["ready_run_count"],
            item["latest_run_id"],
            item["latest_readiness_status"],
            f"{item['latest_comparison_eligible_games']}/{item['latest_completed_game_count']}/{item['latest_game_count']}",
            md_link("report", item["latest_report_file"]),
        ]
        for item in index["experiments"]
    ]
    run_rows = [
        [
            row["experiment_id"],
            row["run_id"],
            row["report_generated_at"],
            row["readiness_status"],
            f"{row['comparison_eligible_games']}/{row['completed_game_count']}/{row['game_count']}",
            row["high_priority_review_games"],
            f"{row['winner_village']}/{row['winner_werewolf']}/{row['winner_draw']}",
            role_summary(row),
            row["prompt_version"] or "-",
            row["strategy_version"] or "-",
            row["memory_mode"] or "-",
            row["memory_policy"] or "-",
            md_link("report", row["report_file"]),
            md_link("review", row["dashboard_file"]),
        ]
        for row in index["runs"]
    ]
    warnings = "\n".join(f"- {warning}" for warning in index["warnings"]) or "- None"
    return f"""# Werewolf AgentTeam Report Index

Generated at: `{index['generated_at']}`

Archive root: `{index['archive_root']}`

JSON index: `{output_dir / 'index.json'}`

CSV runs: `{output_dir / 'runs.csv'}`

## Overview

- Experiments: {index['experiment_count']}
- Archived runs: {index['run_count']}
- Ready runs: {index['ready_run_count']}

## Experiments

{table(['Experiment', 'Runs', 'Ready Runs', 'Latest Run', 'Latest Status', 'Eligible/Completed/Games', 'Latest Report'], experiment_rows)}

## Runs

{table(['Experiment', 'Run', 'Generated', 'Status', 'Eligible/Completed/Games', 'High Review', 'Village/Werewolf/Draw', 'Role Diagnostics', 'Prompt', 'Strategy', 'Memory', 'Memory Policy', 'Report', 'Review'], run_rows)}

## Warnings

{warnings}
"""


def main() -> int:
    args = parse_args()
    index = build_index(args.archive_root)
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "index.json", index)
    write_csv(args.output / "runs.csv", index["runs"])
    write_text(args.output / "index.md", render_markdown(index, args.output))
    print(f"Generated report index: {args.output / 'index.md'}")
    print(f"Generated report index data: {args.output / 'index.json'}")
    print(f"Generated report run CSV: {args.output / 'runs.csv'}")
    if index["warnings"]:
        print(f"Warnings: {len(index['warnings'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
