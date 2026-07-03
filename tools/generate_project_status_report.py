#!/usr/bin/env python3
"""Generate a handoff-oriented project status report for Werewolf AgentTeam."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import mainline_status


PROJECT_STATUS_SCHEMA_VERSION = "agentteam.project_status.v1"
DEFAULT_OUTPUT_DIR = Path("artifacts/project_status")
DEFAULT_REPORT_INDEX = Path("artifacts/report_index/index.json")
DEFAULT_DECISION_INDEX = Path("artifacts/experiment_decisions/index.json")
DEFAULT_RUN_PLAN = Path("artifacts/run_plans/real_mainline/plan.json")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate project status JSON/Markdown for handoff and review.")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for status.md and status.json. Default: {DEFAULT_OUTPUT_DIR}",
    )
    parser.add_argument(
        "--report-index",
        type=Path,
        default=DEFAULT_REPORT_INDEX,
        help=f"Report index JSON. Default: {DEFAULT_REPORT_INDEX}",
    )
    parser.add_argument(
        "--decision-index",
        type=Path,
        default=DEFAULT_DECISION_INDEX,
        help=f"Decision index JSON. Default: {DEFAULT_DECISION_INDEX}",
    )
    parser.add_argument(
        "--run-plan",
        type=Path,
        default=DEFAULT_RUN_PLAN,
        help=f"Real mainline run plan JSON. Default: {DEFAULT_RUN_PLAN}",
    )
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_optional_json(path: Path) -> tuple[dict[str, Any], str]:
    if not path.exists():
        return {}, f"missing: {path}"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - status report should collect local issues.
        return {}, f"{path}: {exc}"
    if not isinstance(data, dict):
        return {}, f"{path}: expected object JSON"
    return data, ""


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def as_text(value: Any) -> str:
    return "" if value is None else str(value)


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


def default_mainline_status_args() -> argparse.Namespace:
    return argparse.Namespace(
        base_url=mainline_status.DEFAULT_BASE_URL,
        settings=mainline_status.DEFAULT_SETTINGS,
        strategy=mainline_status.DEFAULT_STRATEGY,
        canary_config=mainline_status.DEFAULT_CANARY_CONFIG,
        baseline_config=mainline_status.DEFAULT_BASELINE_CONFIG,
        latest_batch=mainline_status.DEFAULT_LATEST_BATCH,
        report=mainline_status.DEFAULT_REPORT,
        report_index=mainline_status.DEFAULT_REPORT_INDEX,
        provider_test=False,
        fail_if_not_ready=False,
        json=True,
    )


def summarize_report_index(index: dict[str, Any], error: str, path: Path) -> dict[str, Any]:
    runs = index.get("runs", []) if isinstance(index.get("runs"), list) else []
    experiments = index.get("experiments", []) if isinstance(index.get("experiments"), list) else []
    latest = runs[0] if runs and isinstance(runs[0], dict) else {}
    return {
        "file": str(path),
        "exists": path.exists(),
        "error": error,
        "run_count": as_int(index.get("run_count"), len(runs)),
        "ready_run_count": as_int(index.get("ready_run_count")),
        "experiment_count": as_int(index.get("experiment_count"), len(experiments)),
        "latest_run": latest,
        "experiments": experiments,
    }


def summarize_decision_index(index: dict[str, Any], error: str, path: Path) -> dict[str, Any]:
    decisions = index.get("decisions", []) if isinstance(index.get("decisions"), list) else []
    latest = index.get("latest_decision", {}) if isinstance(index.get("latest_decision"), dict) else {}
    return {
        "file": str(path),
        "exists": path.exists(),
        "error": error,
        "decision_count": as_int(index.get("decision_count"), len(decisions)),
        "latest_decision": latest,
        "decisions": decisions[:10],
    }


def summarize_local_config(path_value: str) -> dict[str, Any]:
    if not path_value:
        return {
            "path": "",
            "exists": False,
            "error": "path is empty",
            "experiment_id": "",
            "expected_provider": "",
            "expected_provider_type": "",
            "expected_model": "",
            "variable_provider": "",
            "variable_model": "",
            "pricing_file": "",
            "pricing_exists": False,
            "max_estimated_cost_usd": None,
            "max_total_llm_tokens": None,
        }

    path = Path(path_value)
    data, error = read_optional_json(path)
    variables = data.get("variables", {}) if isinstance(data.get("variables"), dict) else {}
    pricing_file = str(data.get("pricing_file") or "")
    return {
        "path": str(path),
        "exists": path.exists(),
        "error": error,
        "experiment_id": str(data.get("experiment_id") or ""),
        "expected_provider": str(data.get("expected_provider") or ""),
        "expected_provider_type": str(data.get("expected_provider_type") or ""),
        "expected_model": str(data.get("expected_model") or ""),
        "variable_provider": str(variables.get("provider") or ""),
        "variable_model": str(variables.get("model") or ""),
        "pricing_file": pricing_file,
        "pricing_exists": Path(pricing_file).exists() if pricing_file else False,
        "max_estimated_cost_usd": data.get("max_estimated_cost_usd"),
        "max_total_llm_tokens": data.get("max_total_llm_tokens"),
    }


def summarize_run_plan(plan: dict[str, Any], error: str, path: Path) -> dict[str, Any]:
    local_configs = plan.get("local_configs", {}) if isinstance(plan.get("local_configs"), dict) else {}
    canary_gate = plan.get("canary_gate", {}) if isinstance(plan.get("canary_gate"), dict) else {}
    baseline_gate = plan.get("baseline_gate", {}) if isinstance(plan.get("baseline_gate"), dict) else {}
    candidate_plan = plan.get("candidate_plan", {}) if isinstance(plan.get("candidate_plan"), dict) else {}
    canary_config = str(local_configs.get("canary") or "")
    baseline_config = str(local_configs.get("baseline") or "")
    return {
        "file": str(path),
        "exists": path.exists(),
        "error": error,
        "status": str(plan.get("status") or ""),
        "safe_to_run_now": bool(plan.get("safe_to_run_now")),
        "immediate_next_command": str(plan.get("immediate_next_command") or ""),
        "blocker_count": len(plan.get("blockers", [])) if isinstance(plan.get("blockers"), list) else 0,
        "command_count": len(plan.get("commands", [])) if isinstance(plan.get("commands"), list) else 0,
        "commands": plan.get("commands", []) if isinstance(plan.get("commands"), list) else [],
        "provider_target": plan.get("provider_target", {}) if isinstance(plan.get("provider_target"), dict) else {},
        "canary_gate": canary_gate,
        "baseline_gate": baseline_gate,
        "candidate_plan": candidate_plan,
        "local_configs": {
            "canary": canary_config,
            "baseline": baseline_config,
            "canary_status": summarize_local_config(canary_config),
            "baseline_status": summarize_local_config(baseline_config),
        },
    }


def project_phase(status: dict[str, Any], run_plan: dict[str, Any]) -> str:
    gates = status.get("gates", {})
    baseline_gate = run_plan.get("baseline_gate", {}) if isinstance(run_plan.get("baseline_gate"), dict) else {}
    if baseline_gate.get("ok"):
        return "ready_for_candidate_ab"
    if gates.get("baseline_collected"):
        return "validate_real_baseline"
    if gates.get("canary_collected"):
        return "collect_real_baseline"
    if gates.get("real_provider_ready"):
        return "run_real_canary"
    return "configure_real_provider"


def build_project_status(args: argparse.Namespace) -> dict[str, Any]:
    status = mainline_status.build_status(default_mainline_status_args())
    report_index, report_index_error = read_optional_json(args.report_index)
    decision_index, decision_index_error = read_optional_json(args.decision_index)
    run_plan, run_plan_error = read_optional_json(args.run_plan)
    phase = project_phase(status, run_plan)
    gates = status.get("gates", {})
    baseline_gate = run_plan.get("baseline_gate", {}) if isinstance(run_plan.get("baseline_gate"), dict) else {}
    blockers = current_blockers(status, baseline_gate)
    next_actions = status.get("next_actions", [])
    artifacts = important_artifacts()
    return {
        "schema_version": PROJECT_STATUS_SCHEMA_VERSION,
        "generated_at": utc_now(),
        "phase": phase,
        "complete": False,
        "ready_for_real_baseline_preflight": bool(status.get("ready_for_real_baseline_preflight")),
        "ready_for_candidate_ab": bool(baseline_gate.get("ok")),
        "blockers": blockers,
        "next_actions": next_actions,
        "important_artifacts": artifacts,
        "mainline": status,
        "report_index": summarize_report_index(report_index, report_index_error, args.report_index),
        "decision_index": summarize_decision_index(decision_index, decision_index_error, args.decision_index),
        "run_plan": summarize_run_plan(run_plan, run_plan_error, args.run_plan),
        "handoff": {
            "current_blockers": blockers,
            "next_actions": next_actions,
            "important_artifacts": artifacts,
        },
    }


def current_blockers(status: dict[str, Any], baseline_gate: dict[str, Any]) -> list[str]:
    gates = status.get("gates", {})
    blockers: list[str] = []
    if not gates.get("real_provider_ready"):
        blockers.append("Real provider is not configured; Smoke Local cannot produce model/strategy evidence.")
    if not gates.get("canary_collected"):
        blockers.append("No real 9p_hunter canary has been collected.")
    if not gates.get("baseline_collected"):
        blockers.append("No real 9p_hunter baseline has been collected.")
    if gates.get("baseline_collected") and not baseline_gate.get("ok"):
        blockers.append("Latest real 9p_hunter baseline does not pass the baseline result gate.")
    elif not gates.get("latest_report_ready_for_comparison") and not baseline_gate.get("ok"):
        blockers.append("Latest mainline report is not ready_for_comparison.")
    return blockers


def important_artifacts() -> list[str]:
    return [
        "artifacts/project_status/status.md",
        "artifacts/project_status/status.json",
        "artifacts/run_plans/real_mainline/plan.md",
        "artifacts/run_plans/real_mainline/plan.json",
        "artifacts/report_index/index.md",
        "artifacts/report_index/index.json",
        "artifacts/experiment_decision/decision.md",
        "artifacts/experiment_decision/decision.json",
        "artifacts/experiment_decisions/index.json",
        "artifacts/evaluation_report/report.md",
        "artifacts/review_dashboard/index.html",
    ]


def render_markdown(report: dict[str, Any], output_dir: Path) -> str:
    mainline = report["mainline"]
    provider = mainline.get("provider", {}).get("runtime_provider", {})
    strategy = mainline.get("strategy", {})
    gates = mainline.get("gates", {})
    latest_batch = mainline.get("latest_batch", {})
    latest_report = mainline.get("report", {})
    report_index = report.get("report_index", {})
    decision_index = report.get("decision_index", {})
    latest_decision = decision_index.get("latest_decision", {})
    run_plan = report.get("run_plan", {})
    run_plan_target = run_plan.get("provider_target", {}) if isinstance(run_plan.get("provider_target"), dict) else {}
    run_plan_configs = run_plan.get("local_configs", {}) if isinstance(run_plan.get("local_configs"), dict) else {}
    canary_config_status = (
        run_plan_configs.get("canary_status", {}) if isinstance(run_plan_configs.get("canary_status"), dict) else {}
    )
    baseline_config_status = (
        run_plan_configs.get("baseline_status", {}) if isinstance(run_plan_configs.get("baseline_status"), dict) else {}
    )
    canary_gate = run_plan.get("canary_gate", {}) if isinstance(run_plan.get("canary_gate"), dict) else {}
    baseline_gate = run_plan.get("baseline_gate", {}) if isinstance(run_plan.get("baseline_gate"), dict) else {}
    candidate_plan = run_plan.get("candidate_plan", {}) if isinstance(run_plan.get("candidate_plan"), dict) else {}

    gate_rows = [[key, value] for key, value in gates.items()]
    artifact_rows = [[item] for item in report["handoff"]["important_artifacts"]]
    experiment_rows = [
        [
            item.get("experiment_id", "-"),
            item.get("run_count", 0),
            item.get("ready_run_count", 0),
            item.get("latest_run_id", "-"),
            item.get("latest_readiness_status", "-"),
            f"{item.get('latest_comparison_eligible_games', 0)}/{item.get('latest_completed_game_count', 0)}/{item.get('latest_game_count', 0)}",
        ]
        for item in report_index.get("experiments", [])
        if isinstance(item, dict)
    ]
    decision_rows = [
        [
            item.get("generated_at", "-"),
            item.get("status", "-"),
            item.get("baseline_label", "-"),
            item.get("candidate_label", "-"),
            item.get("failure_count", 0),
            item.get("warning_count", 0),
            item.get("archive_dir", "-"),
        ]
        for item in decision_index.get("decisions", [])
        if isinstance(item, dict)
    ]

    blockers = "\n".join(f"- {item}" for item in report["handoff"]["current_blockers"]) or "- None"
    next_actions = "\n".join(f"{index}. {item}" for index, item in enumerate(report["handoff"]["next_actions"], 1)) or "1. None"
    warnings = "\n".join(f"- {item}" for item in mainline.get("warnings", [])) or "- None"

    return f"""# Werewolf AgentTeam Project Status

Generated at: `{report['generated_at']}`

JSON status: `{output_dir / 'status.json'}`

## Summary

- Phase: `{report['phase']}`
- Complete: `{report['complete']}`
- Ready for real baseline preflight: `{report['ready_for_real_baseline_preflight']}`
- Ready for candidate A/B: `{report['ready_for_candidate_ab']}`

## Runtime

- Provider: `{provider.get('name', '-')}` / `{provider.get('provider_type', '-')}` / model `{provider.get('default_model', '-')}`
- Provider key status: `{provider.get('key_status', '-')}`
- Strategy: `{strategy.get('strategy_id', '-')}` / `{strategy.get('strategy_version', '-')}` / memory `{strategy.get('memory_mode', '-')}`
- Latest batch: `{latest_batch.get('run_id', '-')}` status `{latest_batch.get('status', '-')}` completed `{latest_batch.get('completed', 0)}/{latest_batch.get('requested_games', 0)}`
- Latest report: `{latest_report.get('status', '-')}` eligible `{latest_report.get('comparison_eligible_games', 0)}` / completed `{latest_report.get('completed_game_count', 0)}`

## Gates

{table(['Gate', 'Value'], gate_rows)}

## Blockers

{blockers}

## Next Actions

{next_actions}

## Warnings

{warnings}

## Real Run Plan

- Status: `{run_plan.get('status', '-')}`
- Safe to run now: `{run_plan.get('safe_to_run_now', False)}`
- Canary gate OK: `{canary_gate.get('ok', False)}`
- Baseline gate OK: `{baseline_gate.get('ok', False)}`
- Plan file: `{run_plan.get('file', '-')}`
- Immediate next command:

```bash
{run_plan.get('immediate_next_command', '')}
```

- Provider target: `{run_plan_target.get('name', '-')}` / `{run_plan_target.get('provider_type', '-')}` / model `{run_plan_target.get('model', '-')}`
- Local canary config: `{run_plan_configs.get('canary', '-')}` exists `{canary_config_status.get('exists', False)}` provider `{canary_config_status.get('expected_provider', '') or '-'}`
- Local baseline config: `{run_plan_configs.get('baseline', '-')}` exists `{baseline_config_status.get('exists', False)}` provider `{baseline_config_status.get('expected_provider', '') or '-'}`
- Candidate A/B ready: `{candidate_plan.get('ready', False)}`
- Candidate strategy: `{candidate_plan.get('strategy_id', '-')}` / `{candidate_plan.get('strategy_version', '-')}`
- Candidate experiment: `{candidate_plan.get('experiment_id', '-')}`
- Candidate provider/model: `{candidate_plan.get('provider', '') or '-'}` / `{candidate_plan.get('model', '') or '-'}`
- Candidate budget: pricing `{candidate_plan.get('pricing_file', '') or '-'}`, cost `{candidate_plan.get('max_estimated_cost_usd') if candidate_plan.get('max_estimated_cost_usd') is not None else '-'}`, tokens `{candidate_plan.get('max_total_llm_tokens') if candidate_plan.get('max_total_llm_tokens') is not None else '-'}`

## Report Index

- Runs: {report_index.get('run_count', 0)}
- Ready runs: {report_index.get('ready_run_count', 0)}
- Experiments: {report_index.get('experiment_count', 0)}

{table(['Experiment', 'Runs', 'Ready', 'Latest Run', 'Latest Status', 'Eligible/Completed/Games'], experiment_rows)}

## Decision Index

- Decisions: {decision_index.get('decision_count', 0)}
- Latest decision: `{latest_decision.get('decision_id', '-')}` status `{latest_decision.get('status', '-')}`

{table(['Generated', 'Status', 'Baseline', 'Candidate', 'Failures', 'Warnings', 'Archive'], decision_rows)}

## Important Artifacts

{table(['Path'], artifact_rows)}
"""


def main() -> int:
    args = parse_args()
    report = build_project_status(args)
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "status.json", report)
    write_text(args.output / "status.md", render_markdown(report, args.output))
    print(f"Generated project status report: {args.output / 'status.md'}")
    print(f"Generated project status data: {args.output / 'status.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
