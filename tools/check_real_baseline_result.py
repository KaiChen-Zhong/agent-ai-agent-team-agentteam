#!/usr/bin/env python3
"""Check whether the latest real-provider baseline is safe enough for candidate A/B work."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import check_real_canary_result as real_run_gate


DEFAULT_REPORT_INDEX = Path("artifacts/report_index/index.json")
DEFAULT_EXPERIMENT_ID = "mainline_9p_hunter_baseline_v1"
DEFAULT_TEMPLATE_ID = "9p_hunter"
DEFAULT_REQUIRED_STATUS = "ready_for_comparison"
DEFAULT_MIN_COMPLETED = 10
DEFAULT_MIN_ELIGIBLE = 10


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fail until the latest real 9p_hunter baseline is safe enough for candidate A/B decisions."
    )
    parser.add_argument("--report-index", type=Path, default=DEFAULT_REPORT_INDEX)
    parser.add_argument("--experiment-id", default=DEFAULT_EXPERIMENT_ID)
    parser.add_argument("--template-id", default=DEFAULT_TEMPLATE_ID)
    parser.add_argument("--report", type=Path, help="Optional direct baseline report JSON. Overrides report-index lookup.")
    parser.add_argument("--require-status", default=DEFAULT_REQUIRED_STATUS)
    parser.add_argument("--min-completed", type=real_run_gate.non_negative_int, default=DEFAULT_MIN_COMPLETED)
    parser.add_argument("--min-eligible", type=real_run_gate.non_negative_int, default=DEFAULT_MIN_ELIGIBLE)
    parser.add_argument("--max-high-priority", type=real_run_gate.non_negative_int, default=0)
    parser.add_argument("--max-failed", type=real_run_gate.non_negative_int, default=0)
    parser.add_argument("--max-timeouts", type=real_run_gate.non_negative_int, default=0)
    parser.add_argument("--allow-smoke", action="store_true", help="Allow smoke/no-key reports. For plumbing tests only.")
    parser.add_argument("--no-require-experiment-id", action="store_true", help="Do not require report experiment_id to match.")
    parser.add_argument("--no-require-template", action="store_true", help="Do not require the expected batch template id.")
    parser.add_argument("--no-require-archive", action="store_true", help="Do not require archived manifest/files.")
    parser.add_argument(
        "--no-require-memory-snapshots",
        action="store_true",
        help="Do not require before/after memory snapshots in the baseline archive.",
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return parser.parse_args()


def gate_args(args: argparse.Namespace) -> argparse.Namespace:
    return argparse.Namespace(
        report_index=args.report_index,
        experiment_id=args.experiment_id,
        template_id=args.template_id,
        report=args.report,
        min_completed=args.min_completed,
        min_eligible=args.min_eligible,
        max_high_priority=args.max_high_priority,
        max_failed=args.max_failed,
        max_timeouts=args.max_timeouts,
        allow_smoke=args.allow_smoke,
        no_require_experiment_id=args.no_require_experiment_id,
        no_require_template=args.no_require_template,
        no_require_archive=args.no_require_archive,
        no_require_memory_snapshots=args.no_require_memory_snapshots,
        json=args.json,
        run_label="baseline",
        evidence_target="candidate A/B",
    )


def build_result(args: argparse.Namespace) -> dict[str, Any]:
    result = real_run_gate.build_result(gate_args(args))
    summary = result.get("summary", {}) if isinstance(result.get("summary"), dict) else {}
    failures = result.get("failures", []) if isinstance(result.get("failures"), list) else []
    readiness_status = str(summary.get("readiness_status") or "")
    if readiness_status != args.require_status:
        failures.append(f"readiness.status is {readiness_status or '<empty>'}; expected {args.require_status}")
    result["ok"] = not failures
    result["failures"] = failures
    result["required_status"] = args.require_status
    result["required_completed_games"] = args.min_completed
    result["required_eligible_games"] = args.min_eligible
    return result


def build_error_result(args: argparse.Namespace, error: str) -> dict[str, Any]:
    return {
        "ok": False,
        "experiment_id": args.experiment_id,
        "report_index": str(args.report_index),
        "report_file": str(args.report or ""),
        "required_status": args.require_status,
        "required_completed_games": args.min_completed,
        "required_eligible_games": args.min_eligible,
        "run": {},
        "summary": {},
        "failures": [error],
        "warnings": [],
    }


def print_text(result: dict[str, Any]) -> None:
    verdict = "PASS" if result["ok"] else "FAIL"
    print(f"Real baseline gate: {verdict}")
    print(f"Experiment: {result.get('experiment_id')}")
    if result.get("report_file"):
        print(f"Report: {result['report_file']}")
    print(
        "Required: "
        f"status={result.get('required_status')}, "
        f"completed>={result.get('required_completed_games')}, "
        f"eligible>={result.get('required_eligible_games')}"
    )
    summary = result.get("summary", {})
    if summary:
        print(
            "Observed: "
            f"status={summary.get('readiness_status') or '-'}, "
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
