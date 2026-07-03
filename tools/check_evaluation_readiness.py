#!/usr/bin/env python3
"""Check whether an evaluation report is ready for experiment comparison."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


DEFAULT_REPORT = Path("artifacts/evaluation_report/report.json")
DEFAULT_REQUIRED_STATUS = "ready_for_comparison"
DEFAULT_MIN_ELIGIBLE = 10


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
        description="Fail with a non-zero exit code until report readiness is good enough for comparison."
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=DEFAULT_REPORT,
        help=f"Evaluation report JSON. Default: {DEFAULT_REPORT}",
    )
    parser.add_argument(
        "--require-status",
        default=DEFAULT_REQUIRED_STATUS,
        help=f"Required readiness.status. Default: {DEFAULT_REQUIRED_STATUS}",
    )
    parser.add_argument(
        "--min-eligible",
        type=non_negative_int,
        help=(
            "Minimum comparison-eligible games. "
            "Default: report readiness.required_completed_games, falling back to 10."
        ),
    )
    parser.add_argument(
        "--max-high-priority",
        type=non_negative_int,
        help="Optional hard limit for high-priority review games. Not enforced by default.",
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return parser.parse_args()


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object JSON: {path}")
    return data


def normalize_reason(reason: Any) -> dict[str, Any] | None:
    if not isinstance(reason, dict):
        return None
    label = reason.get("reason")
    if not label:
        return None
    return {"reason": str(label), "count": as_int(reason.get("count"))}


def build_result(
    report: dict[str, Any],
    report_path: Path,
    required_status: str,
    min_eligible: int | None,
    max_high_priority: int | None,
) -> dict[str, Any]:
    readiness = report.get("readiness", {})
    if not isinstance(readiness, dict):
        readiness = {}

    required_eligible = (
        min_eligible
        if min_eligible is not None
        else as_int(readiness.get("required_completed_games"), DEFAULT_MIN_ELIGIBLE) or DEFAULT_MIN_ELIGIBLE
    )

    status = str(readiness.get("status") or "unknown")
    decision = str(readiness.get("decision") or "unknown")
    game_count = as_int(readiness.get("game_count"), as_int(report.get("game_count")))
    completed_game_count = as_int(
        readiness.get("completed_game_count"),
        as_int(report.get("completed_game_count")),
    )
    eligible_games = as_int(readiness.get("comparison_eligible_games"))
    ineligible_games = as_int(readiness.get("comparison_ineligible_games"), max(game_count - eligible_games, 0))
    high_priority_games = as_int(readiness.get("high_priority_review_games"))
    medium_priority_games = as_int(readiness.get("medium_priority_review_games"))
    top_review_reasons = [
        normalized
        for normalized in (normalize_reason(reason) for reason in readiness.get("top_review_reasons", []))
        if normalized is not None
    ]

    failures: list[str] = []
    warnings: list[str] = []

    if status != required_status:
        failures.append(f"readiness.status is {status!r}; expected {required_status!r}")
    if eligible_games < required_eligible:
        failures.append(
            f"comparison_eligible_games is {eligible_games}; expected at least {required_eligible}"
        )
    if max_high_priority is not None and high_priority_games > max_high_priority:
        failures.append(
            f"high_priority_review_games is {high_priority_games}; expected at most {max_high_priority}"
        )

    if ineligible_games > 0:
        warnings.append(f"{ineligible_games} games are currently held out of comparison")
    if high_priority_games > 0 and max_high_priority is None:
        warnings.append(
            f"{high_priority_games} high-priority review games remain; inspect representative failures before changing defaults"
        )

    return {
        "ok": not failures,
        "report_file": str(report_path),
        "required_status": required_status,
        "required_eligible_games": required_eligible,
        "max_high_priority_review_games": max_high_priority,
        "status": status,
        "decision": decision,
        "game_count": game_count,
        "completed_game_count": completed_game_count,
        "comparison_eligible_games": eligible_games,
        "comparison_ineligible_games": ineligible_games,
        "high_priority_review_games": high_priority_games,
        "medium_priority_review_games": medium_priority_games,
        "top_review_reasons": top_review_reasons,
        "failures": failures,
        "warnings": warnings,
    }


def build_error_result(report_path: Path, error: str) -> dict[str, Any]:
    return {
        "ok": False,
        "report_file": str(report_path),
        "error": error,
        "failures": [error],
        "warnings": [],
    }


def print_json(result: dict[str, Any]) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))


def print_text(result: dict[str, Any]) -> None:
    if "error" in result:
        print("Readiness gate: ERROR")
        print(f"Report: {result['report_file']}")
        print(f"Error: {result['error']}")
        return

    verdict = "PASS" if result["ok"] else "FAIL"
    print(f"Readiness gate: {verdict}")
    print(f"Report: {result['report_file']}")
    print(
        "Required: "
        f"status={result['required_status']}, "
        f"comparison_eligible_games>={result['required_eligible_games']}"
    )
    if result["max_high_priority_review_games"] is not None:
        print(f"Required: high_priority_review_games<={result['max_high_priority_review_games']}")
    print(
        "Observed: "
        f"status={result['status']}, "
        f"decision={result['decision']}, "
        f"games={result['game_count']}, "
        f"completed={result['completed_game_count']}, "
        f"eligible={result['comparison_eligible_games']}, "
        f"ineligible={result['comparison_ineligible_games']}, "
        f"high_review={result['high_priority_review_games']}, "
        f"medium_review={result['medium_priority_review_games']}"
    )

    if result["top_review_reasons"]:
        print("Top review reasons:")
        for reason in result["top_review_reasons"]:
            print(f"- {reason['reason']}: {reason['count']}")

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
        report = read_json(args.report)
    except Exception as exc:  # noqa: BLE001 - produce a stable CLI failure payload.
        result = build_error_result(args.report, str(exc))
        if args.json:
            print_json(result)
        else:
            print_text(result)
        return 2

    result = build_result(
        report=report,
        report_path=args.report,
        required_status=args.require_status,
        min_eligible=args.min_eligible,
        max_high_priority=args.max_high_priority,
    )
    if args.json:
        print_json(result)
    else:
        print_text(result)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
