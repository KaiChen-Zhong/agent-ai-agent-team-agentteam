#!/usr/bin/env python3
"""Run a minimal connectivity test against a yizhang mainline provider."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


DEFAULT_BASE_URL = "http://127.0.0.1:8000/api"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Test a configured yizhang provider with a minimal JSON LLM call.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"Backend API base URL. Default: {DEFAULT_BASE_URL}")
    parser.add_argument("--provider", help="Provider name. Defaults to backend default provider, then first provider.")
    parser.add_argument("--model", default="", help="Optional model override. Defaults to the provider's first/default model.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return parser.parse_args()


def api_url(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def request_json(method: str, url: str, payload: dict[str, Any] | None = None, timeout: float = 140.0) -> dict[str, Any]:
    data = None
    headers = {"User-Agent": "agentteam-provider-test/1.0"}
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
    data = json.loads(body or "{}")
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object response: {data}")
    return data


def default_provider_name(base_url: str) -> str:
    response = request_json("GET", api_url(base_url, "/settings/providers"), timeout=20.0)
    providers = response.get("providers", [])
    if not isinstance(providers, list) or not providers:
        raise RuntimeError("No providers configured.")
    default_name = str(response.get("default_provider") or "")
    if default_name:
        return default_name
    first = providers[0]
    if isinstance(first, dict) and first.get("name"):
        return str(first["name"])
    raise RuntimeError("Could not resolve a default provider.")


def run(args: argparse.Namespace) -> dict[str, Any]:
    provider_name = args.provider or default_provider_name(args.base_url)
    result = request_json(
        "POST",
        api_url(args.base_url, f"/settings/providers/{urllib.parse.quote(provider_name)}/test"),
        {"model": args.model},
    )
    if result.get("ok") is not True:
        raise RuntimeError(f"Provider test did not pass: {result}")
    return result


def main() -> int:
    args = parse_args()
    try:
        result = run(args)
    except Exception as exc:  # noqa: BLE001 - CLI should provide stable errors.
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"Provider test failed: {exc}")
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            "Provider test: PASS "
            f"provider={result.get('provider')} "
            f"type={result.get('provider_type')} "
            f"model={result.get('model_returned') or result.get('model_requested')} "
            f"duration_ms={result.get('duration_ms')}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
