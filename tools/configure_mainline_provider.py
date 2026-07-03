#!/usr/bin/env python3
"""Create or update a yizhang mainline provider in settings.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence


DEFAULT_SETTINGS_FILE = Path("repos/yizhang-werewolf-ai/backend/data/settings.json")
PROVIDER_TYPES = {"openai_compatible", "claude", "smoke_local"}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Configure a yizhang provider without editing settings.json by hand.")
    parser.add_argument("--settings-file", type=Path, default=DEFAULT_SETTINGS_FILE)
    parser.add_argument("--name", required=True, help="Provider display name.")
    parser.add_argument("--provider-type", required=True, choices=sorted(PROVIDER_TYPES))
    parser.add_argument("--base-url", default="", help="Provider base URL. Leave empty for provider default.")
    parser.add_argument("--models", required=True, help="Comma-separated model names.")
    parser.add_argument("--api-key-env", help="Read API key from this environment variable.")
    parser.add_argument("--api-key-stdin", action="store_true", help="Read API key from stdin.")
    parser.add_argument("--api-key", help="API key literal. Prefer --api-key-env or --api-key-stdin to avoid shell history.")
    parser.add_argument("--preserve-existing-key", action="store_true", help="Keep existing key when no new key is supplied.")
    parser.add_argument("--set-default", action="store_true", help="Set this provider as backend default.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return parser.parse_args(argv)


def read_settings(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object JSON in {path}")
    return data


def split_models(raw: str) -> list[str]:
    models = [item.strip() for item in raw.split(",") if item.strip()]
    if not models:
        raise RuntimeError("--models must contain at least one model name.")
    return models


def read_api_key(args: argparse.Namespace) -> str | None:
    if args.api_key_env:
        import os

        value = os.environ.get(args.api_key_env)
        if value is None:
            raise RuntimeError(f"Environment variable {args.api_key_env} is not set.")
        return value.strip()
    if args.api_key_stdin:
        return sys.stdin.read().strip()
    if args.api_key is not None:
        return str(args.api_key).strip()
    return None


def configure(args: argparse.Namespace) -> dict[str, Any]:
    data = read_settings(args.settings_file)
    providers = data.get("providers", [])
    if not isinstance(providers, list):
        raise RuntimeError("settings.json field 'providers' must be a list.")

    existing = next((item for item in providers if isinstance(item, dict) and item.get("name") == args.name), None)
    api_key = read_api_key(args)
    if api_key is None and args.preserve_existing_key and existing:
        api_key = str(existing.get("api_key", ""))
    if api_key is None:
        api_key = ""

    provider = {
        "name": args.name,
        "provider_type": args.provider_type,
        "api_key": api_key,
        "base_url": args.base_url.strip(),
        "models": split_models(args.models),
    }

    providers = [item for item in providers if not (isinstance(item, dict) and item.get("name") == args.name)]
    providers.append(provider)
    data["providers"] = providers
    if args.set_default:
        data["default_provider"] = args.name

    args.settings_file.parent.mkdir(parents=True, exist_ok=True)
    args.settings_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "settings_file": str(args.settings_file),
        "provider": args.name,
        "provider_type": args.provider_type,
        "base_url": provider["base_url"],
        "models": provider["models"],
        "has_key": bool(api_key),
        "set_default": bool(args.set_default),
        "default_provider": data.get("default_provider", ""),
    }


def main() -> int:
    args = parse_args()
    try:
        result = configure(args)
    except Exception as exc:  # noqa: BLE001 - CLI should provide stable errors.
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"Provider configuration failed: {exc}")
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        key_text = "key=set" if result["has_key"] else "key=empty"
        default_text = f", default={result['default_provider']}" if result["set_default"] else ""
        print(
            "Configured provider: "
            f"{result['provider']} ({result['provider_type']}), "
            f"models={', '.join(result['models'])}, {key_text}{default_text}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
