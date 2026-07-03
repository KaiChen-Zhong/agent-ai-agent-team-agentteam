#!/usr/bin/env python3
"""Create a strategy-pack variant and matching mainline experiment config."""

from __future__ import annotations

import argparse
import json
import re
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_BASE_STRATEGY = Path("configs/agent_strategy.baseline.v1.json")
DEFAULT_BASE_EXPERIMENT = Path("configs/experiments/mainline_9p_hunter_baseline.example.json")
DEFAULT_STRATEGY_DIR = Path("configs/strategies")
DEFAULT_EXPERIMENT_DIR = Path("configs/experiments")
STRATEGY_SCHEMA_VERSION = "agentteam.strategy_pack.v1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scaffold a traceable strategy A/B candidate from the baseline pack and experiment config."
    )
    parser.add_argument("--strategy-id", required=True, help="New strategy_id, for example evidence_first.")
    parser.add_argument("--strategy-version", required=True, help="New strategy_version, for example evidence_first.v1.")
    parser.add_argument(
        "--prompt-version",
        help="Prompt version metadata. Default: derived from strategy_version.",
    )
    parser.add_argument(
        "--memory-mode",
        help="Memory mode metadata. Default: value from the base strategy pack.",
    )
    parser.add_argument("--description", default="", help="Short description for the candidate strategy pack.")
    parser.add_argument("--notes", default="", help="Run notes written into the experiment config.")
    parser.add_argument("--owner", default="", help="Experiment owner. Default: value from base config.")
    parser.add_argument("--template-id", default="", help="Template id. Default: value from base config.")
    parser.add_argument("--games", type=int, default=0, help="Game count. Default: value from base config.")
    parser.add_argument("--tags", default="", help="Comma-separated extra tags.")
    parser.add_argument("--provider", default="", help="Expected backend default provider name for this candidate run.")
    parser.add_argument("--provider-type", default="", help="Expected provider type, for example openai_compatible or claude.")
    parser.add_argument("--model", default="", help="Expected backend default model for this candidate run.")
    parser.add_argument("--pricing", type=Path, help="Optional pricing JSON for cost estimation.")
    parser.add_argument(
        "--max-estimated-cost-usd",
        type=float,
        help="Optional candidate cost guard. Requires pricing when the batch is run.",
    )
    parser.add_argument("--max-total-llm-tokens", type=int, help="Optional candidate token guard.")
    parser.add_argument("--base-strategy", type=Path, default=DEFAULT_BASE_STRATEGY)
    parser.add_argument("--base-experiment", type=Path, default=DEFAULT_BASE_EXPERIMENT)
    parser.add_argument("--strategy-dir", type=Path, default=DEFAULT_STRATEGY_DIR)
    parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)
    parser.add_argument("--strategy-output", type=Path, help="Explicit output path for the strategy pack.")
    parser.add_argument("--experiment-output", type=Path, help="Explicit output path for the experiment config.")
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing existing output files.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise RuntimeError(f"JSON file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object JSON: {path}")
    return data


def safe_id(value: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    text = text.strip("._")
    if not text:
        raise RuntimeError("Identifier becomes empty after normalization.")
    return text


def split_tags(raw: str) -> list[str]:
    return [tag.strip() for tag in raw.split(",") if tag.strip()]


def dedupe_keep_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            result.append(value)
            seen.add(value)
    return result


def output_paths(args: argparse.Namespace) -> tuple[Path, Path]:
    strategy_id = safe_id(args.strategy_id)
    strategy_version = safe_id(args.strategy_version)
    candidate_id = candidate_slug(strategy_id, strategy_version)
    strategy_output = args.strategy_output or args.strategy_dir / f"agent_strategy.{strategy_version}.json"
    experiment_output = args.experiment_output or args.experiment_dir / f"mainline_9p_hunter_{candidate_id}.example.json"
    return strategy_output, experiment_output


def candidate_slug(strategy_id: str, strategy_version: str) -> str:
    for separator in (".", "_", "-"):
        if strategy_version == strategy_id or strategy_version.startswith(f"{strategy_id}{separator}"):
            return strategy_version
    return f"{strategy_id}_{strategy_version}"


def write_json(path: Path, payload: dict[str, Any], overwrite: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def ensure_outputs_available(paths: list[Path], overwrite: bool) -> None:
    existing = [path for path in paths if path.exists()]
    if existing and not overwrite:
        names = ", ".join(str(path) for path in existing)
        raise RuntimeError(f"Refusing to overwrite existing file(s): {names}. Use --overwrite if intentional.")


def validate_strategy_payload(payload: dict[str, Any]) -> None:
    if payload.get("schema_version") != STRATEGY_SCHEMA_VERSION:
        raise RuntimeError(f"strategy schema_version must be {STRATEGY_SCHEMA_VERSION}")
    for key in ("strategy_id", "strategy_version", "prompt_version", "memory_mode"):
        if not str(payload.get(key, "")).strip():
            raise RuntimeError(f"strategy pack field {key!r} is required")
    for key in ("global_directives",):
        if not isinstance(payload.get(key), list):
            raise RuntimeError(f"strategy pack field {key!r} must be a list")
    for key in ("faction_directives", "role_directives"):
        if not isinstance(payload.get(key), dict):
            raise RuntimeError(f"strategy pack field {key!r} must be an object")


def build_strategy(args: argparse.Namespace, base_strategy: dict[str, Any]) -> dict[str, Any]:
    strategy_id = safe_id(args.strategy_id)
    strategy_version = safe_id(args.strategy_version)
    prompt_version = safe_id(args.prompt_version or f"{strategy_version}.prompt")
    memory_mode = str(args.memory_mode or base_strategy.get("memory_mode") or "long_term_retrieval")

    payload = deepcopy(base_strategy)
    payload["schema_version"] = STRATEGY_SCHEMA_VERSION
    payload["strategy_id"] = strategy_id
    payload["strategy_version"] = strategy_version
    payload["prompt_version"] = prompt_version
    payload["memory_mode"] = memory_mode
    payload["description"] = args.description or f"Candidate strategy {strategy_version} scaffolded from {args.base_strategy}."
    payload["scaffolded_from"] = {
        "strategy_pack_file": str(args.base_strategy),
        "strategy_id": str(base_strategy.get("strategy_id", "")),
        "strategy_version": str(base_strategy.get("strategy_version", "")),
        "created_at": utc_now(),
    }
    validate_strategy_payload(payload)
    return payload


def build_experiment(
    args: argparse.Namespace,
    base_experiment: dict[str, Any],
    strategy_payload: dict[str, Any],
    strategy_output: Path,
) -> dict[str, Any]:
    strategy_id = str(strategy_payload["strategy_id"])
    strategy_version = str(strategy_payload["strategy_version"])
    candidate_id = candidate_slug(safe_id(strategy_id), safe_id(strategy_version))
    experiment = deepcopy(base_experiment)
    template_id = args.template_id or str(experiment.get("template_id") or "9p_hunter")
    games = args.games if args.games > 0 else int(experiment.get("games") or 10)
    experiment_id = f"mainline_{safe_id(template_id)}_{candidate_id}"
    base_tags = experiment.get("tags", [])
    if not isinstance(base_tags, list):
        base_tags = []
    extra_tags = split_tags(args.tags)

    experiment["experiment_id"] = experiment_id
    experiment["description"] = args.description or f"Candidate strategy run for {strategy_version} on {template_id}."
    if args.owner:
        experiment["owner"] = args.owner
    experiment["tags"] = dedupe_keep_order([str(tag) for tag in base_tags] + ["candidate", "strategy_ab", strategy_id] + extra_tags)
    experiment["template_id"] = template_id
    experiment["games"] = games
    experiment["run_mode"] = "candidate"
    if args.provider:
        experiment["expected_provider"] = args.provider
    if args.provider_type:
        experiment["expected_provider_type"] = args.provider_type
    if args.model:
        experiment["expected_model"] = args.model
    if args.pricing:
        experiment["pricing_file"] = str(args.pricing)
    if args.max_estimated_cost_usd is not None:
        experiment["max_estimated_cost_usd"] = args.max_estimated_cost_usd
    if args.max_total_llm_tokens is not None:
        experiment["max_total_llm_tokens"] = args.max_total_llm_tokens
    experiment["strategy_pack_file"] = str(strategy_output)
    experiment["notes"] = args.notes or (
        "Scaffolded candidate. Edit the strategy pack directives before collecting data; "
        "run a canary before using this as comparison evidence."
    )
    variables = experiment.get("variables", {})
    if not isinstance(variables, dict):
        variables = {}
    variables.update(
        {
            "provider": args.provider or variables.get("provider") or "backend-default",
            "model": args.model or variables.get("model") or "backend-default",
            "prompt_version": str(strategy_payload["prompt_version"]),
            "strategy_version": strategy_version,
            "memory_mode": str(strategy_payload["memory_mode"]),
            "memory_policy": variables.get("memory_policy") or "clean_start_with_before_after_snapshots",
            "strategy_id": strategy_id,
            "run_mode": "candidate",
        }
    )
    experiment["variables"] = variables
    return experiment


def build_result(strategy_output: Path, experiment_output: Path, strategy: dict[str, Any], experiment: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": True,
        "strategy_pack_file": str(strategy_output),
        "experiment_config_file": str(experiment_output),
        "strategy_id": strategy["strategy_id"],
        "strategy_version": strategy["strategy_version"],
        "prompt_version": strategy["prompt_version"],
        "memory_mode": strategy["memory_mode"],
        "experiment_id": experiment["experiment_id"],
        "template_id": experiment["template_id"],
        "games": experiment["games"],
        "expected_provider": experiment.get("expected_provider", ""),
        "expected_provider_type": experiment.get("expected_provider_type", ""),
        "expected_model": experiment.get("expected_model", ""),
        "pricing_file": experiment.get("pricing_file", ""),
        "max_estimated_cost_usd": experiment.get("max_estimated_cost_usd", 0.0),
        "max_total_llm_tokens": experiment.get("max_total_llm_tokens", 0),
        "next_commands": [
            f"./scripts/install-mainline-strategy.sh {strategy_output}",
            f"./scripts/run-mainline-batch.sh --config {experiment_output} --dry-run",
            f"./scripts/run-mainline-batch.sh --config {experiment_output}",
        ],
    }


def print_text(result: dict[str, Any]) -> None:
    print("Scaffolded strategy experiment.")
    print(f"Strategy pack: {result['strategy_pack_file']}")
    print(f"Experiment config: {result['experiment_config_file']}")
    print(
        "Metadata: "
        f"strategy={result['strategy_id']}/{result['strategy_version']} "
        f"prompt={result['prompt_version']} memory={result['memory_mode']} "
        f"experiment={result['experiment_id']}"
    )
    if result.get("expected_provider") or result.get("expected_model"):
        print(
            "Run target: "
            f"provider={result.get('expected_provider') or '-'} "
            f"type={result.get('expected_provider_type') or '-'} "
            f"model={result.get('expected_model') or '-'}"
        )
    if result.get("pricing_file") or result.get("max_estimated_cost_usd") or result.get("max_total_llm_tokens"):
        print(
            "Budget: "
            f"pricing={result.get('pricing_file') or '-'} "
            f"max_cost_usd={result.get('max_estimated_cost_usd') or 0.0} "
            f"max_tokens={result.get('max_total_llm_tokens') or 0}"
        )
    print("Next commands:")
    for index, command in enumerate(result["next_commands"], 1):
        print(f"{index}. {command}")


def main() -> int:
    args = parse_args()
    try:
        base_strategy = read_json(args.base_strategy)
        base_experiment = read_json(args.base_experiment)
        strategy_output, experiment_output = output_paths(args)
        strategy = build_strategy(args, base_strategy)
        experiment = build_experiment(args, base_experiment, strategy, strategy_output)
        ensure_outputs_available([strategy_output, experiment_output], args.overwrite)
        write_json(strategy_output, strategy, args.overwrite)
        write_json(experiment_output, experiment, args.overwrite)
        result = build_result(strategy_output, experiment_output, strategy, experiment)
    except Exception as exc:  # noqa: BLE001
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"Failed to scaffold strategy experiment: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_text(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
