#!/usr/bin/env python3
"""Generate a decision artifact for a Werewolf AgentTeam A/B experiment."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import check_comparison_readiness as gate
import compare_evaluation_reports as compare


DECISION_SCHEMA_VERSION = "agentteam.experiment_decision.v1"
DECISION_INDEX_SCHEMA_VERSION = "agentteam.experiment_decision_index.v1"
DEFAULT_OUTPUT_DIR = Path("artifacts/experiment_decision")
DEFAULT_HISTORY_ROOT = Path("artifacts/experiment_decisions")
DEFAULT_KEY_METRICS = [
    "comparison_eligible_games",
    "high_priority_review_games",
    "avg_rounds",
    "avg_speeches_per_game",
    "avg_public_speech_chars",
    "avg_vote_participation_rate",
    "avg_wolf_chat_participation_rate",
    "avg_public_speech_chars_per_1k_tokens",
    "avg_llm_tokens_per_public_speech_char",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate decision.md and decision.json for a baseline/candidate experiment pair."
    )
    parser.add_argument("--baseline", required=True, type=Path, help="Baseline evaluation report JSON.")
    parser.add_argument("--candidate", required=True, type=Path, help="Candidate evaluation report JSON.")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for decision.md and decision.json. Default: {DEFAULT_OUTPUT_DIR}",
    )
    parser.add_argument(
        "--history-root",
        type=Path,
        default=DEFAULT_HISTORY_ROOT,
        help=f"Root directory for archived decision history. Default: {DEFAULT_HISTORY_ROOT}",
    )
    parser.add_argument(
        "--no-archive",
        action="store_true",
        help="Only write the latest output directory; do not archive into decision history.",
    )
    parser.add_argument("--top", type=int, default=10, help="Maximum group delta rows in Markdown. Default: 10")
    parser.add_argument(
        "--require-status",
        default=gate.DEFAULT_REQUIRED_STATUS,
        help=f"Required readiness.status for both reports. Default: {gate.DEFAULT_REQUIRED_STATUS}",
    )
    parser.add_argument(
        "--min-eligible",
        type=gate.non_negative_int,
        help="Minimum comparison-eligible games on each side. Default: max(report threshold, 10).",
    )
    parser.add_argument(
        "--min-eligible-balance",
        type=gate.ratio_0_to_1,
        default=gate.DEFAULT_MIN_ELIGIBLE_BALANCE,
        help=f"Required eligible sample balance. Default: {gate.DEFAULT_MIN_ELIGIBLE_BALANCE}",
    )
    parser.add_argument(
        "--max-high-priority",
        type=gate.non_negative_int,
        help="Optional hard limit for high-priority review games on each side.",
    )
    parser.add_argument("--strict-review", action="store_true", help="Shortcut for --max-high-priority 0.")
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
    parser.add_argument(
        "--fail-on-blocked",
        action="store_true",
        help="Exit non-zero when the generated decision status is blocked.",
    )
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def as_text(value: Any) -> str:
    return "" if value is None else str(value)


def safe_id(value: str, fallback: str) -> str:
    cleaned = "".join(char if char.isalnum() or char in "._-" else "_" for char in value.strip())
    cleaned = "_".join(part for part in cleaned.split("_") if part)
    return cleaned.strip("._") or fallback


def timestamp_id(value: str) -> str:
    return safe_id(value.replace(":", "").replace("-", "").replace("+00:00", "Z"), "decision")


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


def metric_by_name(comparison: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(item.get("metric")): item
        for item in comparison.get("metric_deltas", [])
        if isinstance(item, dict) and item.get("metric")
    }


def key_metric_deltas(comparison: dict[str, Any]) -> list[dict[str, Any]]:
    metrics = metric_by_name(comparison)
    return [metrics[name] for name in DEFAULT_KEY_METRICS if name in metrics]


def nonzero_role_deltas(comparison: dict[str, Any]) -> list[dict[str, Any]]:
    rows = comparison.get("role_diagnostic_deltas", [])
    if not isinstance(rows, list):
        return []
    changed = [
        row
        for row in rows
        if isinstance(row, dict) and compare.as_float(row.get("delta")) != 0
    ]
    return changed or [row for row in rows if isinstance(row, dict)]


def status_from_gate(gate_result: dict[str, Any]) -> str:
    if not gate_result.get("ok"):
        return "blocked"
    if gate_result.get("warnings"):
        return "review_required"
    return "ready_for_human_decision"


def action_from_status(status: str) -> str:
    if status == "blocked":
        return "Do not adopt the candidate. Resolve gate failures and recollect or repair data first."
    if status == "review_required":
        return "Do not auto-adopt. Review warnings and representative games, then make an explicit human decision."
    return "Gate is clean. Review deltas and representative games before explicitly adopting or rejecting the candidate."


def manual_checklist(status: str) -> list[str]:
    checklist = [
        "Confirm the experiment changed only the intended variable: model, prompt, strategy, or memory policy.",
        "Open representative games from both sides and inspect flagged or high-impact samples.",
        "Check winner deltas, behavior/efficiency deltas, and key-role diagnostic deltas together.",
        "Confirm cost and token changes are acceptable for the intended deployment volume.",
        "Record the final human decision and rationale next to the archived reports.",
    ]
    if status == "blocked":
        checklist.insert(0, "Fix all gate failures before interpreting metric deltas as evidence.")
    return checklist


def build_decision(args: argparse.Namespace) -> dict[str, Any]:
    baseline_report = gate.read_json(args.baseline)
    candidate_report = gate.read_json(args.candidate)
    gate_result = gate.build_result(
        baseline_report=baseline_report,
        candidate_report=candidate_report,
        baseline_path=args.baseline,
        candidate_path=args.candidate,
        args=args,
    )
    comparison = compare.build_comparison(args.baseline, args.candidate, baseline_report, candidate_report)
    status = status_from_gate(gate_result)
    generated_at = utc_now()
    decision_id = build_decision_id(generated_at, gate_result)
    return {
        "schema_version": DECISION_SCHEMA_VERSION,
        "decision_id": decision_id,
        "generated_at": generated_at,
        "decision": {
            "status": status,
            "adoption_allowed_by_gate": bool(gate_result.get("ok")),
            "auto_adopt": False,
            "recommended_action": action_from_status(status),
        },
        "inputs": {
            "baseline_report": str(args.baseline),
            "candidate_report": str(args.candidate),
        },
        "gate": gate_result,
        "comparison": comparison,
        "high_signal_deltas": {
            "metrics": key_metric_deltas(comparison),
            "winner_counts": comparison.get("winner_count_deltas", {}),
            "role_diagnostics": nonzero_role_deltas(comparison),
        },
        "manual_checklist": manual_checklist(status),
    }


def build_decision_id(generated_at: str, gate_result: dict[str, Any]) -> str:
    baseline = gate_result.get("baseline", {}) if isinstance(gate_result.get("baseline"), dict) else {}
    candidate = gate_result.get("candidate", {}) if isinstance(gate_result.get("candidate"), dict) else {}
    return safe_id(
        f"{timestamp_id(generated_at)}__{baseline.get('label', 'baseline')}__vs__{candidate.get('label', 'candidate')}",
        "decision",
    )


def render_summary(decision: dict[str, Any]) -> str:
    gate_result = decision["gate"]
    baseline = gate_result["baseline"]
    candidate = gate_result["candidate"]
    return table(
        ["Side", "Experiment", "Status", "Eligible/Completed/Games", "Template", "Smoke", "Provider", "Model"],
        [
            [
                "Baseline",
                baseline["label"],
                baseline["status"],
                f"{baseline['comparison_eligible_games']}/{baseline['completed_game_count']}/{baseline['game_count']}",
                baseline["template_id"] or "-",
                baseline["is_smoke"],
                ", ".join(baseline["provider_names"]) or "-",
                ", ".join(baseline["model_names"]) or "-",
            ],
            [
                "Candidate",
                candidate["label"],
                candidate["status"],
                f"{candidate['comparison_eligible_games']}/{candidate['completed_game_count']}/{candidate['game_count']}",
                candidate["template_id"] or "-",
                candidate["is_smoke"],
                ", ".join(candidate["provider_names"]) or "-",
                ", ".join(candidate["model_names"]) or "-",
            ],
        ],
    )


def render_failures(gate_result: dict[str, Any]) -> str:
    failures = gate_result.get("failures", [])
    return "\n".join(f"- {failure}" for failure in failures) if failures else "- None"


def render_warnings(gate_result: dict[str, Any]) -> str:
    warnings = gate_result.get("warnings", [])
    return "\n".join(f"- {warning}" for warning in warnings) if warnings else "- None"


def render_next_actions(gate_result: dict[str, Any]) -> str:
    actions = gate_result.get("next_actions", [])
    return "\n".join(f"- {action}" for action in actions) if actions else "- None"


def render_key_metrics(decision: dict[str, Any]) -> str:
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
            for item in decision["high_signal_deltas"]["metrics"]
        ],
    )


def render_winners(decision: dict[str, Any]) -> str:
    winner_counts = decision["high_signal_deltas"]["winner_counts"]
    return table(
        ["Winner", "Baseline", "Candidate", "Delta"],
        [
            [winner, item["baseline"], item["candidate"], item["delta"]]
            for winner, item in winner_counts.items()
        ],
    )


def render_role_diagnostics(decision: dict[str, Any]) -> str:
    rows = decision["high_signal_deltas"]["role_diagnostics"]
    return table(
        ["Role", "Metric", "Baseline", "Candidate", "Delta", "Relative Delta"],
        [
            [
                item["role"],
                item["metric"],
                compare.format_metric_value(item["baseline"], item["is_rate"]),
                compare.format_metric_value(item["candidate"], item["is_rate"]),
                compare.format_metric_value(item["delta"], item["is_rate"]),
                f"{item['relative_delta_percent']}%",
            ]
            for item in rows
        ],
    )


def render_group(rows: list[dict[str, Any]], top: int) -> str:
    return compare.render_group_table(rows, max(1, top))


def render_markdown(decision: dict[str, Any], output_dir: Path, top: int) -> str:
    decision_info = decision["decision"]
    gate_result = decision["gate"]
    comparison = decision["comparison"]
    checklist = "\n".join(f"- {item}" for item in decision["manual_checklist"])
    return f"""# Werewolf AgentTeam Experiment Decision

Generated at: `{decision['generated_at']}`

Decision id: `{decision.get('decision_id', '-')}`

JSON decision: `{output_dir / 'decision.json'}`

## Decision

- Status: `{decision_info['status']}`
- Adoption allowed by gate: `{decision_info['adoption_allowed_by_gate']}`
- Auto-adopt: `{decision_info['auto_adopt']}`
- Recommended action: {decision_info['recommended_action']}

## Compared Reports

{render_summary(decision)}

## Gate Result

- Eligible balance: {gate_result.get('eligible_balance')}

Failures:

{render_failures(gate_result)}

Warnings:

{render_warnings(gate_result)}

Next actions:

{render_next_actions(gate_result)}

## Winner Counts

{render_winners(decision)}

## Key Metric Deltas

{render_key_metrics(decision)}

## Key Role Diagnostic Deltas

{render_role_diagnostics(decision)}

## Faction Deltas

{render_group(comparison['faction_deltas'], top)}

## Role Deltas

{render_group(comparison['role_deltas'], top)}

## Provider Deltas

{render_group(comparison['provider_deltas'], top)}

## Model Deltas

{render_group(comparison['model_deltas'], top)}

## Manual Decision Checklist

{checklist}
"""


def decision_index_row(decision: dict[str, Any], archive_dir: Path) -> dict[str, Any]:
    gate_result = decision.get("gate", {}) if isinstance(decision.get("gate"), dict) else {}
    baseline = gate_result.get("baseline", {}) if isinstance(gate_result.get("baseline"), dict) else {}
    candidate = gate_result.get("candidate", {}) if isinstance(gate_result.get("candidate"), dict) else {}
    decision_info = decision.get("decision", {}) if isinstance(decision.get("decision"), dict) else {}
    inputs = decision.get("inputs", {}) if isinstance(decision.get("inputs"), dict) else {}
    failures = gate_result.get("failures", []) if isinstance(gate_result.get("failures"), list) else []
    warnings = gate_result.get("warnings", []) if isinstance(gate_result.get("warnings"), list) else []
    return {
        "decision_id": str(decision.get("decision_id", "")),
        "generated_at": str(decision.get("generated_at", "")),
        "status": str(decision_info.get("status", "")),
        "adoption_allowed_by_gate": bool(decision_info.get("adoption_allowed_by_gate")),
        "gate_ok": bool(gate_result.get("ok")),
        "failure_count": len(failures),
        "warning_count": len(warnings),
        "eligible_balance": gate_result.get("eligible_balance"),
        "baseline_label": str(baseline.get("label", "")),
        "candidate_label": str(candidate.get("label", "")),
        "baseline_report": str(inputs.get("baseline_report", "")),
        "candidate_report": str(inputs.get("candidate_report", "")),
        "archive_dir": str(archive_dir),
        "decision_json": str(archive_dir / "decision.json"),
        "decision_md": str(archive_dir / "decision.md"),
    }


def read_decision_index(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema_version": DECISION_INDEX_SCHEMA_VERSION,
            "generated_at": utc_now(),
            "history_root": str(path.parent),
            "decision_count": 0,
            "decisions": [],
        }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    decisions = data.get("decisions", [])
    return {
        "schema_version": data.get("schema_version") or DECISION_INDEX_SCHEMA_VERSION,
        "generated_at": data.get("generated_at") or utc_now(),
        "history_root": data.get("history_root") or str(path.parent),
        "decision_count": len(decisions) if isinstance(decisions, list) else 0,
        "decisions": decisions if isinstance(decisions, list) else [],
    }


def update_decision_index(history_root: Path, decision: dict[str, Any], archive_dir: Path) -> dict[str, Any]:
    index_path = history_root / "index.json"
    index = read_decision_index(index_path)
    row = decision_index_row(decision, archive_dir)
    rows = [item for item in index.get("decisions", []) if isinstance(item, dict)]
    rows = [item for item in rows if item.get("decision_id") != row["decision_id"]]
    rows.append(row)
    rows.sort(key=lambda item: (str(item.get("generated_at", "")), str(item.get("decision_id", ""))), reverse=True)
    next_index = {
        "schema_version": DECISION_INDEX_SCHEMA_VERSION,
        "generated_at": utc_now(),
        "history_root": str(history_root),
        "decision_count": len(rows),
        "latest_decision": rows[0] if rows else {},
        "decisions": rows,
    }
    write_json(index_path, next_index)
    write_json(history_root / "latest.json", rows[0] if rows else {})
    return next_index


def archive_decision(decision: dict[str, Any], history_root: Path, top: int) -> dict[str, Any]:
    decision_id = safe_id(str(decision.get("decision_id", "")), "decision")
    archive_dir = history_root / decision_id
    archive_dir.mkdir(parents=True, exist_ok=True)
    archived = dict(decision)
    archived["archive"] = {
        "history_root": str(history_root),
        "archive_dir": str(archive_dir),
        "decision_json": str(archive_dir / "decision.json"),
        "decision_md": str(archive_dir / "decision.md"),
    }
    write_json(archive_dir / "decision.json", archived)
    write_text(archive_dir / "decision.md", render_markdown(archived, archive_dir, top))
    index = update_decision_index(history_root, archived, archive_dir)
    return {
        "archive_dir": str(archive_dir),
        "decision_json": str(archive_dir / "decision.json"),
        "decision_md": str(archive_dir / "decision.md"),
        "index_json": str(history_root / "index.json"),
        "index_count": index.get("decision_count", 0),
    }


def main() -> int:
    args = parse_args()
    try:
        decision = build_decision(args)
    except Exception as exc:  # noqa: BLE001 - produce a stable CLI failure.
        print(f"Experiment decision generation failed: {exc}", file=sys.stderr)
        return 2

    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "decision.json", decision)
    write_text(args.output / "decision.md", render_markdown(decision, args.output, max(1, args.top)))
    print(f"Generated experiment decision report: {args.output / 'decision.md'}")
    print(f"Generated experiment decision data: {args.output / 'decision.json'}")
    if not args.no_archive:
        archive = archive_decision(decision, args.history_root, max(1, args.top))
        print(f"Archived experiment decision: {archive['decision_md']}")
        print(f"Updated experiment decision index: {archive['index_json']}")
    if args.fail_on_blocked and decision["decision"]["status"] == "blocked":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
