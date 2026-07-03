#!/usr/bin/env python3
"""Run a batch of yizhang mainline games through the existing HTTP API."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_BASE_URL = "http://127.0.0.1:8000/api"
DEFAULT_OUTPUT_DIR = Path("artifacts/batch_runs")
DEFAULT_ARCHIVE_ROOT = Path("artifacts/reports")
DEFAULT_MEMORY_SNAPSHOT_ROOT = Path("artifacts/memory_snapshots")
DEFAULT_AGENT_MEMORY_DIR = Path("repos/yizhang-werewolf-ai/backend/data/agents")
DEFAULT_GAME_LOG_DIR = Path("repos/yizhang-werewolf-ai/backend/data/games")
DEFAULT_GAMES = 1
DEFAULT_TEMPLATE_ID = "9p_hunter"
DEFAULT_STEP_DELAY = 0.2
DEFAULT_POLL_INTERVAL = 5.0
DEFAULT_TIMEOUT_SECONDS = 1800.0
PREFERRED_DEFAULT_MODEL = "glm-5.1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Start yizhang quick-start games, wait for completion, and optionally evaluate results."
    )
    parser.add_argument("--config", type=Path, help="Experiment config JSON file.")
    parser.add_argument("--base-url", help=f"Backend API base URL. Default: {DEFAULT_BASE_URL}")
    parser.add_argument("--games", type=int, help=f"Number of games to run sequentially. Default: {DEFAULT_GAMES}")
    parser.add_argument("--template-id", help=f"Template id passed to quick-start. Default: {DEFAULT_TEMPLATE_ID}")
    parser.add_argument("--step-delay", type=float, help=f"Game step delay in seconds. Default: {DEFAULT_STEP_DELAY}")
    parser.add_argument("--poll-interval", type=float, help=f"Polling interval in seconds. Default: {DEFAULT_POLL_INTERVAL}")
    parser.add_argument("--timeout-seconds", type=float, help=f"Per-game timeout. Default: {DEFAULT_TIMEOUT_SECONDS:g}")
    parser.add_argument("--output", type=Path, help=f"Batch result directory. Default: {DEFAULT_OUTPUT_DIR}")
    parser.add_argument("--pricing", type=Path, help="Optional pricing JSON passed to evaluate-mainline.sh.")
    parser.add_argument("--strategy-pack", type=Path, help="Optional strategy pack JSON expected to be active in the backend.")
    parser.add_argument("--max-total-llm-tokens", type=int, help="Stop the batch before the next game when cumulative LLM tokens reach this limit.")
    parser.add_argument("--max-estimated-cost-usd", type=float, help="Stop the batch before the next game when estimated LLM cost reaches this USD limit. Requires pricing.")
    parser.add_argument("--run-mode", help="Run mode metadata and preflight policy, for example smoke or baseline.")
    parser.add_argument("--expected-provider", help="Require the backend default provider used by quick-start to match this name.")
    parser.add_argument("--expected-provider-type", help="Require the backend default provider type, for example claude or openai_compatible.")
    parser.add_argument("--expected-model", help="Require the default model selected for quick-start to match this name.")
    parser.add_argument(
        "--allow-smoke-provider",
        action="store_true",
        default=None,
        help="Allow smoke_local as the backend default provider. Default: only enabled for run_mode=smoke.",
    )
    parser.add_argument(
        "--allow-placeholder-keys",
        action="store_true",
        default=None,
        help="Allow providers whose API keys still look like placeholders.",
    )
    parser.add_argument(
        "--allow-missing-provider-key",
        action="store_true",
        default=None,
        help="Allow a non-smoke default provider with an empty API key, useful only for local no-key gateways.",
    )
    provider_test_group = parser.add_mutually_exclusive_group()
    provider_test_group.add_argument(
        "--provider-test-before",
        dest="provider_test_before",
        action="store_true",
        default=None,
        help="Run a minimal provider JSON connectivity test before starting games.",
    )
    provider_test_group.add_argument(
        "--no-provider-test-before",
        dest="provider_test_before",
        action="store_false",
        help="Skip the pre-run provider connectivity test.",
    )
    parser.add_argument(
        "--memory-snapshot-before",
        action="store_true",
        default=None,
        help="Snapshot current agent memory files before starting games.",
    )
    parser.add_argument(
        "--memory-reset-before",
        action="store_true",
        default=None,
        help="Delete existing agent memory JSON files after the pre-run snapshot and before starting games.",
    )
    parser.add_argument(
        "--memory-snapshot-after",
        action="store_true",
        default=None,
        help="Snapshot agent memory files after all games finish.",
    )
    parser.add_argument(
        "--memory-snapshot-root",
        type=Path,
        help=f"Root directory for memory snapshots. Default: {DEFAULT_MEMORY_SNAPSHOT_ROOT}",
    )
    parser.add_argument(
        "--agent-memory-dir",
        type=Path,
        help=f"Agent memory directory. Default: {DEFAULT_AGENT_MEMORY_DIR}",
    )
    parser.add_argument("--evaluate", action="store_true", default=None, help="Run ./scripts/evaluate-mainline.sh after the batch.")
    archive_group = parser.add_mutually_exclusive_group()
    archive_group.add_argument(
        "--archive",
        dest="archive",
        action="store_true",
        default=None,
        help="Archive evaluation artifacts after a successful --evaluate run. Default: enabled when evaluate is enabled.",
    )
    archive_group.add_argument(
        "--no-archive",
        dest="archive",
        action="store_false",
        help="Do not archive evaluation artifacts after --evaluate.",
    )
    parser.add_argument(
        "--archive-root",
        type=Path,
        help=f"Archive root used with --archive. Default: {DEFAULT_ARCHIVE_ROOT}",
    )
    parser.add_argument(
        "--resume",
        type=Path,
        help="Resume an interrupted batch result JSON. The runner continues missing games and reuses existing memory setup.",
    )
    parser.add_argument("--dry-run", action="store_true", default=None, help="Check backend/providers/templates without starting games.")
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def request_json(method: str, url: str, payload: dict[str, Any] | None = None, timeout: float = 20.0) -> dict[str, Any] | list[Any]:
    data = None
    headers = {"User-Agent": "agentteam-batch/1.0"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} failed with HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"{method} {url} failed: {exc.reason}") from exc

    if not body:
        return {}
    return json.loads(body)


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object in config JSON: {path}")
    return data


def read_resume_result(path: Path | None) -> dict[str, Any]:
    if not path:
        return {}
    if not path.exists():
        raise RuntimeError(f"Resume batch result not found: {path}")
    data = read_json(path)
    if not data.get("run_id"):
        raise RuntimeError(f"Resume batch result is missing run_id: {path}")
    if data.get("dry_run"):
        raise RuntimeError("Dry-run batch results cannot be resumed.")
    return data


def read_optional_json(path: Path | None) -> dict[str, Any]:
    if not path:
        return {}
    if not path.exists():
        raise RuntimeError(f"JSON file not found: {path}")
    data = read_json(path)
    data["_source_file"] = str(path)
    return data


def safe_id(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or "experiment"


def config_get(config: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in config and config[key] is not None:
            return config[key]
    return default


def nested_config_get(config: dict[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = config
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]
    return current if current is not None else default


def resolved_value(cli_value: Any, config: dict[str, Any], *keys: str, default: Any) -> Any:
    if cli_value is not None:
        return cli_value
    return config_get(config, *keys, default=default)


def resolved_bool(cli_value: bool | None, config: dict[str, Any], *keys: str, default: bool) -> bool:
    if cli_value is not None:
        return bool(cli_value)
    value = config_get(config, *keys, default=None)
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    return bool(value)


def expected_value(value: Any) -> str:
    text = str(value or "").strip()
    if text in {"backend-default", "backend_default", "default"}:
        return ""
    return text


def as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def as_float_or_none(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def pricing_value(entry: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = as_float_or_none(entry.get(key))
        if value is not None:
            return value
    return None


def match_pricing_entry(call: dict[str, Any], pricing: dict[str, Any]) -> dict[str, Any] | None:
    entries = pricing.get("prices", []) if isinstance(pricing.get("prices"), list) else []
    provider = str(call.get("provider") or "").strip().lower()
    models = [
        str(call.get("response_model") or "").strip().lower(),
        str(call.get("requested_model") or "").strip().lower(),
    ]
    models = [model for model in models if model]
    ranked_matches: list[tuple[int, dict[str, Any]]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_provider = str(entry.get("provider", "*") or "*").strip().lower()
        entry_model = str(entry.get("model", "*") or "*").strip().lower()
        if entry_provider not in {"*", provider}:
            continue
        if entry_model != "*" and entry_model not in models:
            continue
        score = (4 if entry_model in models else 0) + (2 if entry_provider == provider else 0)
        ranked_matches.append((score, entry))
    if not ranked_matches:
        return None
    return sorted(ranked_matches, key=lambda item: item[0], reverse=True)[0][1]


def estimate_llm_call_cost(call: dict[str, Any], pricing: dict[str, Any]) -> float | None:
    if not pricing:
        return None
    entry = match_pricing_entry(call, pricing)
    if not entry:
        return None
    input_price = pricing_value(entry, "input_per_1m_tokens", "prompt_per_1m_tokens", "input_per_million")
    output_price = pricing_value(entry, "output_per_1m_tokens", "completion_per_1m_tokens", "output_per_million")
    total_price = pricing_value(entry, "total_per_1m_tokens", "total_per_million")
    prompt_tokens = as_int(call.get("prompt_tokens"))
    completion_tokens = as_int(call.get("completion_tokens"))
    total_tokens = as_int(call.get("total_tokens"))
    if input_price is not None or output_price is not None:
        return (prompt_tokens * (input_price or 0.0) + completion_tokens * (output_price or 0.0)) / 1_000_000
    if total_price is not None:
        return total_tokens * total_price / 1_000_000
    return None


def summarize_llm_usage(log: dict[str, Any], pricing: dict[str, Any] | None = None) -> dict[str, Any]:
    calls = [item for item in log.get("llm_calls", []) or [] if isinstance(item, dict)]
    cost_values: list[float] = []
    unpriced_calls = 0
    for call in calls:
        existing_cost = as_float_or_none(call.get("estimated_cost_usd"))
        if existing_cost is not None:
            cost_values.append(existing_cost)
            continue
        estimated_cost = estimate_llm_call_cost(call, pricing or {})
        if estimated_cost is None:
            unpriced_calls += 1
        else:
            cost_values.append(estimated_cost)
    return {
        "llm_call_count": len(calls),
        "llm_error_count": sum(1 for call in calls if call.get("status") == "error"),
        "llm_prompt_tokens": sum(as_int(call.get("prompt_tokens")) for call in calls),
        "llm_completion_tokens": sum(as_int(call.get("completion_tokens")) for call in calls),
        "llm_total_tokens": sum(as_int(call.get("total_tokens")) for call in calls),
        "llm_estimated_cost_usd": round(sum(cost_values), 6) if cost_values else None,
        "llm_unpriced_call_count": unpriced_calls,
    }


def build_experiment_metadata(config_path: Path | None, config: dict[str, Any]) -> dict[str, Any]:
    experiment_id = str(config_get(config, "experiment_id", "id", default="ad_hoc"))
    tags = config_get(config, "tags", default=[])
    if not isinstance(tags, list):
        raise RuntimeError("Experiment config field 'tags' must be a list.")
    variables = config_get(config, "variables", default={})
    if not isinstance(variables, dict):
        raise RuntimeError("Experiment config field 'variables' must be an object.")

    return {
        "experiment_id": experiment_id,
        "config_file": str(config_path) if config_path else "",
        "description": str(config_get(config, "description", default="")),
        "owner": str(config_get(config, "owner", default="")),
        "tags": tags,
        "variables": variables,
        "notes": str(config_get(config, "notes", default="")),
    }


def read_strategy_pack_metadata(path: Path | None) -> dict[str, str]:
    if not path:
        return {}
    if not path.exists():
        raise RuntimeError(f"Strategy pack not found: {path}")
    data = read_json(path)
    return {
        "strategy_id": str(data.get("strategy_id", "")),
        "strategy_version": str(data.get("strategy_version", "")),
        "prompt_version": str(data.get("prompt_version", "")),
        "memory_mode": str(data.get("memory_mode", "")),
        "strategy_pack_file": str(path),
    }


def resolve_path_config(value: Any, default: Path) -> Path:
    if isinstance(value, Path):
        return value
    if value is None or str(value).strip() == "":
        return default
    return Path(str(value))


def resolve_run_args(args: argparse.Namespace) -> argparse.Namespace:
    resume_result = read_resume_result(args.resume)
    config_path = args.config
    if not config_path and resume_result:
        resume_config_file = str(resume_result.get("experiment", {}).get("config_file", "")).strip()
        if resume_config_file and Path(resume_config_file).exists():
            config_path = Path(resume_config_file)

    config: dict[str, Any] = {}
    if config_path:
        if not config_path.exists():
            raise RuntimeError(f"Experiment config not found: {config_path}")
        config = read_json(config_path)

    resolved = argparse.Namespace()
    resolved.config = config_path
    resolved.config_data = config
    resolved.base_url = str(resolved_value(args.base_url, config, "base_url", default=DEFAULT_BASE_URL))
    resolved.games = int(resolved_value(args.games, config, "games", "game_count", default=DEFAULT_GAMES))
    resolved.template_id = str(resolved_value(args.template_id, config, "template_id", "template", default=DEFAULT_TEMPLATE_ID))
    resolved.step_delay = float(resolved_value(args.step_delay, config, "step_delay", default=DEFAULT_STEP_DELAY))
    resolved.poll_interval = float(resolved_value(args.poll_interval, config, "poll_interval", default=DEFAULT_POLL_INTERVAL))
    resolved.timeout_seconds = float(
        resolved_value(args.timeout_seconds, config, "timeout_seconds", "per_game_timeout_seconds", default=DEFAULT_TIMEOUT_SECONDS)
    )
    output_value = resolved_value(args.output, config, "output", "output_dir", default=DEFAULT_OUTPUT_DIR)
    resolved.output = output_value if isinstance(output_value, Path) else Path(str(output_value))
    pricing_value = resolved_value(args.pricing, config, "pricing", "pricing_file", default=None)
    resolved.pricing = Path(str(pricing_value)) if pricing_value else None
    resolved.max_total_llm_tokens = int(
        resolved_value(args.max_total_llm_tokens, config, "max_total_llm_tokens", "token_budget", default=0) or 0
    )
    resolved.max_estimated_cost_usd = float(
        resolved_value(args.max_estimated_cost_usd, config, "max_estimated_cost_usd", "cost_budget_usd", default=0.0) or 0.0
    )
    strategy_pack_value = resolved_value(args.strategy_pack, config, "strategy_pack", "strategy_pack_file", default=None)
    resolved.strategy_pack = Path(str(strategy_pack_value)) if strategy_pack_value else None
    run_mode_default = str(config_get(config, "run_mode", default=nested_config_get(config, "variables", "run_mode", default="baseline")))
    resolved.run_mode = str(resolved_value(args.run_mode, config, "run_mode", default=run_mode_default))
    resolved.expected_provider = expected_value(
        resolved_value(
            args.expected_provider,
            config,
            "expected_provider",
            default=nested_config_get(config, "variables", "provider", default=""),
        )
    )
    resolved.expected_provider_type = expected_value(
        resolved_value(args.expected_provider_type, config, "expected_provider_type", default="")
    )
    resolved.expected_model = expected_value(
        resolved_value(args.expected_model, config, "expected_model", default=nested_config_get(config, "variables", "model", default=""))
    )
    allow_smoke_default = resolved.run_mode == "smoke"
    resolved.allow_smoke_provider = resolved_bool(
        args.allow_smoke_provider,
        config,
        "allow_smoke_provider",
        default=allow_smoke_default,
    )
    resolved.allow_placeholder_keys = resolved_bool(
        args.allow_placeholder_keys,
        config,
        "allow_placeholder_keys",
        default=False,
    )
    resolved.allow_missing_provider_key = resolved_bool(
        args.allow_missing_provider_key,
        config,
        "allow_missing_provider_key",
        default=False,
    )
    resolved.provider_test_before = resolved_bool(
        args.provider_test_before,
        config,
        "provider_test_before",
        default=False,
    )
    resolved.memory_snapshot_before = resolved_bool(
        args.memory_snapshot_before,
        config,
        "memory_snapshot_before",
        default=False,
    )
    resolved.memory_reset_before = resolved_bool(
        args.memory_reset_before,
        config,
        "memory_reset_before",
        default=False,
    )
    resolved.memory_snapshot_after = resolved_bool(
        args.memory_snapshot_after,
        config,
        "memory_snapshot_after",
        default=False,
    )
    resolved.memory_snapshot_root = resolve_path_config(
        resolved_value(
            args.memory_snapshot_root,
            config,
            "memory_snapshot_root",
            default=DEFAULT_MEMORY_SNAPSHOT_ROOT,
        ),
        DEFAULT_MEMORY_SNAPSHOT_ROOT,
    )
    resolved.agent_memory_dir = resolve_path_config(
        resolved_value(
            args.agent_memory_dir,
            config,
            "agent_memory_dir",
            default=DEFAULT_AGENT_MEMORY_DIR,
        ),
        DEFAULT_AGENT_MEMORY_DIR,
    )
    resolved.evaluate = bool(resolved_value(args.evaluate, config, "evaluate", default=False))
    archive_value = config_get(config, "archive", default=None)
    if args.archive is not None:
        resolved.archive = bool(args.archive)
    elif archive_value is not None:
        resolved.archive = bool(archive_value)
    else:
        resolved.archive = bool(resolved.evaluate)
    archive_root_value = resolved_value(args.archive_root, config, "archive_root", "report_archive_root", default=DEFAULT_ARCHIVE_ROOT)
    resolved.archive_root = archive_root_value if isinstance(archive_root_value, Path) else Path(str(archive_root_value))
    resolved.dry_run = bool(resolved_value(args.dry_run, config, "dry_run", default=False))
    resolved.resume = args.resume
    resolved.resume_result = resume_result
    if resume_result:
        if resolved.dry_run:
            raise RuntimeError("--resume cannot be combined with --dry-run.")
        if args.base_url is None:
            resolved.base_url = str(resume_result.get("base_url") or resolved.base_url)
        if args.template_id is None:
            resolved.template_id = str(resume_result.get("template_id") or resolved.template_id)
        if args.games is None:
            resolved.games = int(resume_result.get("requested_games") or resolved.games)
        if args.output is None and args.resume:
            resolved.output = args.resume.parent
        if args.pricing is None and resume_result.get("pricing_file"):
            resolved.pricing = Path(str(resume_result["pricing_file"]))
        if args.strategy_pack is None and resume_result.get("strategy_pack_file"):
            resolved.strategy_pack = Path(str(resume_result["strategy_pack_file"]))
        if args.run_mode is None and resume_result.get("run_mode"):
            resolved.run_mode = str(resume_result["run_mode"])

    resolved.experiment = build_experiment_metadata(config_path, config)
    if resume_result and not config:
        resolved.experiment = resume_result.get("experiment", resolved.experiment)
    strategy_metadata = read_strategy_pack_metadata(resolved.strategy_pack)
    if strategy_metadata:
        resolved.experiment["strategy_pack_file"] = strategy_metadata["strategy_pack_file"]
        variables = resolved.experiment.setdefault("variables", {})
        for key in ("strategy_version", "prompt_version", "memory_mode"):
            if strategy_metadata.get(key) and not variables.get(key):
                variables[key] = strategy_metadata[key]
    return resolved


def api_url(base_url: str, path: str, query: dict[str, Any] | None = None) -> str:
    base = base_url.rstrip("/")
    url = f"{base}/{path.lstrip('/')}"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    return url


def provider_key_status(provider: dict[str, Any]) -> str:
    status = str(provider.get("key_status", "")).strip()
    if status:
        return status
    if provider.get("provider_type") == "smoke_local":
        return "smoke"
    return "configured" if provider.get("has_key") else "missing"


def default_model_for_provider(models: list[Any]) -> str:
    model_names = [str(model) for model in models if model]
    return PREFERRED_DEFAULT_MODEL if PREFERRED_DEFAULT_MODEL in model_names else (model_names[0] if model_names else "")


def select_runtime_provider(providers_response: dict[str, Any]) -> dict[str, Any]:
    provider_items = [item for item in providers_response.get("providers", []) if isinstance(item, dict)]
    if not provider_items:
        raise RuntimeError("No LLM providers configured in backend settings.")
    default_name = str(providers_response.get("default_provider", ""))
    if default_name:
        for provider in provider_items:
            if provider.get("name") == default_name:
                return provider
    return provider_items[0]


def check_backend(
    base_url: str,
    template_id: str,
    strategy_pack: Path | None = None,
    *,
    run_mode: str = "baseline",
    expected_provider: str = "",
    expected_provider_type: str = "",
    expected_model: str = "",
    allow_smoke_provider: bool = False,
    allow_placeholder_keys: bool = False,
    allow_missing_provider_key: bool = False,
) -> dict[str, Any]:
    health = request_json("GET", api_url(base_url, "/health"))
    providers = request_json("GET", api_url(base_url, "/settings/providers"))
    templates = request_json("GET", api_url(base_url, "/games/templates/list"))
    strategy_response = request_json("GET", api_url(base_url, "/settings/strategy"))

    if not isinstance(providers, dict):
        raise RuntimeError("Unexpected providers response")
    if not isinstance(templates, list):
        raise RuntimeError("Unexpected templates response")

    template_ids = {item.get("id") for item in templates if isinstance(item, dict)}
    if template_id not in template_ids:
        raise RuntimeError(f"Template '{template_id}' not found. Available: {sorted(template_ids)}")

    provider_items = providers.get("providers", [])
    if not provider_items:
        raise RuntimeError("No LLM providers configured in backend settings.")
    runtime_provider = select_runtime_provider(providers)
    runtime_key_status = provider_key_status(runtime_provider)
    runtime_provider_type = str(runtime_provider.get("provider_type", ""))
    runtime_models = runtime_provider.get("models", [])
    runtime_model = default_model_for_provider(runtime_models if isinstance(runtime_models, list) else [])
    providers_not_configured = [
        f"{item.get('name', '')} ({provider_key_status(item)})"
        for item in provider_items
        if isinstance(item, dict) and provider_key_status(item) not in {"configured", "smoke"}
    ]
    active_strategy = strategy_response.get("strategy", {}) if isinstance(strategy_response, dict) else {}
    expected_strategy = read_strategy_pack_metadata(strategy_pack)
    strategy_mismatches = []
    if expected_strategy:
        for key in ("strategy_id", "strategy_version", "prompt_version", "memory_mode"):
            expected = expected_strategy.get(key, "")
            actual = str(active_strategy.get(key, ""))
            if expected and actual and expected != actual:
                strategy_mismatches.append(f"{key}: expected {expected}, backend {actual}")
        if strategy_mismatches:
            raise RuntimeError("Backend active strategy does not match config: " + "; ".join(strategy_mismatches))

    policy_errors = []
    runtime_provider_name = str(runtime_provider.get("name", ""))
    if expected_provider and runtime_provider_name != expected_provider:
        policy_errors.append(f"default provider expected {expected_provider}, backend {runtime_provider_name}")
    if expected_provider_type and runtime_provider_type != expected_provider_type:
        policy_errors.append(f"default provider type expected {expected_provider_type}, backend {runtime_provider_type}")
    if expected_model and runtime_model != expected_model:
        policy_errors.append(f"default model expected {expected_model}, backend {runtime_model or '<empty>'}")
    if runtime_provider_type == "smoke_local" and not allow_smoke_provider:
        policy_errors.append("default provider is smoke_local; use the smoke config or set allow_smoke_provider only for plumbing tests")
    if runtime_key_status == "placeholder" and not allow_placeholder_keys:
        policy_errors.append("default provider API key still looks like a placeholder")
    if runtime_key_status == "missing" and not allow_missing_provider_key:
        policy_errors.append("default provider API key is missing")
    if policy_errors:
        raise RuntimeError("Preflight policy failed: " + "; ".join(policy_errors))

    return {
        "health": health,
        "default_provider": providers.get("default_provider", ""),
        "runtime_provider": {
            "name": runtime_provider_name,
            "provider_type": runtime_provider_type,
            "base_url": runtime_provider.get("base_url", ""),
            "models": runtime_models if isinstance(runtime_models, list) else [],
            "default_model": runtime_model,
            "key_status": runtime_key_status,
            "is_smoke": runtime_provider_type == "smoke_local",
        },
        "preflight_policy": {
            "run_mode": run_mode,
            "expected_provider": expected_provider,
            "expected_provider_type": expected_provider_type,
            "expected_model": expected_model,
            "allow_smoke_provider": allow_smoke_provider,
            "allow_placeholder_keys": allow_placeholder_keys,
            "allow_missing_provider_key": allow_missing_provider_key,
        },
        "provider_count": len(provider_items),
        "providers_without_keys": providers_not_configured,
        "active_strategy": active_strategy,
        "expected_strategy": expected_strategy,
        "template_count": len(templates),
        "template_id": template_id,
    }


def start_quick_game(base_url: str, template_id: str, step_delay: float) -> str:
    response = request_json(
        "POST",
        api_url(
            base_url,
            "/games/templates/quick-start",
            {"template_id": template_id, "auto_advance": "true", "step_delay": step_delay},
        ),
    )
    if not isinstance(response, dict) or not response.get("game_id"):
        raise RuntimeError(f"Unexpected quick-start response: {response}")
    return str(response["game_id"])


def run_provider_test(base_url: str, provider_name: str, model: str = "") -> dict[str, Any]:
    response = request_json(
        "POST",
        api_url(base_url, f"/settings/providers/{urllib.parse.quote(provider_name)}/test"),
        {"model": model},
        timeout=140.0,
    )
    if not isinstance(response, dict):
        raise RuntimeError(f"Unexpected provider test response: {response}")
    if response.get("ok") is not True:
        raise RuntimeError(f"Provider test did not pass: {response}")
    return response


def fetch_game_log(base_url: str, game_id: str) -> dict[str, Any]:
    response = request_json("GET", api_url(base_url, f"/games/{urllib.parse.quote(game_id)}/log"))
    if not isinstance(response, dict):
        raise RuntimeError(f"Unexpected game log response for {game_id}: {response}")
    return response


def persist_game_log(log: dict[str, Any], game_log_dir: Path = DEFAULT_GAME_LOG_DIR) -> str:
    game_id = str(log.get("game_id") or "").strip()
    if not game_id:
        return ""
    path = game_log_dir / f"{game_id}.json"
    atomic_write_text(path, json.dumps(log, ensure_ascii=False, indent=2))
    return str(path)


def wait_for_game(base_url: str, game_id: str, timeout_seconds: float, poll_interval: float) -> dict[str, Any]:
    started = time.monotonic()
    deadline = started + timeout_seconds
    last_log: dict[str, Any] = {}

    while time.monotonic() <= deadline:
        last_log = fetch_game_log(base_url, game_id)
        if last_log.get("winner") or last_log.get("finished_at") or last_log.get("phase") == "game_over":
            return {
                "game_id": game_id,
                "status": "completed",
                "duration_seconds": round(time.monotonic() - started, 2),
                "winner": last_log.get("winner", ""),
                "round_number": last_log.get("round_number", 0),
                "finished_at": last_log.get("finished_at", ""),
            }
        time.sleep(max(0.1, poll_interval))

    return {
        "game_id": game_id,
        "status": "timeout",
        "duration_seconds": round(time.monotonic() - started, 2),
        "winner": last_log.get("winner", ""),
        "round_number": last_log.get("round_number", 0),
        "finished_at": last_log.get("finished_at", ""),
    }


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.tmp")
    temp_path.write_text(text, encoding="utf-8")
    temp_path.replace(path)


def write_batch_result(output_dir: Path, result: dict[str, Any]) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    result["updated_at"] = utc_now()
    run_id = result["run_id"]
    run_path = output_dir / f"{run_id}.json"
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    atomic_write_text(run_path, text)
    atomic_write_text(output_dir / "latest.json", text)
    return run_path


def run_evaluation(batch_run_path: Path, pricing: Path | None = None) -> int:
    command = ["./scripts/evaluate-mainline.sh", "--batch-run", str(batch_run_path)]
    if pricing:
        command.extend(["--pricing", str(pricing)])
    completed = subprocess.run(command, check=False)
    return completed.returncode


def run_archive(batch_run_path: Path, archive_root: Path) -> dict[str, Any]:
    command = [
        "./scripts/archive-evaluation.sh",
        "--batch-run",
        str(batch_run_path),
        "--output-root",
        str(archive_root),
        "--json",
    ]
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    if completed.stderr:
        print(completed.stderr, file=sys.stderr, end="" if completed.stderr.endswith("\n") else "\n")

    payload: dict[str, Any] = {
        "exit_code": completed.returncode,
        "archive_dir": "",
        "manifest_file": "",
        "report_index_file": "",
        "stdout": completed.stdout.strip(),
    }
    if completed.stdout.strip():
        try:
            archive_result = json.loads(completed.stdout)
            if isinstance(archive_result, dict):
                payload.update(
                    {
                        "archive_dir": str(archive_result.get("archive_dir", "")),
                        "manifest_file": str(archive_result.get("manifest_file", "")),
                        "report_index_file": str(archive_result.get("report_index_file", "")),
                        "warnings": archive_result.get("warnings", []),
                    }
                )
        except json.JSONDecodeError:
            pass
    return payload


def list_memory_files(memory_dir: Path) -> list[Path]:
    if not memory_dir.exists():
        return []
    return sorted(path for path in memory_dir.glob("*.json") if path.is_file())


def snapshot_agent_memories(memory_dir: Path, snapshot_root: Path, run_id: str, stage: str) -> dict[str, Any]:
    snapshot_dir = snapshot_root / run_id / stage
    if snapshot_dir.exists():
        shutil.rmtree(snapshot_dir)
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    files = list_memory_files(memory_dir)
    for source in files:
        shutil.copy2(source, snapshot_dir / source.name)

    manifest = {
        "schema_version": "agentteam.memory_snapshot.v1",
        "created_at": utc_now(),
        "run_id": run_id,
        "stage": stage,
        "source_dir": str(memory_dir),
        "snapshot_dir": str(snapshot_dir),
        "file_count": len(files),
        "files": [path.name for path in files],
    }
    (snapshot_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def reset_agent_memories(memory_dir: Path) -> dict[str, Any]:
    files = list_memory_files(memory_dir)
    for path in files:
        path.unlink()
    memory_dir.mkdir(parents=True, exist_ok=True)
    return {
        "reset_at": utc_now(),
        "deleted_file_count": len(files),
        "deleted_files": [path.name for path in files],
    }


def new_batch_result(args: argparse.Namespace, preflight: dict[str, Any], run_id: str) -> dict[str, Any]:
    now = utc_now()
    return {
        "schema_version": "agentteam.mainline_batch.v2",
        "run_id": run_id,
        "status": "running",
        "generated_at": now,
        "started_at": now,
        "updated_at": now,
        "completed_at": "",
        "experiment": args.experiment,
        "base_url": args.base_url,
        "template_id": args.template_id,
        "pricing_file": str(args.pricing) if args.pricing else "",
        "strategy_pack_file": str(args.strategy_pack) if args.strategy_pack else "",
        "run_mode": args.run_mode,
        "budget_guard": {
            "max_total_llm_tokens": args.max_total_llm_tokens,
            "max_estimated_cost_usd": args.max_estimated_cost_usd,
            "stopped_early": False,
            "stop_reason": "",
            "total_llm_tokens": 0,
            "estimated_cost_usd": None,
            "unpriced_call_count": 0,
        },
        "requested_games": args.games,
        "step_delay": args.step_delay,
        "poll_interval": args.poll_interval,
        "timeout_seconds": args.timeout_seconds,
        "dry_run": bool(args.dry_run),
        "preflight": preflight,
        "preflight_checks": [{"checked_at": now, "result": preflight}],
        "provider_test": {
            "enabled": bool(args.provider_test_before),
            "result": None,
            "results": [],
        },
        "resume": {
            "source_file": "",
            "resume_count": 0,
            "last_resumed_at": "",
        },
        "memory": {
            "agent_memory_dir": str(args.agent_memory_dir),
            "snapshot_root": str(args.memory_snapshot_root),
            "snapshot_before": bool(args.memory_snapshot_before),
            "reset_before": bool(args.memory_reset_before),
            "snapshot_after": bool(args.memory_snapshot_after),
            "before_snapshot_dir": "",
            "after_snapshot_dir": "",
            "reset": {
                "performed": False,
                "deleted_file_count": 0,
                "deleted_files": [],
                "reset_at": "",
            },
        },
        "games": [],
        "summary": {
            "started": 0,
            "completed": 0,
            "timeouts": 0,
            "failed": 0,
        },
        "evaluation_exit_code": None,
        "archive": {
            "enabled": bool(args.archive),
            "archive_root": str(args.archive_root),
            "exit_code": None,
            "archive_dir": "",
            "manifest_file": "",
            "report_index_file": "",
        },
    }


def prepare_resumed_result(args: argparse.Namespace, preflight: dict[str, Any]) -> dict[str, Any]:
    result = args.resume_result
    now = utc_now()
    result.setdefault("schema_version", "agentteam.mainline_batch.v2")
    result.setdefault("generated_at", now)
    result.setdefault("started_at", result.get("generated_at", now))
    result["status"] = "running"
    result["completed_at"] = ""
    result["base_url"] = args.base_url
    result["template_id"] = args.template_id
    result["pricing_file"] = str(args.pricing) if args.pricing else ""
    result["strategy_pack_file"] = str(args.strategy_pack) if args.strategy_pack else ""
    result["run_mode"] = args.run_mode
    result["requested_games"] = args.games
    result["step_delay"] = args.step_delay
    result["poll_interval"] = args.poll_interval
    result["timeout_seconds"] = args.timeout_seconds
    result["dry_run"] = False
    result["preflight"] = preflight
    result.setdefault("preflight_checks", [])
    result["preflight_checks"].append({"checked_at": now, "result": preflight, "resume": True})
    if not isinstance(result.get("games"), list):
        result["games"] = []
    result.setdefault("summary", {"started": 0, "completed": 0, "timeouts": 0, "failed": 0})
    result.setdefault("budget_guard", {})
    if not isinstance(result.get("provider_test"), dict):
        result["provider_test"] = {"enabled": bool(args.provider_test_before), "result": None, "results": []}
    result["provider_test"]["enabled"] = bool(args.provider_test_before)
    result["provider_test"].setdefault("results", [])
    if not isinstance(result.get("memory"), dict):
        result["memory"] = {}
    result["memory"].setdefault("agent_memory_dir", str(args.agent_memory_dir))
    result["memory"].setdefault("snapshot_root", str(args.memory_snapshot_root))
    result["memory"].setdefault("snapshot_before", bool(args.memory_snapshot_before))
    result["memory"].setdefault("reset_before", bool(args.memory_reset_before))
    result["memory"].setdefault("snapshot_after", bool(args.memory_snapshot_after))
    result["memory"].setdefault("before_snapshot_dir", "")
    result["memory"].setdefault("after_snapshot_dir", "")
    result["memory"].setdefault(
        "reset",
        {"performed": False, "deleted_file_count": 0, "deleted_files": [], "reset_at": ""},
    )
    result.setdefault("evaluation_exit_code", None)
    if not isinstance(result.get("archive"), dict):
        result["archive"] = {
            "enabled": bool(args.archive),
            "archive_root": str(args.archive_root),
            "exit_code": None,
            "archive_dir": "",
            "manifest_file": "",
            "report_index_file": "",
        }
    result["archive"]["enabled"] = bool(args.archive)
    result["archive"]["archive_root"] = str(args.archive_root)
    resume = result.setdefault("resume", {"source_file": "", "resume_count": 0, "last_resumed_at": ""})
    resume["source_file"] = str(args.resume)
    resume["resume_count"] = as_int(resume.get("resume_count")) + 1
    resume["last_resumed_at"] = now
    return result


def refresh_summary_and_budget(result: dict[str, Any], args: argparse.Namespace) -> None:
    games = [item for item in result.get("games", []) if isinstance(item, dict)]
    summary = {
        "started": sum(1 for item in games if item.get("game_id")),
        "completed": sum(1 for item in games if item.get("status") == "completed"),
        "timeouts": sum(1 for item in games if item.get("status") == "timeout"),
        "failed": sum(1 for item in games if item.get("status") == "failed"),
    }
    result["summary"] = summary

    guard = result.setdefault("budget_guard", {})
    guard["max_total_llm_tokens"] = args.max_total_llm_tokens
    guard["max_estimated_cost_usd"] = args.max_estimated_cost_usd
    guard["total_llm_tokens"] = sum(as_int(item.get("llm_total_tokens")) for item in games)
    guard["unpriced_call_count"] = sum(as_int(item.get("llm_unpriced_call_count")) for item in games)
    cost_values = [as_float_or_none(item.get("llm_estimated_cost_usd")) for item in games]
    cost_values = [value for value in cost_values if value is not None]
    guard["estimated_cost_usd"] = round(sum(cost_values), 6) if cost_values else None
    guard["stopped_early"] = False
    guard["stop_reason"] = ""
    if args.max_total_llm_tokens > 0 and guard["total_llm_tokens"] >= args.max_total_llm_tokens:
        guard["stop_reason"] = f"max_total_llm_tokens reached: {guard['total_llm_tokens']} >= {args.max_total_llm_tokens}"
        guard["stopped_early"] = True
    if args.max_estimated_cost_usd > 0:
        if guard["unpriced_call_count"] > 0:
            guard["stop_reason"] = f"cost guard cannot price {guard['unpriced_call_count']} LLM call(s)"
            guard["stopped_early"] = True
        elif guard["estimated_cost_usd"] is not None and guard["estimated_cost_usd"] >= args.max_estimated_cost_usd:
            guard["stop_reason"] = (
                f"max_estimated_cost_usd reached: {guard['estimated_cost_usd']} >= {args.max_estimated_cost_usd}"
            )
            guard["stopped_early"] = True


def finalize_game_item(args: argparse.Namespace, item: dict[str, Any], pricing: dict[str, Any]) -> None:
    game_id = str(item.get("game_id") or "")
    if not game_id:
        item["status"] = "failed"
        item["error"] = item.get("error") or "Game item has no game_id to resume."
        item["completed_at"] = utc_now()
        return
    item.update(wait_for_game(args.base_url, game_id, args.timeout_seconds, args.poll_interval))
    log = fetch_game_log(args.base_url, game_id)
    item["game_log_file"] = persist_game_log(log)
    item.update(summarize_llm_usage(log, pricing))
    item["completed_at"] = utc_now()


def set_terminal_status(result: dict[str, Any]) -> None:
    if result.get("budget_guard", {}).get("stopped_early"):
        result["status"] = "stopped_early"
    elif result.get("summary", {}).get("failed") or result.get("summary", {}).get("timeouts"):
        result["status"] = "completed_with_errors"
    else:
        result["status"] = "completed"


def run_batch(args: argparse.Namespace) -> tuple[dict[str, Any], Path | None]:
    args = resolve_run_args(args)
    if args.games < 1:
        raise RuntimeError("--games must be >= 1")
    if args.step_delay < 0:
        raise RuntimeError("--step-delay must be >= 0")
    if args.timeout_seconds <= 0:
        raise RuntimeError("--timeout-seconds must be > 0")
    if args.max_estimated_cost_usd > 0 and not args.pricing:
        raise RuntimeError("--max-estimated-cost-usd requires --pricing or pricing_file so costs can be estimated.")
    pricing = read_optional_json(args.pricing)

    preflight = check_backend(
        args.base_url,
        args.template_id,
        args.strategy_pack,
        run_mode=args.run_mode,
        expected_provider=args.expected_provider,
        expected_provider_type=args.expected_provider_type,
        expected_model=args.expected_model,
        allow_smoke_provider=args.allow_smoke_provider,
        allow_placeholder_keys=args.allow_placeholder_keys,
        allow_missing_provider_key=args.allow_missing_provider_key,
    )
    experiment_id = args.experiment["experiment_id"]
    if args.resume_result:
        result = prepare_resumed_result(args, preflight)
    else:
        run_id = f"mainline_batch_{safe_id(experiment_id)}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        result = new_batch_result(args, preflight, run_id)
    run_id = str(result["run_id"])

    if args.provider_test_before:
        runtime_provider = preflight.get("runtime_provider", {})
        provider_name = str(runtime_provider.get("name") or preflight.get("default_provider") or "")
        model_name = str(args.expected_model or runtime_provider.get("default_model") or "")
        if not provider_name:
            raise RuntimeError("Provider test requested, but no runtime provider was resolved.")
        provider_test_result = run_provider_test(args.base_url, provider_name, model_name)
        result["provider_test"]["result"] = provider_test_result
        result["provider_test"].setdefault("results", []).append({"tested_at": utc_now(), "result": provider_test_result})

    if args.dry_run:
        result["status"] = "dry_run"
        return result, None

    run_path = write_batch_result(args.output, result)

    if args.memory_snapshot_before and not result["memory"].get("before_snapshot_dir"):
        before_snapshot = snapshot_agent_memories(args.agent_memory_dir, args.memory_snapshot_root, run_id, "before")
        result["memory"]["before_snapshot_dir"] = before_snapshot["snapshot_dir"]
        result["memory"]["before_snapshot_file_count"] = before_snapshot["file_count"]
        run_path = write_batch_result(args.output, result)
    if args.memory_reset_before and not result["memory"].get("reset", {}).get("performed"):
        reset_result = reset_agent_memories(args.agent_memory_dir)
        result["memory"]["reset"].update(reset_result)
        result["memory"]["reset"]["performed"] = True
        run_path = write_batch_result(args.output, result)

    for item in result["games"]:
        if isinstance(item, dict) and item.get("status") == "running":
            try:
                finalize_game_item(args, item, pricing)
            except Exception as exc:  # noqa: BLE001 - preserve the resumable checkpoint and continue.
                item["status"] = "failed"
                item["error"] = str(exc)
                item["completed_at"] = utc_now()
            refresh_summary_and_budget(result, args)
            run_path = write_batch_result(args.output, result)

    refresh_summary_and_budget(result, args)
    while len(result["games"]) < args.games:
        guard = result["budget_guard"]
        if guard.get("stop_reason"):
            guard["stopped_early"] = True
            break

        item: dict[str, Any] = {"index": len(result["games"]) + 1, "status": "starting", "started_at": utc_now()}
        result["games"].append(item)
        run_path = write_batch_result(args.output, result)
        try:
            game_id = start_quick_game(args.base_url, args.template_id, args.step_delay)
            item["game_id"] = game_id
            item["status"] = "running"
            run_path = write_batch_result(args.output, result)
            finalize_game_item(args, item, pricing)
        except Exception as exc:  # noqa: BLE001 - keep later games running when one game fails.
            if item.get("status") == "starting":
                item["status"] = "failed"
            item["error"] = str(exc)
            item["completed_at"] = utc_now()

        refresh_summary_and_budget(result, args)
        run_path = write_batch_result(args.output, result)

    if args.memory_snapshot_after and not result["memory"].get("after_snapshot_dir"):
        after_snapshot = snapshot_agent_memories(args.agent_memory_dir, args.memory_snapshot_root, run_id, "after")
        result["memory"]["after_snapshot_dir"] = after_snapshot["snapshot_dir"]
        result["memory"]["after_snapshot_file_count"] = after_snapshot["file_count"]
        run_path = write_batch_result(args.output, result)

    set_terminal_status(result)
    result["completed_at"] = utc_now()
    run_path = write_batch_result(args.output, result)
    if args.evaluate:
        result["status"] = "evaluating"
        run_path = write_batch_result(args.output, result)
        result["evaluation_exit_code"] = run_evaluation(run_path, args.pricing)
        if result["evaluation_exit_code"] not in (None, 0):
            result["status"] = "evaluation_failed"
        else:
            set_terminal_status(result)
        run_path = write_batch_result(args.output, result)
        if result["evaluation_exit_code"] == 0 and args.archive:
            result["status"] = "archiving"
            run_path = write_batch_result(args.output, result)
            archive_result = run_archive(run_path, args.archive_root)
            result["archive"].update(archive_result)
            if result["archive"].get("exit_code") not in (None, 0):
                result["status"] = "archive_failed"
            else:
                set_terminal_status(result)
            run_path = write_batch_result(args.output, result)
    return result, run_path


def main() -> int:
    args = parse_args()
    try:
        result, run_path = run_batch(args)
    except Exception as exc:
        print(f"Batch run failed: {exc}")
        return 1

    summary = result["summary"]
    if result.get("dry_run"):
        print("Dry run passed.")
        print(f"Experiment: {result['experiment']['experiment_id']}")
        runtime_provider = result["preflight"].get("runtime_provider", {})
        print(
            "Runtime provider: "
            f"{runtime_provider.get('name', '-')}/"
            f"{runtime_provider.get('provider_type', '-')} "
            f"model={runtime_provider.get('default_model', '-') or '-'} "
            f"key_status={runtime_provider.get('key_status', '-')}"
        )
        print(f"Providers: {result['preflight']['provider_count']}, backend_default={result['preflight']['default_provider']}")
        active_strategy = result["preflight"].get("active_strategy", {})
        if active_strategy:
            print(
                "Strategy: "
                f"{active_strategy.get('strategy_id', '-')}/"
                f"{active_strategy.get('strategy_version', '-')} "
                f"prompt={active_strategy.get('prompt_version', '-')} "
                f"memory={active_strategy.get('memory_mode', '-')}"
            )
        if result["preflight"]["providers_without_keys"]:
            print("Providers not configured for real baseline: " + ", ".join(result["preflight"]["providers_without_keys"]))
        provider_test = result.get("provider_test", {})
        if isinstance(provider_test, dict):
            if provider_test.get("enabled") and provider_test.get("result"):
                test_result = provider_test["result"]
                print(
                    "Provider test: "
                    f"PASS provider={test_result.get('provider')} "
                    f"model={test_result.get('model_returned') or test_result.get('model_requested')} "
                    f"duration_ms={test_result.get('duration_ms')}"
                )
            else:
                print(f"Provider test: {'enabled' if provider_test.get('enabled') else 'disabled'}")
        memory = result.get("memory", {})
        print(
            "Memory policy: "
            f"snapshot_before={memory.get('snapshot_before')} "
            f"reset_before={memory.get('reset_before')} "
            f"snapshot_after={memory.get('snapshot_after')}"
        )
        guard = result.get("budget_guard", {})
        print(
            "Budget guard: "
            f"max_tokens={guard.get('max_total_llm_tokens', 0)} "
            f"max_cost_usd={guard.get('max_estimated_cost_usd', 0.0)}"
        )
        print("Run ./scripts/check-mainline-baseline-ready.sh before collecting real baseline data.")
        return 0

    print(
        "Batch complete: "
        f"started={summary['started']} completed={summary['completed']} "
        f"timeouts={summary['timeouts']} failed={summary['failed']}"
    )
    if run_path:
        print(f"Batch result: {run_path}")
        print(f"Latest result: {run_path.parent / 'latest.json'}")
    provider_test = result.get("provider_test", {})
    if isinstance(provider_test, dict) and provider_test.get("result"):
        test_result = provider_test["result"]
        print(
            "Provider test: "
            f"PASS provider={test_result.get('provider')} "
            f"model={test_result.get('model_returned') or test_result.get('model_requested')} "
            f"duration_ms={test_result.get('duration_ms')}"
        )
    memory = result.get("memory", {})
    if isinstance(memory, dict):
        if memory.get("before_snapshot_dir"):
            print(f"Memory snapshot before: {memory['before_snapshot_dir']}")
        reset_info = memory.get("reset", {})
        if isinstance(reset_info, dict) and reset_info.get("performed"):
            print(f"Memory reset before run: deleted={reset_info.get('deleted_file_count', 0)}")
        if memory.get("after_snapshot_dir"):
            print(f"Memory snapshot after: {memory['after_snapshot_dir']}")
    guard = result.get("budget_guard", {})
    if isinstance(guard, dict):
        print(
            "Budget guard: "
            f"tokens={guard.get('total_llm_tokens', 0)}"
            f"/{guard.get('max_total_llm_tokens', 0)} "
            f"cost={guard.get('estimated_cost_usd') if guard.get('estimated_cost_usd') is not None else '-'}"
            f"/{guard.get('max_estimated_cost_usd', 0.0)}"
        )
        if guard.get("stopped_early"):
            print(f"Budget guard stopped early: {guard.get('stop_reason', '')}")
    archive = result.get("archive", {})
    if isinstance(archive, dict) and archive.get("archive_dir"):
        print(f"Archived report: {archive['archive_dir']}")
        if archive.get("manifest_file"):
            print(f"Archive manifest: {archive['manifest_file']}")
        if archive.get("report_index_file"):
            print(f"Report index: {archive['report_index_file']}")
    if result["evaluation_exit_code"] not in (None, 0):
        print(f"Evaluation step failed with exit code {result['evaluation_exit_code']}.")
        return int(result["evaluation_exit_code"])
    if isinstance(archive, dict) and archive.get("exit_code") not in (None, 0):
        print(f"Archive step failed with exit code {archive['exit_code']}.")
        return int(archive["exit_code"])
    return 0 if summary["failed"] == 0 and summary["timeouts"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
