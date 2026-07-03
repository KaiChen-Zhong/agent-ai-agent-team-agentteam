#!/usr/bin/env python3
"""Summarize the yizhang mainline operating state for baseline collection."""

from __future__ import annotations

import argparse
import json
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_BASE_URL = "http://127.0.0.1:8000/api"
DEFAULT_SETTINGS = Path("repos/yizhang-werewolf-ai/backend/data/settings.json")
DEFAULT_STRATEGY = Path("repos/yizhang-werewolf-ai/backend/data/strategy_pack.json")
DEFAULT_CANARY_CONFIG = Path("configs/experiments/mainline_9p_hunter_canary.example.json")
DEFAULT_BASELINE_CONFIG = Path("configs/experiments/mainline_9p_hunter_baseline.example.json")
DEFAULT_LATEST_BATCH = Path("artifacts/batch_runs/latest.json")
DEFAULT_REPORT = Path("artifacts/evaluation_report/report.json")
DEFAULT_REPORT_INDEX = Path("artifacts/report_index/index.json")
PREFERRED_DEFAULT_MODEL = "glm-5.1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Print mainline provider, experiment, batch, and readiness status.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"Backend API base URL. Default: {DEFAULT_BASE_URL}")
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS, help=f"Settings JSON. Default: {DEFAULT_SETTINGS}")
    parser.add_argument("--strategy", type=Path, default=DEFAULT_STRATEGY, help=f"Active strategy JSON. Default: {DEFAULT_STRATEGY}")
    parser.add_argument("--canary-config", type=Path, default=DEFAULT_CANARY_CONFIG, help="Canary experiment config JSON.")
    parser.add_argument("--baseline-config", type=Path, default=DEFAULT_BASELINE_CONFIG, help="Baseline experiment config JSON.")
    parser.add_argument("--latest-batch", type=Path, default=DEFAULT_LATEST_BATCH, help="Latest batch result JSON.")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="Latest evaluation report JSON.")
    parser.add_argument("--report-index", type=Path, default=DEFAULT_REPORT_INDEX, help="Archived report index JSON.")
    parser.add_argument(
        "--provider-test",
        action="store_true",
        help="Run the backend provider JSON connectivity test. This may call a real model.",
    )
    parser.add_argument(
        "--fail-if-not-ready",
        action="store_true",
        help="Exit non-zero unless the real baseline preconditions are ready.",
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object JSON: {path}")
    return data


def read_optional_json(path: Path) -> tuple[dict[str, Any], str]:
    if not path.exists():
        return {}, f"missing: {path}"
    try:
        return read_json(path), ""
    except Exception as exc:  # noqa: BLE001 - status command should report all local issues.
        return {}, f"{path}: {exc}"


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


def bool_value(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    return bool(value)


def tcp_port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def request_json(method: str, url: str, payload: dict[str, Any] | None = None, timeout: float = 5.0) -> dict[str, Any] | list[Any]:
    data = None
    headers = {"User-Agent": "agentteam-mainline-status/1.0"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    return json.loads(body) if body else {}


def api_url(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def provider_key_status(provider: dict[str, Any]) -> str:
    explicit = str(provider.get("key_status", "")).strip()
    if explicit:
        return explicit
    provider_type = str(provider.get("provider_type", "")).strip()
    key = str(provider.get("api_key", "")).strip()
    if provider_type == "smoke_local":
        return "smoke"
    if not key:
        return "missing"
    upper = key.upper()
    if "YOUR_" in upper or "REPLACE_" in upper or "PLACEHOLDER" in upper or key == "replace-with-your-key":
        return "placeholder"
    return "configured"


def default_model_for_provider(provider: dict[str, Any]) -> str:
    models = provider.get("models", [])
    model_names = [str(model) for model in models if model] if isinstance(models, list) else []
    return PREFERRED_DEFAULT_MODEL if PREFERRED_DEFAULT_MODEL in model_names else (model_names[0] if model_names else "")


def select_default_provider(settings: dict[str, Any]) -> dict[str, Any]:
    providers = [item for item in settings.get("providers", []) if isinstance(item, dict)]
    default_name = str(settings.get("default_provider", "")).strip()
    if default_name:
        for provider in providers:
            if provider.get("name") == default_name:
                return provider
    return providers[0] if providers else {}


def summarize_provider(settings: dict[str, Any], backend_providers: dict[str, Any] | None = None) -> dict[str, Any]:
    source = "local_settings"
    provider = select_default_provider(settings)
    default_provider = str(settings.get("default_provider", ""))
    provider_count = len([item for item in settings.get("providers", []) if isinstance(item, dict)])

    if backend_providers and isinstance(backend_providers.get("providers"), list):
        source = "backend"
        default_provider = str(backend_providers.get("default_provider", default_provider))
        provider_items = [item for item in backend_providers.get("providers", []) if isinstance(item, dict)]
        provider_count = len(provider_items)
        if default_provider:
            provider = next((item for item in provider_items if item.get("name") == default_provider), provider or {})
        elif provider_items:
            provider = provider_items[0]

    provider_type = str(provider.get("provider_type", ""))
    key_status = provider_key_status(provider)
    return {
        "source": source,
        "default_provider": default_provider or str(provider.get("name", "")),
        "provider_count": provider_count,
        "runtime_provider": {
            "name": str(provider.get("name", "")),
            "provider_type": provider_type,
            "base_url": str(provider.get("base_url", "")),
            "models": provider.get("models", []) if isinstance(provider.get("models", []), list) else [],
            "default_model": str(provider.get("default_model") or default_model_for_provider(provider)),
            "key_status": key_status,
            "is_smoke": provider_type == "smoke_local",
        },
        "placeholder_provider_names": [
            str(item.get("name", ""))
            for item in settings.get("providers", [])
            if isinstance(item, dict) and provider_key_status(item) == "placeholder"
        ],
    }


def summarize_backend(base_url: str) -> dict[str, Any]:
    parsed = urllib.parse.urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    result: dict[str, Any] = {
        "base_url": base_url,
        "port_open": tcp_port_open(host, port),
        "health_ok": False,
        "health": None,
        "providers": None,
        "strategy": None,
        "error": "",
    }
    if not result["port_open"]:
        result["error"] = f"{host}:{port} is not listening"
        return result
    try:
        health = request_json("GET", api_url(base_url, "/health"))
        providers = request_json("GET", api_url(base_url, "/settings/providers"))
        strategy = request_json("GET", api_url(base_url, "/settings/strategy"))
        result.update(
            {
                "health_ok": isinstance(health, dict) and health.get("status") == "ok",
                "health": health,
                "providers": providers if isinstance(providers, dict) else None,
                "strategy": strategy if isinstance(strategy, dict) else None,
            }
        )
    except Exception as exc:  # noqa: BLE001
        result["error"] = str(exc)
    return result


def summarize_strategy(path: Path, backend: dict[str, Any]) -> dict[str, Any]:
    strategy = {}
    error = ""
    backend_strategy = backend.get("strategy", {}) if isinstance(backend.get("strategy"), dict) else {}
    if isinstance(backend_strategy.get("strategy"), dict):
        strategy = backend_strategy["strategy"]
        source = "backend"
    else:
        strategy, error = read_optional_json(path)
        source = "local_file"
    return {
        "source": source,
        "file": str(path),
        "exists": path.exists(),
        "error": error,
        "strategy_id": str(strategy.get("strategy_id", "")),
        "strategy_version": str(strategy.get("strategy_version", "")),
        "prompt_version": str(strategy.get("prompt_version", "")),
        "memory_mode": str(strategy.get("memory_mode", "")),
    }


def summarize_experiment_config(path: Path) -> dict[str, Any]:
    config, error = read_optional_json(path)
    return {
        "file": str(path),
        "exists": path.exists(),
        "error": error,
        "experiment_id": str(config.get("experiment_id", "")),
        "template_id": str(config.get("template_id", "")),
        "games": as_int(config.get("games")),
        "run_mode": str(config.get("run_mode", "")),
        "expected_provider": str(config.get("expected_provider", "")),
        "expected_provider_type": str(config.get("expected_provider_type", "")),
        "expected_model": str(config.get("expected_model", "")),
        "allow_smoke_provider": bool_value(config.get("allow_smoke_provider")),
        "allow_placeholder_keys": bool_value(config.get("allow_placeholder_keys")),
        "allow_missing_provider_key": bool_value(config.get("allow_missing_provider_key")),
        "provider_test_before": bool_value(config.get("provider_test_before")),
        "memory_snapshot_before": bool_value(config.get("memory_snapshot_before")),
        "memory_reset_before": bool_value(config.get("memory_reset_before")),
        "memory_snapshot_after": bool_value(config.get("memory_snapshot_after")),
        "max_total_llm_tokens": as_int(config.get("max_total_llm_tokens")),
        "max_estimated_cost_usd": as_float(config.get("max_estimated_cost_usd")),
        "pricing_file": str(config.get("pricing_file", "")),
        "strategy_pack_file": str(config.get("strategy_pack_file", "")),
        "memory_policy": str((config.get("variables") or {}).get("memory_policy", "")) if isinstance(config.get("variables"), dict) else "",
    }


def summarize_batch(path: Path) -> dict[str, Any]:
    batch, error = read_optional_json(path)
    summary = batch.get("summary", {}) if isinstance(batch.get("summary"), dict) else {}
    guard = batch.get("budget_guard", {}) if isinstance(batch.get("budget_guard"), dict) else {}
    archive = batch.get("archive", {}) if isinstance(batch.get("archive"), dict) else {}
    experiment = batch.get("experiment", {}) if isinstance(batch.get("experiment"), dict) else {}
    return {
        "file": str(path),
        "exists": path.exists(),
        "error": error,
        "run_id": str(batch.get("run_id", "")),
        "status": str(batch.get("status", "")),
        "run_mode": str(batch.get("run_mode", "")),
        "experiment_id": str(experiment.get("experiment_id", "")),
        "requested_games": as_int(batch.get("requested_games")),
        "started": as_int(summary.get("started")),
        "completed": as_int(summary.get("completed")),
        "failed": as_int(summary.get("failed")),
        "timeouts": as_int(summary.get("timeouts")),
        "total_llm_tokens": as_int(guard.get("total_llm_tokens")),
        "max_total_llm_tokens": as_int(guard.get("max_total_llm_tokens")),
        "estimated_cost_usd": guard.get("estimated_cost_usd"),
        "max_estimated_cost_usd": as_float(guard.get("max_estimated_cost_usd")),
        "stopped_early": bool_value(guard.get("stopped_early")),
        "stop_reason": str(guard.get("stop_reason", "")),
        "evaluation_exit_code": batch.get("evaluation_exit_code"),
        "archive_dir": str(archive.get("archive_dir", "")),
        "updated_at": str(batch.get("updated_at", "")),
        "completed_at": str(batch.get("completed_at", "")),
        "resume_count": as_int((batch.get("resume") or {}).get("resume_count")) if isinstance(batch.get("resume"), dict) else 0,
    }


def summarize_report(path: Path) -> dict[str, Any]:
    report, error = read_optional_json(path)
    readiness = report.get("readiness", {}) if isinstance(report.get("readiness"), dict) else {}
    experiment = report.get("experiment", {}) if isinstance(report.get("experiment"), dict) else {}
    batch_run = report.get("batch_run", {}) if isinstance(report.get("batch_run"), dict) else {}
    return {
        "file": str(path),
        "exists": path.exists(),
        "error": error,
        "experiment_id": str(experiment.get("experiment_id", "")),
        "batch_run_id": str(batch_run.get("run_id", "")),
        "batch_run_file": str(batch_run.get("batch_run_file", "")),
        "status": str(readiness.get("status", "")),
        "decision": str(readiness.get("decision", "")),
        "game_count": as_int(readiness.get("game_count"), as_int(report.get("game_count"))),
        "completed_game_count": as_int(readiness.get("completed_game_count"), as_int(report.get("completed_game_count"))),
        "required_completed_games": as_int(readiness.get("required_completed_games"), 10),
        "comparison_eligible_games": as_int(readiness.get("comparison_eligible_games")),
        "comparison_ineligible_games": as_int(readiness.get("comparison_ineligible_games")),
        "high_priority_review_games": as_int(readiness.get("high_priority_review_games")),
        "medium_priority_review_games": as_int(readiness.get("medium_priority_review_games")),
        "top_review_reasons": readiness.get("top_review_reasons", []) if isinstance(readiness.get("top_review_reasons"), list) else [],
    }


def summarize_report_index(path: Path) -> dict[str, Any]:
    data, error = read_optional_json(path)
    runs = data.get("runs", []) if isinstance(data.get("runs"), list) else []
    canary_runs = [run for run in runs if isinstance(run, dict) and run.get("experiment_id") == "mainline_9p_hunter_canary_v1"]
    baseline_runs = [run for run in runs if isinstance(run, dict) and run.get("experiment_id") == "mainline_9p_hunter_baseline_v1"]
    latest_run = runs[0] if runs and isinstance(runs[0], dict) else {}
    return {
        "file": str(path),
        "exists": path.exists(),
        "error": error,
        "run_count": as_int(data.get("run_count"), len(runs)),
        "ready_run_count": as_int(data.get("ready_run_count")),
        "experiment_count": as_int(data.get("experiment_count")),
        "latest_run": {
            "experiment_id": str(latest_run.get("experiment_id", "")),
            "run_id": str(latest_run.get("run_id", "")),
            "readiness_status": str(latest_run.get("readiness_status", "")),
            "completed_game_count": as_int(latest_run.get("completed_game_count")),
            "archive_dir": str(latest_run.get("archive_dir", "")),
        },
        "canary_run_count": len(canary_runs),
        "latest_canary": summarize_index_run(canary_runs[0]) if canary_runs else {},
        "baseline_run_count": len(baseline_runs),
        "latest_baseline": summarize_index_run(baseline_runs[0]) if baseline_runs else {},
    }


def summarize_index_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": str(run.get("run_id", "")),
        "readiness_status": str(run.get("readiness_status", "")),
        "completed_game_count": as_int(run.get("completed_game_count")),
        "comparison_eligible_games": as_int(run.get("comparison_eligible_games")),
        "high_priority_review_games": as_int(run.get("high_priority_review_games")),
        "archive_dir": str(run.get("archive_dir", "")),
    }


def run_provider_test(base_url: str, provider: dict[str, Any]) -> dict[str, Any]:
    provider_name = str(provider.get("name", "")).strip()
    if not provider_name:
        return {"enabled": True, "ok": False, "error": "no runtime provider resolved"}
    model = str(provider.get("default_model", "")).strip()
    try:
        response = request_json(
            "POST",
            api_url(base_url, f"/settings/providers/{urllib.parse.quote(provider_name)}/test"),
            {"model": model},
            timeout=140.0,
        )
        return {"enabled": True, "ok": isinstance(response, dict) and response.get("ok") is True, "result": response}
    except Exception as exc:  # noqa: BLE001
        return {"enabled": True, "ok": False, "error": str(exc)}


def build_gates(status: dict[str, Any]) -> dict[str, Any]:
    provider = status["provider"]["runtime_provider"]
    backend = status["backend"]
    report = status["report"]
    index = status["report_index"]
    batch = status["latest_batch"]
    provider_real = provider.get("provider_type") != "smoke_local" and provider.get("key_status") == "configured"
    canary_done = as_int((index.get("latest_canary") or {}).get("completed_game_count")) >= 1
    baseline_done = as_int((index.get("latest_baseline") or {}).get("completed_game_count")) >= 10
    latest_running = batch.get("status") in {"running", "evaluating", "archiving"}
    latest_batch_matches_report = not report.get("batch_run_id") or not batch.get("run_id") or report.get("batch_run_id") == batch.get("run_id")
    return {
        "backend_running": bool(backend.get("health_ok")),
        "real_provider_ready": provider_real,
        "canary_collected": canary_done,
        "baseline_collected": baseline_done,
        "latest_batch_active": latest_running,
        "latest_batch_matches_report": latest_batch_matches_report,
        "latest_report_ready_for_comparison": report.get("status") == "ready_for_comparison",
        "has_archived_runs": as_int(index.get("run_count")) > 0,
    }


def build_next_actions(status: dict[str, Any]) -> list[str]:
    gates = status["gates"]
    provider = status["provider"]["runtime_provider"]
    actions: list[str] = []
    if status["latest_batch"].get("status") in {"running", "evaluating", "archiving"}:
        actions.append(f"Resume or inspect active batch: ./scripts/run-mainline-batch.sh --resume {status['latest_batch']['file']}")
        return actions
    if not gates["latest_batch_matches_report"]:
        actions.append(f"Regenerate the mutable report for the latest batch: ./scripts/evaluate-mainline.sh --batch-run {status['latest_batch']['file']}")
    if not gates["real_provider_ready"]:
        if provider.get("provider_type") == "smoke_local":
            actions.append("Configure a real default provider with ./scripts/configure-mainline-provider.sh; Smoke Local is only for plumbing.")
        elif provider.get("key_status") in {"missing", "placeholder"}:
            actions.append("Set a real API key for the default provider, then rerun ./scripts/test-mainline-provider.sh.")
        else:
            actions.append("Review the default provider configuration before collecting real baseline data.")
    if not gates["backend_running"]:
        actions.append("Start the mainline backend/UI with ./scripts/run-mainline.sh.")
    if gates["real_provider_ready"]:
        actions.append("Run ./scripts/test-mainline-provider.sh, then ./scripts/check-mainline-baseline-ready.sh.")
    if gates["real_provider_ready"] and gates["backend_running"] and not gates["canary_collected"]:
        actions.append("Run the one-game real canary: ./scripts/run-mainline-canary.sh.")
    if gates["canary_collected"] and not gates["baseline_collected"]:
        actions.append("Run ./scripts/check-real-canary-result.sh; if it passes, run the 10-game baseline with configs/experiments/mainline_9p_hunter_baseline.local.json.")
    if gates["baseline_collected"] and not gates["latest_report_ready_for_comparison"]:
        actions.append("Run ./scripts/check-real-baseline-result.sh, then review quality flags or collect enough comparison-eligible games before model/strategy decisions.")
    if gates["baseline_collected"] and gates["latest_report_ready_for_comparison"]:
        actions.append("Run ./scripts/check-real-baseline-result.sh before using ./scripts/compare-experiments.sh for the next prompt/model/strategy A/B decision.")
    return actions


def build_status(args: argparse.Namespace) -> dict[str, Any]:
    settings, settings_error = read_optional_json(args.settings)
    backend = summarize_backend(args.base_url)
    provider = summarize_provider(settings, backend.get("providers") if isinstance(backend.get("providers"), dict) else None)
    status: dict[str, Any] = {
        "generated_at": utc_now(),
        "settings": {"file": str(args.settings), "exists": args.settings.exists(), "error": settings_error},
        "backend": backend,
        "provider": provider,
        "strategy": summarize_strategy(args.strategy, backend),
        "experiments": {
            "canary": summarize_experiment_config(args.canary_config),
            "baseline": summarize_experiment_config(args.baseline_config),
        },
        "latest_batch": summarize_batch(args.latest_batch),
        "report": summarize_report(args.report),
        "report_index": summarize_report_index(args.report_index),
        "provider_test": {"enabled": False},
    }
    if args.provider_test:
        status["provider_test"] = run_provider_test(args.base_url, provider["runtime_provider"])
    status["gates"] = build_gates(status)
    status["warnings"] = build_warnings(status)
    status["next_actions"] = build_next_actions(status)
    status["ready_for_real_baseline_preflight"] = bool(status["gates"]["backend_running"] and status["gates"]["real_provider_ready"])
    return status


def build_warnings(status: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    batch = status["latest_batch"]
    report = status["report"]
    if not status["gates"]["latest_batch_matches_report"]:
        warnings.append(
            "latest evaluation report was generated from "
            f"{report.get('batch_run_id') or report.get('batch_run_file')}, "
            f"but latest batch is {batch.get('run_id')}"
        )
    if report.get("status") == "smoke_only":
        warnings.append("latest mainline report is smoke-only; do not use it as model or strategy quality evidence")
    return warnings


def mark(ok: bool) -> str:
    return "OK" if ok else "BLOCKED"


def format_cost(value: Any) -> str:
    if value is None:
        return "-"
    return str(value)


def print_text(status: dict[str, Any]) -> None:
    provider = status["provider"]["runtime_provider"]
    backend = status["backend"]
    strategy = status["strategy"]
    canary = status["experiments"]["canary"]
    baseline = status["experiments"]["baseline"]
    batch = status["latest_batch"]
    report = status["report"]
    index = status["report_index"]
    gates = status["gates"]

    print("Mainline operator status")
    print(f"Generated: {status['generated_at']}")
    print()
    print(
        "Backend: "
        f"{mark(gates['backend_running'])} "
        f"{backend['base_url']} "
        f"({'running' if backend.get('port_open') else 'not running'})"
    )
    if backend.get("error"):
        print(f"Backend detail: {backend['error']}")
    print(
        "Runtime provider: "
        f"{provider.get('name') or '-'} / {provider.get('provider_type') or '-'} "
        f"model={provider.get('default_model') or '-'} key_status={provider.get('key_status') or '-'} "
        f"source={status['provider']['source']}"
    )
    if status["provider"].get("placeholder_provider_names"):
        print("Unused placeholder providers: " + ", ".join(status["provider"]["placeholder_provider_names"]))
    print(
        "Real baseline provider gate: "
        f"{mark(gates['real_provider_ready'])}"
    )
    print(
        "Strategy: "
        f"{strategy.get('strategy_id') or '-'} / {strategy.get('strategy_version') or '-'} "
        f"prompt={strategy.get('prompt_version') or '-'} memory={strategy.get('memory_mode') or '-'}"
    )
    print()
    print(
        "Canary config: "
        f"{canary.get('experiment_id') or '-'} template={canary.get('template_id') or '-'} "
        f"games={canary.get('games')} provider_test={canary.get('provider_test_before')} "
        f"memory_reset={canary.get('memory_reset_before')} token_guard={canary.get('max_total_llm_tokens')}"
    )
    print(
        "Baseline config: "
        f"{baseline.get('experiment_id') or '-'} template={baseline.get('template_id') or '-'} "
        f"games={baseline.get('games')} provider_test={baseline.get('provider_test_before')} "
        f"memory_reset={baseline.get('memory_reset_before')} token_guard={baseline.get('max_total_llm_tokens')}"
    )
    print()
    print(
        "Latest batch: "
        f"{batch.get('run_id') or '-'} status={batch.get('status') or '-'} "
        f"experiment={batch.get('experiment_id') or '-'} completed={batch.get('completed')}/{batch.get('requested_games')} "
        f"failed={batch.get('failed')} timeouts={batch.get('timeouts')} "
        f"tokens={batch.get('total_llm_tokens')}/{batch.get('max_total_llm_tokens')} "
        f"cost={format_cost(batch.get('estimated_cost_usd'))}/{batch.get('max_estimated_cost_usd')}"
    )
    if batch.get("stop_reason"):
        print(f"Latest batch stop reason: {batch['stop_reason']}")
    if batch.get("archive_dir"):
        print(f"Latest archived report: {batch['archive_dir']}")
    print(
        "Latest report: "
        f"experiment={report.get('experiment_id') or '-'} readiness={report.get('status') or '-'} "
        f"decision={report.get('decision') or '-'} completed={report.get('completed_game_count')} "
        f"eligible={report.get('comparison_eligible_games')} high_review={report.get('high_priority_review_games')} "
        f"batch={report.get('batch_run_id') or '-'}"
    )
    print(
        "Report index: "
        f"runs={index.get('run_count')} ready={index.get('ready_run_count')} "
        f"canary_runs={index.get('canary_run_count')} baseline_runs={index.get('baseline_run_count')}"
    )
    if index.get("latest_baseline"):
        latest_baseline = index["latest_baseline"]
        print(
            "Latest baseline archive: "
            f"{latest_baseline.get('run_id')} readiness={latest_baseline.get('readiness_status')} "
            f"completed={latest_baseline.get('completed_game_count')}"
        )
    print()
    if status.get("provider_test", {}).get("enabled"):
        provider_test = status["provider_test"]
        if provider_test.get("ok"):
            result = provider_test.get("result", {}) if isinstance(provider_test.get("result"), dict) else {}
            print(
                "Provider test: PASS "
                f"provider={result.get('provider', provider.get('name'))} "
                f"model={result.get('model_returned') or result.get('model_requested') or provider.get('default_model')}"
            )
        else:
            print(f"Provider test: FAIL {provider_test.get('error') or provider_test.get('result')}")
        print()
    if status.get("warnings"):
        print("Warnings:")
        for warning in status["warnings"]:
            print(f"- {warning}")
        print()
    print("Next actions:")
    for index_number, action in enumerate(status["next_actions"], 1):
        print(f"{index_number}. {action}")


def main() -> int:
    args = parse_args()
    status = build_status(args)
    if args.json:
        print(json.dumps(status, ensure_ascii=False, indent=2))
    else:
        print_text(status)
    if args.fail_if_not_ready and not status["ready_for_real_baseline_preflight"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
