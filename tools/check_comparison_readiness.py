#!/usr/bin/env python3
"""Check whether two evaluation reports are safe to use for an A/B decision."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


DEFAULT_REQUIRED_STATUS = "ready_for_comparison"
DEFAULT_MIN_ELIGIBLE = 10
DEFAULT_MIN_ELIGIBLE_BALANCE = 0.8


def non_negative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Expected integer, got {value!r}") from exc
    if parsed < 0:
        raise argparse.ArgumentTypeError(f"Expected non-negative integer, got {value!r}")
    return parsed


def ratio_0_to_1(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Expected float, got {value!r}") from exc
    if parsed < 0 or parsed > 1:
        raise argparse.ArgumentTypeError(f"Expected value between 0 and 1, got {value!r}")
    return parsed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fail with a non-zero exit code until two reports are safe enough for an A/B decision."
    )
    parser.add_argument("--baseline", required=True, type=Path, help="Baseline evaluation report JSON.")
    parser.add_argument("--candidate", required=True, type=Path, help="Candidate evaluation report JSON.")
    parser.add_argument(
        "--require-status",
        default=DEFAULT_REQUIRED_STATUS,
        help=f"Required readiness.status for both reports. Default: {DEFAULT_REQUIRED_STATUS}",
    )
    parser.add_argument(
        "--min-eligible",
        type=non_negative_int,
        help=(
            "Minimum comparison-eligible games on each side. "
            "Default: max(report readiness.required_completed_games, 10)."
        ),
    )
    parser.add_argument(
        "--min-eligible-balance",
        type=ratio_0_to_1,
        default=DEFAULT_MIN_ELIGIBLE_BALANCE,
        help=(
            "Required min(eligible_baseline, eligible_candidate) / max(...) ratio. "
            f"Default: {DEFAULT_MIN_ELIGIBLE_BALANCE}"
        ),
    )
    parser.add_argument(
        "--max-high-priority",
        type=non_negative_int,
        help="Optional hard limit for high-priority review games on each side.",
    )
    parser.add_argument(
        "--strict-review",
        action="store_true",
        help="Shortcut for --max-high-priority 0.",
    )
    parser.add_argument(
        "--allow-smoke",
        action="store_true",
        help="Allow smoke/no-key reports. Use only for plumbing tests, not A/B decisions.",
    )
    parser.add_argument(
        "--no-require-same-template",
        action="store_true",
        help="Allow comparing reports with different batch template ids.",
    )
    parser.add_argument(
        "--no-require-provider-metadata",
        action="store_true",
        help="Allow reports with no provider/model summary metadata.",
    )
    parser.add_argument(
        "--require-same-provider",
        action="store_true",
        help="Require both reports to have the same provider_summary names.",
    )
    parser.add_argument(
        "--require-same-model",
        action="store_true",
        help="Require both reports to have the same model_summary names.",
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return parser.parse_args()


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def as_text(value: Any) -> str:
    return "" if value is None else str(value)


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object JSON: {path}")
    return data


def group_names(report: dict[str, Any], key: str) -> list[str]:
    rows = report.get(key, [])
    if not isinstance(rows, list):
        return []
    names = []
    for row in rows:
        if isinstance(row, dict) and row.get("name"):
            names.append(str(row["name"]))
    return sorted(set(names))


def experiment_id(report: dict[str, Any], fallback: str) -> str:
    experiment = report.get("experiment", {})
    if isinstance(experiment, dict) and experiment.get("experiment_id"):
        return str(experiment["experiment_id"])
    return fallback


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


def contains_smoke(value: Any) -> bool:
    return "smoke" in as_text(value).lower() or "no-key" in as_text(value).lower()


def is_smoke_report(report: dict[str, Any], provider_names: list[str], model_names: list[str]) -> bool:
    variables = experiment_variables(report)
    candidates: list[Any] = [
        experiment_id(report, ""),
        variables.get("run_mode"),
        variables.get("provider"),
        variables.get("model"),
        report.get("readiness", {}).get("status") if isinstance(report.get("readiness"), dict) else "",
    ]
    candidates.extend(experiment_tags(report))
    candidates.extend(provider_names)
    candidates.extend(model_names)
    return any(contains_smoke(value) for value in candidates)


def summarize_report(report: dict[str, Any], path: Path, fallback_label: str) -> dict[str, Any]:
    readiness = report.get("readiness", {}) if isinstance(report.get("readiness"), dict) else {}
    overview = report.get("overview", {}) if isinstance(report.get("overview"), dict) else {}
    batch_run = report.get("batch_run", {}) if isinstance(report.get("batch_run"), dict) else {}
    variables = experiment_variables(report)
    provider_names = group_names(report, "provider_summary")
    model_names = group_names(report, "model_summary")
    game_count = as_int(readiness.get("game_count"), as_int(report.get("game_count")))
    completed_game_count = as_int(readiness.get("completed_game_count"), as_int(report.get("completed_game_count")))
    eligible_games = as_int(readiness.get("comparison_eligible_games"))

    return {
        "label": experiment_id(report, fallback_label),
        "report_file": str(path),
        "template_id": as_text(batch_run.get("template_id") or variables.get("template_id")),
        "status": as_text(readiness.get("status") or "unknown"),
        "decision": as_text(readiness.get("decision") or "unknown"),
        "required_completed_games": as_int(readiness.get("required_completed_games"), DEFAULT_MIN_ELIGIBLE),
        "game_count": game_count,
        "completed_game_count": completed_game_count,
        "comparison_eligible_games": eligible_games,
        "comparison_ineligible_games": as_int(readiness.get("comparison_ineligible_games"), max(game_count - eligible_games, 0)),
        "high_priority_review_games": as_int(readiness.get("high_priority_review_games")),
        "medium_priority_review_games": as_int(readiness.get("medium_priority_review_games")),
        "sample_size_note": as_text(overview.get("sample_size_note")),
        "provider_names": provider_names,
        "model_names": model_names,
        "prompt_version": as_text(variables.get("prompt_version")),
        "strategy_version": as_text(variables.get("strategy_version")),
        "memory_mode": as_text(variables.get("memory_mode")),
        "run_mode": as_text(variables.get("run_mode")),
        "is_smoke": is_smoke_report(report, provider_names, model_names),
    }


def required_eligible_games(args: argparse.Namespace, baseline: dict[str, Any], candidate: dict[str, Any]) -> int:
    if args.min_eligible is not None:
        return args.min_eligible
    return max(
        DEFAULT_MIN_ELIGIBLE,
        as_int(baseline.get("required_completed_games")),
        as_int(candidate.get("required_completed_games")),
    )


def eligible_balance(baseline: dict[str, Any], candidate: dict[str, Any]) -> float:
    base = as_int(baseline.get("comparison_eligible_games"))
    cand = as_int(candidate.get("comparison_eligible_games"))
    larger = max(base, cand)
    if larger == 0:
        return 0.0
    return round(min(base, cand) / larger, 4)


def same_nonempty(left: str, right: str) -> bool:
    if not left and not right:
        return True
    return left == right


def build_result(
    baseline_report: dict[str, Any],
    candidate_report: dict[str, Any],
    baseline_path: Path,
    candidate_path: Path,
    args: argparse.Namespace,
) -> dict[str, Any]:
    baseline = summarize_report(baseline_report, baseline_path, "baseline")
    candidate = summarize_report(candidate_report, candidate_path, "candidate")
    min_eligible = required_eligible_games(args, baseline, candidate)
    max_high_priority = 0 if args.strict_review else args.max_high_priority
    balance = eligible_balance(baseline, candidate)
    require_same_template = not args.no_require_same_template
    require_provider_metadata = not args.no_require_provider_metadata

    failures: list[str] = []
    warnings: list[str] = []
    next_actions: list[str] = []

    for label, summary in (("baseline", baseline), ("candidate", candidate)):
        if summary["status"] != args.require_status:
            failures.append(
                f"{label} readiness.status is {summary['status']!r}; expected {args.require_status!r}"
            )
        if summary["comparison_eligible_games"] < min_eligible:
            failures.append(
                f"{label} comparison_eligible_games is {summary['comparison_eligible_games']}; expected at least {min_eligible}"
            )
        if max_high_priority is not None and summary["high_priority_review_games"] > max_high_priority:
            failures.append(
                f"{label} high_priority_review_games is {summary['high_priority_review_games']}; expected at most {max_high_priority}"
            )
        if not args.allow_smoke and summary["is_smoke"]:
            failures.append(f"{label} report appears to be smoke/no-key data")
        if require_provider_metadata and not summary["provider_names"]:
            failures.append(f"{label} provider_summary is empty")
        if require_provider_metadata and not summary["model_names"]:
            failures.append(f"{label} model_summary is empty")
        if summary["comparison_ineligible_games"] > 0:
            warnings.append(
                f"{label} has {summary['comparison_ineligible_games']} games held out of comparison"
            )
        if summary["high_priority_review_games"] > 0 and max_high_priority is None:
            warnings.append(
                f"{label} has {summary['high_priority_review_games']} high-priority review games; inspect them before adopting"
            )
        if summary["sample_size_note"] and summary["sample_size_note"] != "sufficient":
            warnings.append(f"{label} sample_size_note is {summary['sample_size_note']!r}")

    if balance < args.min_eligible_balance:
        failures.append(
            f"eligible sample balance is {balance}; expected at least {args.min_eligible_balance}"
        )
    if require_same_template and not same_nonempty(baseline["template_id"], candidate["template_id"]):
        failures.append(
            f"template_id differs: baseline={baseline['template_id']!r}, candidate={candidate['template_id']!r}"
        )
    if args.require_same_provider and baseline["provider_names"] != candidate["provider_names"]:
        failures.append(
            f"provider_summary names differ: baseline={baseline['provider_names']}, candidate={candidate['provider_names']}"
        )
    if args.require_same_model and baseline["model_names"] != candidate["model_names"]:
        failures.append(
            f"model_summary names differ: baseline={baseline['model_names']}, candidate={candidate['model_names']}"
        )

    if any(summary["is_smoke"] for summary in (baseline, candidate)) and not args.allow_smoke:
        next_actions.append("Collect a real-provider canary and baseline; smoke/no-key runs are plumbing evidence only.")
    if baseline["comparison_eligible_games"] < min_eligible or candidate["comparison_eligible_games"] < min_eligible:
        next_actions.append("Collect more completed, comparison-eligible games on the smaller side.")
    if balance < args.min_eligible_balance:
        next_actions.append("Balance the A/B sample sizes before acting on deltas.")
    if require_same_template and not same_nonempty(baseline["template_id"], candidate["template_id"]):
        next_actions.append("Rerun one side with the same game template, or disable same-template enforcement for a benchmark-only check.")
    if args.require_same_provider and baseline["provider_names"] != candidate["provider_names"]:
        next_actions.append("Use the same provider for prompt/strategy A/B, or omit --require-same-provider for provider comparisons.")
    if args.require_same_model and baseline["model_names"] != candidate["model_names"]:
        next_actions.append("Use the same model for prompt/strategy A/B, or omit --require-same-model for model comparisons.")
    if not next_actions and warnings:
        next_actions.append("Review warnings and representative games before changing defaults.")
    if not next_actions:
        next_actions.append("Run compare-experiments and review deltas plus representative games before adopting the candidate.")

    return {
        "ok": not failures,
        "policy": {
            "required_status": args.require_status,
            "min_eligible_games": min_eligible,
            "min_eligible_balance": args.min_eligible_balance,
            "max_high_priority_review_games": max_high_priority,
            "allow_smoke": bool(args.allow_smoke),
            "require_same_template": require_same_template,
            "require_provider_metadata": require_provider_metadata,
            "require_same_provider": bool(args.require_same_provider),
            "require_same_model": bool(args.require_same_model),
        },
        "eligible_balance": balance,
        "baseline": baseline,
        "candidate": candidate,
        "failures": failures,
        "warnings": warnings,
        "next_actions": next_actions,
    }


def build_error_result(baseline_path: Path, candidate_path: Path, error: str) -> dict[str, Any]:
    return {
        "ok": False,
        "baseline_file": str(baseline_path),
        "candidate_file": str(candidate_path),
        "error": error,
        "failures": [error],
        "warnings": [],
        "next_actions": ["Fix the report path or regenerate the missing evaluation report."],
    }


def print_json(result: dict[str, Any]) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))


def print_summary(label: str, summary: dict[str, Any]) -> None:
    print(
        f"{label}: {summary['label']} "
        f"status={summary['status']} "
        f"eligible={summary['comparison_eligible_games']} "
        f"completed={summary['completed_game_count']} "
        f"template={summary['template_id'] or '-'} "
        f"smoke={summary['is_smoke']}"
    )
    print(
        f"  providers={summary['provider_names'] or ['-']} "
        f"models={summary['model_names'] or ['-']}"
    )


def print_text(result: dict[str, Any]) -> None:
    if "error" in result:
        print("Comparison readiness gate: ERROR")
        print(f"Baseline: {result['baseline_file']}")
        print(f"Candidate: {result['candidate_file']}")
        print(f"Error: {result['error']}")
        return

    verdict = "PASS" if result["ok"] else "FAIL"
    policy = result["policy"]
    print(f"Comparison readiness gate: {verdict}")
    print(
        "Required: "
        f"status={policy['required_status']}, "
        f"eligible>={policy['min_eligible_games']}, "
        f"eligible_balance>={policy['min_eligible_balance']}, "
        f"allow_smoke={policy['allow_smoke']}, "
        f"same_template={policy['require_same_template']}"
    )
    if policy["max_high_priority_review_games"] is not None:
        print(f"Required: high_priority_review_games<={policy['max_high_priority_review_games']}")
    print(f"Observed eligible balance: {result['eligible_balance']}")
    print_summary("Baseline", result["baseline"])
    print_summary("Candidate", result["candidate"])

    if result["failures"]:
        print("Failures:")
        for failure in result["failures"]:
            print(f"- {failure}")

    if result["warnings"]:
        print("Warnings:")
        for warning in result["warnings"]:
            print(f"- {warning}")

    if result["next_actions"]:
        print("Next actions:")
        for action in result["next_actions"]:
            print(f"- {action}")


def main() -> int:
    args = parse_args()
    try:
        baseline = read_json(args.baseline)
        candidate = read_json(args.candidate)
    except Exception as exc:  # noqa: BLE001 - command-line tool should produce a stable failure payload.
        result = build_error_result(args.baseline, args.candidate, str(exc))
        if args.json:
            print_json(result)
        else:
            print_text(result)
        return 2

    result = build_result(
        baseline_report=baseline,
        candidate_report=candidate,
        baseline_path=args.baseline,
        candidate_path=args.candidate,
        args=args,
    )
    if args.json:
        print_json(result)
    else:
        print_text(result)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
