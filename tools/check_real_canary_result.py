#!/usr/bin/env python3
"""Check whether the latest real-provider canary is safe enough before a baseline batch."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


DEFAULT_REPORT_INDEX = Path("artifacts/report_index/index.json")
DEFAULT_EXPERIMENT_ID = "mainline_9p_hunter_canary_v1"
DEFAULT_TEMPLATE_ID = "9p_hunter"
CORE_BLOCKING_REASONS = {"no_events", "no_speeches", "no_votes", "missing_winner", "missing_provider_model"}


def non_negative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Expected integer, got {value!r}") from exc
    if parsed < 0:
        raise argparse.ArgumentTypeError(f"Expected non-negative integer, got {value!r}")
    return parsed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fail until the latest real 9p_hunter canary is safe enough to proceed to baseline collection."
    )
    parser.add_argument("--report-index", type=Path, default=DEFAULT_REPORT_INDEX)
    parser.add_argument("--experiment-id", default=DEFAULT_EXPERIMENT_ID)
    parser.add_argument("--template-id", default=DEFAULT_TEMPLATE_ID)
    parser.add_argument("--report", type=Path, help="Optional direct canary report JSON. Overrides report-index lookup.")
    parser.add_argument("--min-completed", type=non_negative_int, default=1)
    parser.add_argument("--min-eligible", type=non_negative_int, default=1)
    parser.add_argument("--max-high-priority", type=non_negative_int, default=0)
    parser.add_argument("--max-failed", type=non_negative_int, default=0)
    parser.add_argument("--max-timeouts", type=non_negative_int, default=0)
    parser.add_argument("--allow-smoke", action="store_true", help="Allow smoke/no-key reports. For plumbing tests only.")
    parser.add_argument("--no-require-experiment-id", action="store_true", help="Do not require report experiment_id to match.")
    parser.add_argument("--no-require-template", action="store_true", help="Do not require the expected batch template id.")
    parser.add_argument("--no-require-archive", action="store_true", help="Do not require archived manifest/files.")
    parser.add_argument(
        "--no-require-memory-snapshots",
        action="store_true",
        help="Do not require before/after memory snapshots in the canary archive.",
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return parser.parse_args()


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object JSON: {path}")
    return data


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def as_text(value: Any) -> str:
    return "" if value is None else str(value)


def contains_smoke(value: Any) -> bool:
    return "smoke" in as_text(value).lower() or "no-key" in as_text(value).lower()


def experiment_variables(report: dict[str, Any]) -> dict[str, Any]:
    experiment = report.get("experiment", {})
    if not isinstance(experiment, dict):
        return {}
    variables = experiment.get("variables", {})
    return variables if isinstance(variables, dict) else {}


def experiment_tags(report: dict[str, Any]) -> list[str]:
    experiment = report.get("experiment", {})
    if not isinstance(experiment, dict):
        return []
    tags = experiment.get("tags", [])
    if not isinstance(tags, list):
        return []
    return [str(tag) for tag in tags]


def group_names(report: dict[str, Any], key: str) -> list[str]:
    rows = report.get(key, [])
    if not isinstance(rows, list):
        return []
    names = []
    for row in rows:
        if isinstance(row, dict) and row.get("name"):
            names.append(str(row["name"]))
    return sorted(set(names))


def is_smoke_report(report: dict[str, Any], provider_names: list[str], model_names: list[str]) -> bool:
    experiment = report.get("experiment", {}) if isinstance(report.get("experiment"), dict) else {}
    variables = experiment_variables(report)
    values: list[Any] = [
        experiment.get("experiment_id"),
        variables.get("run_mode"),
        variables.get("provider"),
        variables.get("model"),
    ]
    values.extend(experiment_tags(report))
    values.extend(provider_names)
    values.extend(model_names)
    return any(contains_smoke(value) for value in values)


def latest_run_from_index(index: dict[str, Any], experiment_id: str) -> dict[str, Any] | None:
    runs = index.get("runs", [])
    if not isinstance(runs, list):
        return None
    for row in runs:
        if isinstance(row, dict) and row.get("experiment_id") == experiment_id:
            return row
    return None


def run_label(args: argparse.Namespace) -> str:
    return str(getattr(args, "run_label", "canary"))


def evidence_target(args: argparse.Namespace) -> str:
    return str(getattr(args, "evidence_target", "real baseline"))


def normalize_reasons(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if item]


def game_failures(report: dict[str, Any]) -> list[str]:
    game_summaries = report.get("game_summaries", [])
    if not isinstance(game_summaries, list):
        return ["report.game_summaries is missing or not a list"]

    failures: list[str] = []
    for game in game_summaries:
        if not isinstance(game, dict):
            continue
        game_id = as_text(game.get("game_id")) or "<unknown>"
        if not game.get("comparison_eligible"):
            reasons = normalize_reasons(game.get("blocking_reasons"))
            core = [reason for reason in reasons if reason in CORE_BLOCKING_REASONS]
            if core:
                failures.append(f"{game_id} has core blocking reasons: {', '.join(core)}")
        if not game.get("winner"):
            failures.append(f"{game_id} has no winner")
        if as_int(game.get("event_count")) <= 0:
            failures.append(f"{game_id} has no events")
        if as_int(game.get("speech_count")) <= 0:
            failures.append(f"{game_id} has no public speeches")
        if as_int(game.get("vote_count")) <= 0 and as_int(game.get("player_count")) >= 5:
            failures.append(f"{game_id} has no votes")
    return failures


def game_warnings(report: dict[str, Any]) -> list[str]:
    game_summaries = report.get("game_summaries", [])
    if not isinstance(game_summaries, list):
        return []

    warnings: list[str] = []
    for game in game_summaries:
        if not isinstance(game, dict):
            continue
        llm_error_count = as_int(game.get("llm_error_count"))
        if llm_error_count <= 0:
            continue
        game_id = as_text(game.get("game_id")) or "<unknown>"
        warnings.append(f"{game_id} has {llm_error_count} recovered/transient LLM errors; inspect provider stability")
    return warnings


def manifest_file_checks(manifest: dict[str, Any]) -> list[str]:
    files = manifest.get("files", {}) if isinstance(manifest.get("files"), dict) else {}
    required = {
        "report_json": "report JSON",
        "report_md": "report Markdown",
        "dashboard_json": "dashboard JSON",
        "review_dashboard_html": "review dashboard HTML",
        "batch_run_json": "batch run JSON",
        "normalized_index_json": "normalized index JSON",
    }
    failures: list[str] = []
    for key, label in required.items():
        raw = files.get(key)
        if not raw:
            failures.append(f"archive manifest is missing {label}")
            continue
        if not Path(str(raw)).exists():
            failures.append(f"archive {label} does not exist: {raw}")
    return failures


def memory_snapshot_failures(manifest: dict[str, Any]) -> list[str]:
    memory = manifest.get("memory", {}) if isinstance(manifest.get("memory"), dict) else {}
    failures: list[str] = []
    for key, label in (("snapshot_before", "before memory snapshot"), ("snapshot_after", "after memory snapshot")):
        if memory.get(key) is not True:
            failures.append(f"archive manifest does not record {label}")
    for key, label in (("before_snapshot_dir", "before memory snapshot dir"), ("after_snapshot_dir", "after memory snapshot dir")):
        raw = as_text(memory.get(key))
        if not raw:
            failures.append(f"archive manifest is missing {label}")
        elif not Path(raw).exists():
            failures.append(f"{label} does not exist: {raw}")
    if memory.get("reset_before") is not True:
        failures.append("archive manifest does not record pre-run memory reset")
    return failures


def load_manifest(run: dict[str, Any], report_path: Path) -> tuple[dict[str, Any], str]:
    manifest_raw = as_text(run.get("manifest_file"))
    manifest_path = Path(manifest_raw) if manifest_raw else report_path.with_name("manifest.json")
    if not manifest_path.exists():
        return {}, f"missing archive manifest: {manifest_path}"
    return read_json(manifest_path), ""


def batch_summary(report: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    report_batch = report.get("batch_run", {}) if isinstance(report.get("batch_run"), dict) else {}
    report_summary = report_batch.get("summary", {}) if isinstance(report_batch.get("summary"), dict) else {}
    manifest_batch = manifest.get("batch", {}) if isinstance(manifest.get("batch"), dict) else {}
    return {
        "requested_games": as_int(report_batch.get("requested_games"), as_int(manifest_batch.get("requested_games"))),
        "completed": as_int(report_summary.get("completed"), as_int(manifest_batch.get("completed"))),
        "failed": as_int(report_summary.get("failed"), as_int(manifest_batch.get("failed"))),
        "timeouts": as_int(report_summary.get("timeouts"), as_int(manifest_batch.get("timeouts"))),
        "run_id": as_text(report_batch.get("run_id") or manifest_batch.get("run_id")),
        "template_id": as_text(report_batch.get("template_id")),
    }


def build_result(args: argparse.Namespace) -> dict[str, Any]:
    run: dict[str, Any] = {}
    index: dict[str, Any] = {}
    if args.report:
        report_path = args.report
    else:
        index = read_json(args.report_index)
        found = latest_run_from_index(index, args.experiment_id)
        if found is None:
            return {
                "ok": False,
                "experiment_id": args.experiment_id,
                "report_index": str(args.report_index),
                "report_file": "",
                "run": {},
                "summary": {},
                "failures": [f"no archived {run_label(args)} run found for experiment_id {args.experiment_id!r}"],
                "warnings": [],
            }
        run = found
        report_path = Path(as_text(found.get("report_file")))

    failures: list[str] = []
    warnings: list[str] = []
    if not report_path.exists():
        failures.append(f"{run_label(args)} report does not exist: {report_path}")
        return {
            "ok": False,
            "experiment_id": args.experiment_id,
            "report_index": str(args.report_index),
            "report_file": str(report_path),
            "run": run,
            "summary": {},
            "failures": failures,
            "warnings": warnings,
        }

    report = read_json(report_path)
    readiness = report.get("readiness", {}) if isinstance(report.get("readiness"), dict) else {}
    provider_names = group_names(report, "provider_summary")
    model_names = group_names(report, "model_summary")
    manifest: dict[str, Any] = {}
    manifest_error = ""

    if not args.no_require_archive:
        try:
            manifest, manifest_error = load_manifest(run, report_path)
        except Exception as exc:  # noqa: BLE001 - return stable gate payload.
            manifest_error = str(exc)
        if manifest_error:
            failures.append(manifest_error)
        elif manifest:
            failures.extend(manifest_file_checks(manifest))
            if not args.no_require_memory_snapshots:
                failures.extend(memory_snapshot_failures(manifest))

    batch = batch_summary(report, manifest)
    experiment = report.get("experiment", {}) if isinstance(report.get("experiment"), dict) else {}
    report_experiment_id = as_text(experiment.get("experiment_id"))
    completed = as_int(readiness.get("completed_game_count"), as_int(report.get("completed_game_count")))
    eligible = as_int(readiness.get("comparison_eligible_games"))
    high_priority = as_int(readiness.get("high_priority_review_games"))
    failed = as_int(batch.get("failed"))
    timeouts = as_int(batch.get("timeouts"))
    smoke = is_smoke_report(report, provider_names, model_names)
    game_summaries = report.get("game_summaries", [])

    if completed < args.min_completed:
        failures.append(f"completed_game_count is {completed}; expected at least {args.min_completed}")
    if isinstance(game_summaries, list) and len(game_summaries) < args.min_completed:
        failures.append(f"game_summaries has {len(game_summaries)} games; expected at least {args.min_completed}")
    if not args.no_require_experiment_id and report_experiment_id != args.experiment_id:
        failures.append(f"experiment_id is {report_experiment_id or '<empty>'}; expected {args.experiment_id}")
    if not args.no_require_template and as_text(batch.get("template_id")) != args.template_id:
        failures.append(f"template_id is {as_text(batch.get('template_id')) or '<empty>'}; expected {args.template_id}")
    if eligible < args.min_eligible:
        failures.append(f"comparison_eligible_games is {eligible}; expected at least {args.min_eligible}")
    if high_priority > args.max_high_priority:
        failures.append(f"high_priority_review_games is {high_priority}; expected at most {args.max_high_priority}")
    if failed > args.max_failed:
        failures.append(f"batch failed games is {failed}; expected at most {args.max_failed}")
    if timeouts > args.max_timeouts:
        failures.append(f"batch timeouts is {timeouts}; expected at most {args.max_timeouts}")
    if smoke and not args.allow_smoke:
        failures.append(f"{run_label(args)} report is smoke/no-key; {evidence_target(args)} cannot proceed from smoke evidence")
    if not provider_names:
        failures.append("provider_summary is missing")
    if not model_names:
        failures.append("model_summary is missing")
    failures.extend(game_failures(report))
    warnings.extend(game_warnings(report))

    if as_int(readiness.get("medium_priority_review_games")) > 0:
        warnings.append(f"medium-priority review games are present; inspect {run_label(args)} before proceeding")
    if report.get("overview", {}).get("sample_size_note") == "insufficient" if isinstance(report.get("overview"), dict) else False:
        warnings.append(f"{run_label(args)} sample size is insufficient for A/B conclusions; use it only for its intended gate")

    return {
        "ok": not failures,
        "experiment_id": args.experiment_id,
        "report_index": str(args.report_index),
        "report_file": str(report_path),
        "run": {
            "experiment_id": as_text(run.get("experiment_id")) or as_text(report.get("experiment", {}).get("experiment_id") if isinstance(report.get("experiment"), dict) else ""),
            "run_id": as_text(run.get("run_id") or batch.get("run_id")),
            "archive_dir": as_text(run.get("archive_dir")),
            "manifest_file": as_text(run.get("manifest_file") or report_path.with_name("manifest.json")),
        },
        "summary": {
            "completed_game_count": completed,
            "comparison_eligible_games": eligible,
            "high_priority_review_games": high_priority,
            "failed": failed,
            "timeouts": timeouts,
            "template_id": as_text(batch.get("template_id")),
            "provider_names": provider_names,
            "model_names": model_names,
            "is_smoke": smoke,
            "readiness_status": as_text(readiness.get("status")),
            "readiness_decision": as_text(readiness.get("decision")),
        },
        "failures": failures,
        "warnings": warnings,
    }


def build_error_result(args: argparse.Namespace, error: str) -> dict[str, Any]:
    return {
        "ok": False,
        "experiment_id": args.experiment_id,
        "report_index": str(args.report_index),
        "report_file": str(args.report or ""),
        "run": {},
        "summary": {},
        "failures": [error],
        "warnings": [],
    }


def print_text(result: dict[str, Any]) -> None:
    verdict = "PASS" if result["ok"] else "FAIL"
    print(f"Real canary gate: {verdict}")
    print(f"Experiment: {result.get('experiment_id')}")
    if result.get("report_file"):
        print(f"Report: {result['report_file']}")
    summary = result.get("summary", {})
    if summary:
        print(
            "Observed: "
            f"completed={summary.get('completed_game_count')}, "
            f"eligible={summary.get('comparison_eligible_games')}, "
            f"failed={summary.get('failed')}, "
            f"timeouts={summary.get('timeouts')}, "
            f"high_review={summary.get('high_priority_review_games')}, "
            f"providers={', '.join(summary.get('provider_names', [])) or '-'}, "
            f"models={', '.join(summary.get('model_names', [])) or '-'}"
        )
    if result["failures"]:
        print("Failures:")
        for failure in result["failures"]:
            print(f"- {failure}")
    if result["warnings"]:
        print("Warnings:")
        for warning in result["warnings"]:
            print(f"- {warning}")


def main() -> int:
    args = parse_args()
    try:
        result = build_result(args)
    except Exception as exc:  # noqa: BLE001 - CLI should emit stable JSON/text.
        result = build_error_result(args, str(exc))

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_text(result)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
