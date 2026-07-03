#!/usr/bin/env python3
"""Workspace-level health checks for the Werewolf AgentTeam deployments."""

from __future__ import annotations

import argparse
import json
import socket
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Check:
    name: str
    ok: bool
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "ok": self.ok, "detail": self.detail}


def file_check(name: str, relative_path: str) -> Check:
    path = ROOT / relative_path
    return Check(name, path.exists(), relative_path if path.exists() else f"missing: {relative_path}")


def json_file_check(name: str, relative_path: str) -> Check:
    path = ROOT / relative_path
    if not path.exists():
        return Check(name, False, f"missing: {relative_path}")
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return Check(name, False, f"invalid json: {exc}")
    return Check(name, True, relative_path)


def executable_check(name: str, relative_path: str) -> Check:
    path = ROOT / relative_path
    ok = path.exists() and path.is_file() and path.stat().st_mode & 0o111 != 0
    return Check(name, ok, relative_path if ok else f"not executable or missing: {relative_path}")


def json_provider_check(strict_secrets: bool = False) -> Check:
    path = ROOT / "repos/yizhang-werewolf-ai/backend/data/settings.json"
    if not path.exists():
        return Check("mainline providers", False, "settings.json is missing")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return Check("mainline providers", False, f"invalid json: {exc}")

    providers = data.get("providers", [])
    if not providers:
        return Check("mainline providers", False, "no providers configured")

    placeholders = [
        item.get("name", "<unnamed>")
        for item in providers
        if "YOUR_" in item.get("api_key", "") or "REPLACE_" in item.get("api_key", "")
    ]
    if placeholders:
        return Check(
            "mainline providers",
            not strict_secrets,
            f"{len(providers)} provider(s), placeholder keys: {', '.join(placeholders)}",
        )

    return Check("mainline providers", True, f"{len(providers)} provider(s), default={data.get('default_provider', '')}")


def tcp_port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def http_check(name: str, url: str, expected_statuses: set[int] | None = None) -> Check:
    expected_statuses = expected_statuses or {200}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "agentteam-health/1.0"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            status = resp.status
            ok = status in expected_statuses
            return Check(name, ok, f"{url} -> {status}")
    except urllib.error.HTTPError as exc:
        ok = exc.code in expected_statuses
        return Check(name, ok, f"{url} -> {exc.code}")
    except Exception as exc:
        return Check(name, False, f"{url} unavailable: {exc}")


def service_checks(strict_services: bool = False) -> list[Check]:
    checks: list[Check] = []

    if tcp_port_open("127.0.0.1", 8000):
        checks.append(http_check("mainline API", "http://127.0.0.1:8000/api/health", {200}))
        checks.append(http_check("port 8000 docs", "http://127.0.0.1:8000/docs", {200}))
    else:
        checks.append(Check("port 8000", False, "not running"))

    if tcp_port_open("127.0.0.1", 5173):
        checks.append(http_check("yizhang frontend", "http://127.0.0.1:5173/", {200}))
    else:
        checks.append(Check("yizhang frontend", False, "not running on 5173"))

    if tcp_port_open("127.0.0.1", 3000):
        checks.append(http_check("wolfcha frontend", "http://127.0.0.1:3000/", {200}))
    else:
        checks.append(Check("wolfcha frontend", not strict_services, "optional service not running on 3000"))

    if tcp_port_open("127.0.0.1", 8080):
        checks.append(http_check("AIWolf websocket endpoint", "http://127.0.0.1:8080/ws", {400}))
    else:
        checks.append(Check("AIWolf websocket endpoint", not strict_services, "optional service not running on 8080"))

    return checks


def deployment_checks(strict_secrets: bool = False) -> list[Check]:
    checks = [
        file_check("mainline backend venv", "repos/yizhang-werewolf-ai/backend/.venv/bin/python"),
        file_check("mainline frontend node_modules", "repos/yizhang-werewolf-ai/frontend/node_modules"),
        file_check("wolfcha node_modules", "repos/wolfcha/node_modules"),
        file_check("wolfcha local env", "repos/wolfcha/.env.local"),
        executable_check("AIWolf server binary", "repos/kano-aiwolf-nlp-server/aiwolf-nlp-server-darwin-arm64"),
        file_check("AIWolf default config", "repos/kano-aiwolf-nlp-server/default_en_5.yml"),
        file_check("Avalon venv", "repos/Avalon-LLM/.venv/bin/python"),
        file_check("ONUW venv", "repos/KylJin-Werewolf/.venv/bin/python"),
        file_check("AgentScope venv", "repos/agentscope/.venv/bin/python"),
        file_check("Sentient sample wheel", "repos/werewolf-template/src/werewolf_agents/simple_sample/dist/simplewolf-0.0.1-py3-none-any.whl"),
        json_file_check("strategy pack template", "configs/agent_strategy.baseline.v1.json"),
        json_provider_check(strict_secrets=strict_secrets),
    ]
    return checks


def print_text(checks: list[Check]) -> int:
    failures = 0
    for check in checks:
        mark = "OK" if check.ok else "FAIL"
        if not check.ok:
            failures += 1
        print(f"[{mark}] {check.name}: {check.detail}")
    print(f"\nSummary: {len(checks) - failures}/{len(checks)} checks passed")
    return 0 if failures == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    parser.add_argument("--include-services", action="store_true", help="Also probe running HTTP services")
    parser.add_argument("--strict-secrets", action="store_true", help="Fail when provider API keys still look like placeholders")
    parser.add_argument("--strict-services", action="store_true", help="Fail when optional services such as Wolfcha or AIWolf are not running")
    args = parser.parse_args()

    checks = deployment_checks(strict_secrets=args.strict_secrets)
    if args.include_services:
        checks.extend(service_checks(strict_services=args.strict_services))

    if args.json:
        print(json.dumps([check.as_dict() for check in checks], ensure_ascii=False, indent=2))
        return 0 if all(check.ok for check in checks) else 1

    return print_text(checks)


if __name__ == "__main__":
    sys.exit(main())
