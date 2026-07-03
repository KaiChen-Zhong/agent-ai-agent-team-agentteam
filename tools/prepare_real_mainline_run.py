#!/usr/bin/env python3
"""Generate the next real-provider mainline run plan and optional local configs."""

from __future__ import annotations

import argparse
import json
import shlex
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import check_real_baseline_result
import check_real_canary_result
import mainline_status


PLAN_SCHEMA_VERSION = "agentteam.real_mainline_run_plan.v1"
DEFAULT_OUTPUT_DIR = Path("artifacts/run_plans/real_mainline")
DEFAULT_CANARY_TEMPLATE = Path("configs/experiments/mainline_9p_hunter_canary.example.json")
DEFAULT_BASELINE_TEMPLATE = Path("configs/experiments/mainline_9p_hunter_baseline.example.json")
DEFAULT_CANARY_LOCAL = Path("configs/experiments/mainline_9p_hunter_canary.local.json")
DEFAULT_BASELINE_LOCAL = Path("configs/experiments/mainline_9p_hunter_baseline.local.json")
DEFAULT_CANDIDATE_STRATEGY_ID = "evidence_first"
DEFAULT_CANDIDATE_STRATEGY_VERSION = "evidence_first.v1"
DEFAULT_CANDIDATE_DESCRIPTION = "Require stronger public evidence before accusations."


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prepare the real-provider canary/baseline run plan for the yizhang mainline."
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--canary-template", type=Path, default=DEFAULT_CANARY_TEMPLATE)
    parser.add_argument("--baseline-template", type=Path, default=DEFAULT_BASELINE_TEMPLATE)
    parser.add_argument("--canary-local", type=Path, default=DEFAULT_CANARY_LOCAL)
    parser.add_argument("--baseline-local", type=Path, default=DEFAULT_BASELINE_LOCAL)
    parser.add_argument("--provider", help="Expected real default provider name. Defaults to current runtime provider.")
    parser.add_argument("--provider-type", help="Expected provider type. Defaults to current runtime provider type.")
    parser.add_argument("--model", help="Expected default model. Defaults to current runtime provider default model.")
    parser.add_argument("--pricing", type=Path, help="Optional pricing JSON to attach to generated local configs.")
    parser.add_argument("--canary-cost-usd", type=float, help="Optional canary cost guard for generated local config.")
    parser.add_argument("--baseline-cost-usd", type=float, help="Optional baseline cost guard for generated local config.")
    parser.add_argument("--candidate-strategy-id", default=DEFAULT_CANDIDATE_STRATEGY_ID)
    parser.add_argument("--candidate-strategy-version", default=DEFAULT_CANDIDATE_STRATEGY_VERSION)
    parser.add_argument("--candidate-description", default=DEFAULT_CANDIDATE_DESCRIPTION)
    parser.add_argument("--candidate-cost-usd", type=float, help="Optional candidate A/B cost guard.")
    parser.add_argument("--candidate-max-total-llm-tokens", type=int, help="Optional candidate A/B token guard.")
    parser.add_argument("--write-local-configs", action="store_true", help="Write canary/baseline .local.json configs.")
    parser.add_argument("--force", action="store_true", help="Overwrite existing local configs when writing.")
    parser.add_argument("--fail-if-blocked", action="store_true", help="Exit non-zero when the plan is not runnable now.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object JSON in {path}")
    return data


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def default_status_args() -> argparse.Namespace:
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


def provider_target(args: argparse.Namespace, status: dict[str, Any]) -> dict[str, Any]:
    runtime = status.get("provider", {}).get("runtime_provider", {})
    if not isinstance(runtime, dict):
        runtime = {}
    runtime_name = str(runtime.get("name") or "").strip()
    runtime_type = str(runtime.get("provider_type") or "").strip()
    runtime_model = str(runtime.get("default_model") or "").strip()
    explicit = bool(args.provider or args.provider_type or args.model)
    use_runtime_target = runtime_type and runtime_type != "smoke_local"
    source = "explicit" if explicit else ("runtime" if use_runtime_target else "unset")
    return {
        "name": str(args.provider or (runtime_name if use_runtime_target else "")).strip(),
        "provider_type": str(args.provider_type or (runtime_type if use_runtime_target else "")).strip(),
        "model": str(args.model or (runtime_model if use_runtime_target else "")).strip(),
        "source": source,
        "runtime_key_status": str(runtime.get("key_status") or "").strip(),
        "runtime_is_smoke": bool(runtime.get("is_smoke")),
        "runtime_matches_target": (
            bool(runtime_name)
            and bool(args.provider or use_runtime_target)
            and runtime_name == str(args.provider or runtime_name).strip()
        ),
    }


def target_complete(target: dict[str, Any]) -> bool:
    return bool(target.get("name") and target.get("provider_type") and target.get("model"))


def q(value: Any) -> str:
    return shlex.quote(str(value))


def safe_slug(value: str) -> str:
    cleaned = "".join(char if char.isalnum() or char in "_.-" else "_" for char in value.strip())
    return cleaned.strip("._") or "candidate"


def candidate_slug(strategy_id: str, strategy_version: str) -> str:
    strategy_id = safe_slug(strategy_id)
    strategy_version = safe_slug(strategy_version)
    for separator in (".", "_", "-"):
        if strategy_version == strategy_id or strategy_version.startswith(f"{strategy_id}{separator}"):
            return strategy_version
    return f"{strategy_id}_{strategy_version}"


def canary_gate_args() -> argparse.Namespace:
    return argparse.Namespace(
        report_index=mainline_status.DEFAULT_REPORT_INDEX,
        experiment_id=check_real_canary_result.DEFAULT_EXPERIMENT_ID,
        template_id=check_real_canary_result.DEFAULT_TEMPLATE_ID,
        report=None,
        min_completed=1,
        min_eligible=1,
        max_high_priority=0,
        max_failed=0,
        max_timeouts=0,
        allow_smoke=False,
        no_require_experiment_id=False,
        no_require_template=False,
        no_require_archive=False,
        no_require_memory_snapshots=False,
        json=True,
    )


def build_canary_gate() -> dict[str, Any]:
    try:
        result = check_real_canary_result.build_result(canary_gate_args())
    except Exception as exc:  # noqa: BLE001 - run plan should surface local artifact issues.
        result = {
            "ok": False,
            "experiment_id": check_real_canary_result.DEFAULT_EXPERIMENT_ID,
            "report_index": str(mainline_status.DEFAULT_REPORT_INDEX),
            "report_file": "",
            "run": {},
            "summary": {},
            "failures": [str(exc)],
            "warnings": [],
        }
    return {
        "ok": bool(result.get("ok")),
        "experiment_id": str(result.get("experiment_id") or check_real_canary_result.DEFAULT_EXPERIMENT_ID),
        "report_file": str(result.get("report_file") or ""),
        "run": result.get("run", {}) if isinstance(result.get("run"), dict) else {},
        "summary": result.get("summary", {}) if isinstance(result.get("summary"), dict) else {},
        "failure_count": len(result.get("failures", [])) if isinstance(result.get("failures"), list) else 0,
        "warning_count": len(result.get("warnings", [])) if isinstance(result.get("warnings"), list) else 0,
        "failures": result.get("failures", []) if isinstance(result.get("failures"), list) else [],
        "warnings": result.get("warnings", []) if isinstance(result.get("warnings"), list) else [],
    }


def baseline_gate_args() -> argparse.Namespace:
    return argparse.Namespace(
        report_index=mainline_status.DEFAULT_REPORT_INDEX,
        experiment_id=check_real_baseline_result.DEFAULT_EXPERIMENT_ID,
        template_id=check_real_baseline_result.DEFAULT_TEMPLATE_ID,
        report=None,
        require_status=check_real_baseline_result.DEFAULT_REQUIRED_STATUS,
        min_completed=check_real_baseline_result.DEFAULT_MIN_COMPLETED,
        min_eligible=check_real_baseline_result.DEFAULT_MIN_ELIGIBLE,
        max_high_priority=0,
        max_failed=0,
        max_timeouts=0,
        allow_smoke=False,
        no_require_experiment_id=False,
        no_require_template=False,
        no_require_archive=False,
        no_require_memory_snapshots=False,
        json=True,
    )


def build_baseline_gate() -> dict[str, Any]:
    try:
        result = check_real_baseline_result.build_result(baseline_gate_args())
    except Exception as exc:  # noqa: BLE001 - run plan should surface local artifact issues.
        result = {
            "ok": False,
            "experiment_id": check_real_baseline_result.DEFAULT_EXPERIMENT_ID,
            "report_index": str(mainline_status.DEFAULT_REPORT_INDEX),
            "report_file": "",
            "run": {},
            "summary": {},
            "failures": [str(exc)],
            "warnings": [],
            "required_status": check_real_baseline_result.DEFAULT_REQUIRED_STATUS,
            "required_completed_games": check_real_baseline_result.DEFAULT_MIN_COMPLETED,
            "required_eligible_games": check_real_baseline_result.DEFAULT_MIN_ELIGIBLE,
        }
    return {
        "ok": bool(result.get("ok")),
        "experiment_id": str(result.get("experiment_id") or check_real_baseline_result.DEFAULT_EXPERIMENT_ID),
        "report_file": str(result.get("report_file") or ""),
        "run": result.get("run", {}) if isinstance(result.get("run"), dict) else {},
        "summary": result.get("summary", {}) if isinstance(result.get("summary"), dict) else {},
        "required_status": str(result.get("required_status") or check_real_baseline_result.DEFAULT_REQUIRED_STATUS),
        "required_completed_games": int(result.get("required_completed_games") or check_real_baseline_result.DEFAULT_MIN_COMPLETED),
        "required_eligible_games": int(result.get("required_eligible_games") or check_real_baseline_result.DEFAULT_MIN_ELIGIBLE),
        "failure_count": len(result.get("failures", [])) if isinstance(result.get("failures"), list) else 0,
        "warning_count": len(result.get("warnings", [])) if isinstance(result.get("warnings"), list) else 0,
        "failures": result.get("failures", []) if isinstance(result.get("failures"), list) else [],
        "warnings": result.get("warnings", []) if isinstance(result.get("warnings"), list) else [],
    }


def plan_status(status: dict[str, Any], canary_gate: dict[str, Any], baseline_gate: dict[str, Any]) -> str:
    gates = status.get("gates", {})
    latest_batch = status.get("latest_batch", {})
    if latest_batch.get("status") in {"running", "evaluating", "archiving"}:
        return "active_batch"
    if not gates.get("latest_batch_matches_report"):
        return "refresh_latest_report"
    if not gates.get("real_provider_ready"):
        return "configure_real_provider"
    if not gates.get("backend_running"):
        return "start_backend"
    if not gates.get("canary_collected"):
        return "run_real_canary"
    if not canary_gate.get("ok"):
        return "fix_real_canary"
    if not gates.get("baseline_collected"):
        return "run_real_baseline"
    if not baseline_gate.get("ok"):
        return "fix_real_baseline"
    return "ready_for_candidate_ab"


def blockers(
    status: dict[str, Any],
    target: dict[str, Any],
    canary_gate: dict[str, Any],
    baseline_gate: dict[str, Any],
) -> list[str]:
    gates = status.get("gates", {})
    items: list[str] = []
    if not target_complete(target):
        items.append("No real provider target is available; pass provider name/type/model or configure a non-smoke default provider.")
    if not gates.get("real_provider_ready"):
        items.append("Runtime default provider is not a configured real provider.")
    if not gates.get("backend_running"):
        items.append("Backend/UI is not running; start it before provider testing or game collection.")
    if gates.get("latest_batch_active"):
        items.append("A batch appears active; resume or inspect it before starting another run.")
    if not gates.get("latest_batch_matches_report"):
        items.append("Latest report does not match latest batch; regenerate evaluation before comparing experiments.")
    if gates.get("canary_collected") and not canary_gate.get("ok"):
        items.append("Latest real canary does not pass the canary result gate.")
    if gates.get("baseline_collected") and not baseline_gate.get("ok"):
        items.append("Latest real baseline does not pass the baseline result gate.")
    return items


def safe_to_run_now(status: dict[str, Any]) -> bool:
    gates = status.get("gates", {})
    return bool(gates.get("backend_running") and gates.get("real_provider_ready") and not gates.get("latest_batch_active"))


def build_candidate_plan(args: argparse.Namespace, baseline_gate: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    strategy_id = safe_slug(str(args.candidate_strategy_id))
    strategy_version = safe_slug(str(args.candidate_strategy_version))
    slug = candidate_slug(strategy_id, strategy_version)
    strategy_file = Path("configs/strategies") / f"agent_strategy.{strategy_version}.json"
    experiment_file = Path("configs/experiments") / f"mainline_9p_hunter_{slug}.example.json"
    experiment_id = f"mainline_9p_hunter_{slug}"
    baseline_report = str(baseline_gate.get("report_file") or "")
    candidate_report = f"artifacts/reports/{experiment_id}/<run_id>/report.json"
    ready = bool(baseline_gate.get("ok"))
    return {
        "ready": ready,
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
        "description": str(args.candidate_description or ""),
        "strategy_file": str(strategy_file),
        "experiment_file": str(experiment_file),
        "experiment_id": experiment_id,
        "provider": str(target.get("name") or ""),
        "provider_type": str(target.get("provider_type") or ""),
        "model": str(target.get("model") or ""),
        "provider_source": str(target.get("source") or ""),
        "pricing_file": str(args.pricing) if args.pricing else "",
        "max_estimated_cost_usd": args.candidate_cost_usd,
        "max_total_llm_tokens": args.candidate_max_total_llm_tokens,
        "baseline_report": baseline_report,
        "candidate_report_placeholder": candidate_report,
        "notes": [
            "Edit the scaffolded strategy pack before collecting candidate data.",
            "Replace <run_id> after the candidate batch is archived.",
        ],
    }


def command(id_: str, title: str, command_line: str, runnable_now: bool, purpose: str) -> dict[str, Any]:
    return {
        "id": id_,
        "title": title,
        "command": command_line,
        "runnable_now": runnable_now,
        "purpose": purpose,
    }


def command_sequence(
    status: dict[str, Any],
    target: dict[str, Any],
    args: argparse.Namespace,
    canary_gate: dict[str, Any],
    baseline_gate: dict[str, Any],
    candidate_plan: dict[str, Any],
) -> list[dict[str, Any]]:
    gates = status.get("gates", {})
    provider_name = target.get("name") or "OpenAI Compatible"
    provider_type = target.get("provider_type") or "openai_compatible"
    model = target.get("model") or "gpt-4.1-mini"
    commands: list[dict[str, Any]] = []

    if not gates.get("real_provider_ready"):
        commands.append(
            command(
                "configure_provider",
                "Configure real provider",
                "MAINLINE_API_KEY=\"replace-with-your-key\" ./scripts/configure-mainline-provider.sh "
                f"--name {q(provider_name)} --provider-type {q(provider_type)} "
                "--base-url https://api.openai.com/v1 "
                f"--models {q(model)} --api-key-env MAINLINE_API_KEY --set-default",
                True,
                "Replace Smoke Local or placeholder keys with the real backend default provider.",
            )
        )

    commands.append(
        command(
            "start_mainline",
            "Start backend/UI",
            "./scripts/run-mainline.sh",
            not gates.get("backend_running"),
            "Expose the API and Review Center for provider tests and batch collection.",
        )
    )

    write_configs_cmd = "./scripts/prepare-real-mainline-run.sh --write-local-configs"
    if target.get("name"):
        write_configs_cmd += f" --provider {q(target['name'])}"
    if target.get("provider_type"):
        write_configs_cmd += f" --provider-type {q(target['provider_type'])}"
    if target.get("model"):
        write_configs_cmd += f" --model {q(target['model'])}"
    if args.pricing:
        write_configs_cmd += f" --pricing {q(args.pricing)}"
    if args.canary_cost_usd is not None:
        write_configs_cmd += f" --canary-cost-usd {q(args.canary_cost_usd)}"
    if args.baseline_cost_usd is not None:
        write_configs_cmd += f" --baseline-cost-usd {q(args.baseline_cost_usd)}"
    commands.append(
        command(
            "write_local_configs",
            "Write local experiment configs",
            write_configs_cmd,
            target_complete(target),
            "Create canary/baseline .local.json files pinned to the exact provider and model.",
        )
    )

    provider_test_cmd = "./scripts/test-mainline-provider.sh"
    if target.get("name"):
        provider_test_cmd += f" --provider {q(target['name'])}"
    if target.get("model"):
        provider_test_cmd += f" --model {q(target['model'])}"
    commands.append(
        command(
            "test_provider",
            "Run provider JSON test",
            provider_test_cmd,
            safe_to_run_now(status),
            "Verify the configured provider can return the minimal structured response before spending game budget.",
        )
    )

    commands.append(
        command(
            "baseline_preflight",
            "Run baseline preflight",
            f"./scripts/check-mainline-baseline-ready.sh {q(args.baseline_local)}",
            safe_to_run_now(status),
            "Check backend health, provider policy, strategy pack, template availability, and dry-run batch settings.",
        )
    )

    commands.append(
        command(
            "run_canary",
            "Run one-game real canary",
            f"./scripts/run-mainline-canary.sh {q(args.canary_local)}",
            safe_to_run_now(status) and not gates.get("canary_collected"),
            "Collect one real 9p_hunter game to validate cost, logs, memory snapshots, evaluation, and archive flow.",
        )
    )

    commands.append(
        command(
            "check_canary_result",
            "Check real canary result",
            "./scripts/check-real-canary-result.sh",
            bool(gates.get("canary_collected")),
            "Block the 10-game baseline unless the latest real canary has valid logs, archive files, and memory snapshots.",
        )
    )

    commands.append(
        command(
            "run_baseline",
            "Run ten-game baseline",
            f"./scripts/run-mainline-batch.sh --config {q(args.baseline_local)}",
            safe_to_run_now(status)
            and bool(gates.get("canary_collected"))
            and bool(canary_gate.get("ok"))
            and not gates.get("baseline_collected"),
            "Collect the first reproducible real baseline for future model/prompt/strategy A/B decisions.",
        )
    )

    commands.append(
        command(
            "check_baseline_result",
            "Check real baseline result",
            "./scripts/check-real-baseline-result.sh",
            bool(gates.get("baseline_collected")),
            "Block candidate A/B work unless the latest real baseline is ready_for_comparison with complete archive and memory snapshots.",
        )
    )

    candidate_ready = bool(candidate_plan.get("ready"))
    strategy_file = Path(str(candidate_plan.get("strategy_file") or ""))
    experiment_file = Path(str(candidate_plan.get("experiment_file") or ""))
    baseline_report = str(candidate_plan.get("baseline_report") or "artifacts/reports/mainline_9p_hunter_baseline_v1/<run_id>/report.json")
    candidate_report = str(candidate_plan.get("candidate_report_placeholder") or "artifacts/reports/candidate/<run_id>/report.json")
    scaffold_candidate_cmd = [
        "./scripts/scaffold-strategy-experiment.sh",
        f"--strategy-id {q(candidate_plan.get('strategy_id') or DEFAULT_CANDIDATE_STRATEGY_ID)}",
        f"--strategy-version {q(candidate_plan.get('strategy_version') or DEFAULT_CANDIDATE_STRATEGY_VERSION)}",
        f"--description {q(candidate_plan.get('description') or DEFAULT_CANDIDATE_DESCRIPTION)}",
    ]
    if candidate_plan.get("provider"):
        scaffold_candidate_cmd.append(f"--provider {q(candidate_plan['provider'])}")
    if candidate_plan.get("provider_type"):
        scaffold_candidate_cmd.append(f"--provider-type {q(candidate_plan['provider_type'])}")
    if candidate_plan.get("model"):
        scaffold_candidate_cmd.append(f"--model {q(candidate_plan['model'])}")
    if candidate_plan.get("pricing_file"):
        scaffold_candidate_cmd.append(f"--pricing {q(candidate_plan['pricing_file'])}")
    if candidate_plan.get("max_estimated_cost_usd") is not None:
        scaffold_candidate_cmd.append(f"--max-estimated-cost-usd {q(candidate_plan['max_estimated_cost_usd'])}")
    if candidate_plan.get("max_total_llm_tokens") is not None:
        scaffold_candidate_cmd.append(f"--max-total-llm-tokens {q(candidate_plan['max_total_llm_tokens'])}")

    commands.append(
        command(
            "scaffold_candidate_strategy",
            "Scaffold candidate strategy",
            " ".join(scaffold_candidate_cmd),
            candidate_ready,
            "Create the first candidate strategy pack and matching experiment config after the real baseline is accepted.",
        )
    )
    commands.append(
        command(
            "install_candidate_strategy",
            "Install candidate strategy",
            f"./scripts/install-mainline-strategy.sh {q(strategy_file)}",
            candidate_ready and strategy_file.exists(),
            "Switch the backend strategy metadata to the edited candidate pack before the candidate batch.",
        )
    )
    commands.append(
        command(
            "candidate_dry_run",
            "Dry-run candidate batch",
            f"./scripts/run-mainline-batch.sh --config {q(experiment_file)} --dry-run",
            candidate_ready and experiment_file.exists(),
            "Check provider, strategy, template, memory, and budget policy before candidate collection.",
        )
    )
    commands.append(
        command(
            "run_candidate_batch",
            "Run candidate batch",
            f"./scripts/run-mainline-batch.sh --config {q(experiment_file)}",
            candidate_ready and experiment_file.exists() and safe_to_run_now(status),
            "Collect the candidate run under the same template and sample-size policy as the accepted baseline.",
        )
    )
    commands.append(
        command(
            "check_candidate_readiness",
            "Check candidate readiness",
            f"./scripts/check-evaluation-readiness.sh --report {q(candidate_report)}",
            False,
            "Run after replacing <run_id> with the archived candidate run id.",
        )
    )
    commands.append(
        command(
            "check_candidate_comparison",
            "Check A/B comparison gate",
            f"./scripts/check-comparison-readiness.sh --baseline {q(baseline_report)} --candidate {q(candidate_report)}",
            False,
            "Run after the candidate report is archived and readiness passes.",
        )
    )
    commands.append(
        command(
            "generate_candidate_decision",
            "Generate A/B decision artifact",
            f"./scripts/generate-experiment-decision.sh --baseline {q(baseline_report)} --candidate {q(candidate_report)}",
            False,
            "Create the decision artifact for human review after the comparison gate passes.",
        )
    )

    commands.append(
        command(
            "refresh_indexes",
            "Refresh reports and status",
            "./scripts/generate-report-index.sh && ./scripts/generate-project-status.sh",
            True,
            "Update Review Center and handoff artifacts after canary, baseline, or comparison runs.",
        )
    )
    return commands


def immediate_next_command(status_name: str, commands: list[dict[str, Any]]) -> str:
    priority_by_status = {
        "active_batch": "refresh_indexes",
        "refresh_latest_report": "refresh_indexes",
        "configure_real_provider": "configure_provider",
        "start_backend": "start_mainline",
        "run_real_canary": "run_canary",
        "fix_real_canary": "check_canary_result",
        "run_real_baseline": "run_baseline",
        "fix_real_baseline": "check_baseline_result",
        "refresh_or_extend_baseline": "refresh_indexes",
        "ready_for_candidate_ab": "scaffold_candidate_strategy",
    }
    target = priority_by_status.get(status_name, "")
    for item in commands:
        if item["id"] == target:
            return str(item["command"])
    return commands[0]["command"] if commands else ""


def build_local_config(
    template_path: Path,
    target: dict[str, Any],
    pricing: Path | None,
    cost_guard: float | None,
) -> dict[str, Any]:
    config = read_json(template_path)
    config["expected_provider"] = target["name"]
    config["expected_provider_type"] = target["provider_type"]
    config["expected_model"] = target["model"]
    if pricing:
        config["pricing_file"] = str(pricing)
    if cost_guard is not None:
        config["max_estimated_cost_usd"] = cost_guard
    variables = config.get("variables", {})
    if not isinstance(variables, dict):
        variables = {}
    variables["provider"] = target["name"]
    variables["model"] = target["model"]
    config["variables"] = variables
    return config


def maybe_write_local_configs(args: argparse.Namespace, target: dict[str, Any]) -> list[dict[str, Any]]:
    writes = [
        {"path": str(args.canary_local), "written": False, "skipped": True, "reason": "write-local-configs not requested"},
        {"path": str(args.baseline_local), "written": False, "skipped": True, "reason": "write-local-configs not requested"},
    ]
    if not args.write_local_configs:
        return writes

    if not target_complete(target):
        for item in writes:
            item["reason"] = "provider target is incomplete"
        return writes

    specs = [
        (args.canary_template, args.canary_local, args.canary_cost_usd),
        (args.baseline_template, args.baseline_local, args.baseline_cost_usd),
    ]
    results: list[dict[str, Any]] = []
    for template_path, output_path, cost_guard in specs:
        if output_path.exists() and not args.force:
            results.append(
                {
                    "path": str(output_path),
                    "written": False,
                    "skipped": True,
                    "reason": "already exists; pass --force to overwrite",
                }
            )
            continue
        config = build_local_config(template_path, target, args.pricing, cost_guard)
        write_json(output_path, config)
        results.append({"path": str(output_path), "written": True, "skipped": False, "reason": ""})
    return results


def build_plan(args: argparse.Namespace) -> dict[str, Any]:
    status = mainline_status.build_status(default_status_args())
    target = provider_target(args, status)
    canary_gate = build_canary_gate()
    baseline_gate = build_baseline_gate()
    candidate_plan = build_candidate_plan(args, baseline_gate, target)
    status_name = plan_status(status, canary_gate, baseline_gate)
    commands = command_sequence(status, target, args, canary_gate, baseline_gate, candidate_plan)
    config_writes = maybe_write_local_configs(args, target)
    return {
        "schema_version": PLAN_SCHEMA_VERSION,
        "generated_at": utc_now(),
        "status": status_name,
        "safe_to_run_now": safe_to_run_now(status),
        "immediate_next_command": immediate_next_command(status_name, commands),
        "provider_target": target,
        "canary_gate": canary_gate,
        "baseline_gate": baseline_gate,
        "candidate_plan": candidate_plan,
        "gates": status.get("gates", {}),
        "blockers": blockers(status, target, canary_gate, baseline_gate),
        "warnings": status.get("warnings", []),
        "commands": commands,
        "local_configs": {
            "canary": str(args.canary_local),
            "baseline": str(args.baseline_local),
            "canary_template": str(args.canary_template),
            "baseline_template": str(args.baseline_template),
            "config_writes": config_writes,
        },
        "artifacts": {
            "plan_json": str(args.output / "plan.json"),
            "plan_md": str(args.output / "plan.md"),
            "project_status_json": "artifacts/project_status/status.json",
            "report_index_json": "artifacts/report_index/index.json",
        },
        "mainline_status": {
            "provider": status.get("provider", {}),
            "strategy": status.get("strategy", {}),
            "latest_batch": status.get("latest_batch", {}),
            "report": status.get("report", {}),
            "report_index": status.get("report_index", {}),
        },
    }


def render_markdown(plan: dict[str, Any]) -> str:
    target = plan["provider_target"]
    canary_gate = plan.get("canary_gate", {}) if isinstance(plan.get("canary_gate"), dict) else {}
    canary_summary = canary_gate.get("summary", {}) if isinstance(canary_gate.get("summary"), dict) else {}
    baseline_gate = plan.get("baseline_gate", {}) if isinstance(plan.get("baseline_gate"), dict) else {}
    baseline_summary = baseline_gate.get("summary", {}) if isinstance(baseline_gate.get("summary"), dict) else {}
    candidate_plan = plan.get("candidate_plan", {}) if isinstance(plan.get("candidate_plan"), dict) else {}
    command_rows = "\n".join(
        f"| {item['id']} | {item['runnable_now']} | `{item['command']}` | {item['purpose']} |"
        for item in plan["commands"]
    )
    blockers_text = "\n".join(f"- {item}" for item in plan["blockers"]) or "- None"
    warnings_text = "\n".join(f"- {item}" for item in plan["warnings"]) or "- None"
    canary_failures_text = "\n".join(f"- {item}" for item in canary_gate.get("failures", [])) or "- None"
    canary_warnings_text = "\n".join(f"- {item}" for item in canary_gate.get("warnings", [])) or "- None"
    baseline_failures_text = "\n".join(f"- {item}" for item in baseline_gate.get("failures", [])) or "- None"
    baseline_warnings_text = "\n".join(f"- {item}" for item in baseline_gate.get("warnings", [])) or "- None"
    writes_text = "\n".join(
        f"- `{item['path']}`: {'written' if item['written'] else 'skipped'}"
        + (f" ({item['reason']})" if item.get("reason") else "")
        for item in plan["local_configs"]["config_writes"]
    )
    gates_text = "\n".join(f"- `{key}`: `{value}`" for key, value in plan["gates"].items())

    return f"""# Real Mainline Run Plan

Generated at: `{plan['generated_at']}`

Status: `{plan['status']}`

Safe to run now: `{plan['safe_to_run_now']}`

Immediate next command:

```bash
{plan['immediate_next_command']}
```

## Provider Target

- Provider: `{target.get('name') or '-'}`
- Type: `{target.get('provider_type') or '-'}`
- Model: `{target.get('model') or '-'}`
- Runtime key status: `{target.get('runtime_key_status') or '-'}`
- Runtime matches explicit target: `{target.get('runtime_matches_target')}`

## Gates

{gates_text}

## Canary Result Gate

- OK: `{canary_gate.get('ok', False)}`
- Report: `{canary_gate.get('report_file', '') or '-'}`
- Completed / eligible: `{canary_summary.get('completed_game_count', 0)}` / `{canary_summary.get('comparison_eligible_games', 0)}`
- Failed / timeouts / high-priority review: `{canary_summary.get('failed', 0)}` / `{canary_summary.get('timeouts', 0)}` / `{canary_summary.get('high_priority_review_games', 0)}`
- Provider: `{', '.join(canary_summary.get('provider_names', [])) if isinstance(canary_summary.get('provider_names'), list) else '-'}`
- Model: `{', '.join(canary_summary.get('model_names', [])) if isinstance(canary_summary.get('model_names'), list) else '-'}`

Canary gate failures:

{canary_failures_text}

Canary gate warnings:

{canary_warnings_text}

## Baseline Result Gate

- OK: `{baseline_gate.get('ok', False)}`
- Required status: `{baseline_gate.get('required_status', 'ready_for_comparison')}`
- Report: `{baseline_gate.get('report_file', '') or '-'}`
- Completed / eligible: `{baseline_summary.get('completed_game_count', 0)}` / `{baseline_summary.get('comparison_eligible_games', 0)}`
- Failed / timeouts / high-priority review: `{baseline_summary.get('failed', 0)}` / `{baseline_summary.get('timeouts', 0)}` / `{baseline_summary.get('high_priority_review_games', 0)}`
- Provider: `{', '.join(baseline_summary.get('provider_names', [])) if isinstance(baseline_summary.get('provider_names'), list) else '-'}`
- Model: `{', '.join(baseline_summary.get('model_names', [])) if isinstance(baseline_summary.get('model_names'), list) else '-'}`

Baseline gate failures:

{baseline_failures_text}

Baseline gate warnings:

{baseline_warnings_text}

## Candidate A/B Plan

- Ready: `{candidate_plan.get('ready', False)}`
- Strategy: `{candidate_plan.get('strategy_id', '-')}` / `{candidate_plan.get('strategy_version', '-')}`
- Strategy file: `{candidate_plan.get('strategy_file', '-')}`
- Experiment config: `{candidate_plan.get('experiment_file', '-')}`
- Experiment id: `{candidate_plan.get('experiment_id', '-')}`
- Provider: `{candidate_plan.get('provider', '') or '-'}`
- Provider type: `{candidate_plan.get('provider_type', '') or '-'}`
- Model: `{candidate_plan.get('model', '') or '-'}`
- Pricing file: `{candidate_plan.get('pricing_file', '') or '-'}`
- Max cost USD: `{candidate_plan.get('max_estimated_cost_usd') if candidate_plan.get('max_estimated_cost_usd') is not None else '-'}`
- Max LLM tokens: `{candidate_plan.get('max_total_llm_tokens') if candidate_plan.get('max_total_llm_tokens') is not None else '-'}`
- Baseline report: `{candidate_plan.get('baseline_report', '') or '-'}`
- Candidate report placeholder: `{candidate_plan.get('candidate_report_placeholder', '-')}`

## Blockers

{blockers_text}

## Warnings

{warnings_text}

## Command Sequence

| Step | Runnable now | Command | Purpose |
| --- | --- | --- | --- |
{command_rows}

## Local Configs

- Canary: `{plan['local_configs']['canary']}`
- Baseline: `{plan['local_configs']['baseline']}`

{writes_text}
"""


def main() -> int:
    args = parse_args()
    plan = build_plan(args)
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "plan.json", plan)
    write_text(args.output / "plan.md", render_markdown(plan))

    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        print(f"Generated real mainline run plan: {args.output / 'plan.md'}")
        print(f"Generated real mainline run data: {args.output / 'plan.json'}")
        print(f"Status: {plan['status']}")
        print(f"Immediate next command: {plan['immediate_next_command']}")

    if args.fail_if_blocked and not plan["safe_to_run_now"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
