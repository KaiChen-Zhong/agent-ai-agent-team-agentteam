#!/usr/bin/env python3
"""Generate a local handoff bundle for Werewolf AgentTeam review."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "agentteam.handoff_bundle.v1"
DEFAULT_OUTPUT = Path("artifacts/handoff/latest")

INCLUDED_FILES = [
    "artifacts/project_status/status.md",
    "artifacts/project_status/status.json",
    "artifacts/run_plans/real_mainline/plan.md",
    "artifacts/run_plans/real_mainline/plan.json",
    "artifacts/report_index/index.md",
    "artifacts/report_index/index.json",
    "artifacts/report_index/runs.csv",
    "artifacts/experiment_decision/decision.md",
    "artifacts/experiment_decision/decision.json",
    "artifacts/experiment_decisions/index.json",
    "artifacts/experiment_decisions/latest.json",
    "artifacts/evaluation_report/report.md",
    "artifacts/evaluation_report/report.json",
    "artifacts/review_dashboard/index.html",
    "artifacts/review_dashboard/dashboard.json",
    "repos/yizhang-werewolf-ai/backend/data/review_annotations.json",
    "docs/PRACTICAL_ROUTE.md",
    "docs/REVIEW_WORKFLOW.md",
]

OMITTED_FILES = [
    "repos/yizhang-werewolf-ai/backend/data/settings.json",
    "configs/experiments/*.local.json",
]

SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bsk-proj-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bxai-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"(?i)\b(api[_-]?key|authorization|bearer)\b[^\n]{0,40}\b[A-Za-z0-9_-]{24,}\b"),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a shareable local handoff bundle.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--no-refresh", action="store_true", help="Use existing status artifacts without regenerating them.")
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def run_refresh() -> list[dict[str, Any]]:
    commands = [
        ["./scripts/prepare-real-mainline-run.sh"],
        ["./scripts/generate-project-status.sh"],
    ]
    results: list[dict[str, Any]] = []
    for command in commands:
        completed = subprocess.run(command, check=False, capture_output=True, text=True, timeout=120)
        results.append(
            {
                "command": " ".join(command),
                "exit_code": completed.returncode,
                "stdout": completed.stdout.strip(),
                "stderr": completed.stderr.strip(),
            }
        )
        if completed.returncode != 0:
            output = "\n".join(part for part in (completed.stdout.strip(), completed.stderr.strip()) if part)
            raise RuntimeError(f"{' '.join(command)} failed with exit {completed.returncode}: {output[-1600:]}")
    return results


def copy_file(src: Path, output: Path, copied: list[dict[str, Any]], missing: list[str]) -> None:
    if not src.exists():
        missing.append(str(src))
        return
    if not src.is_file():
        missing.append(f"{src} is not a file")
        return
    dest = output / src
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    copied.append(
        {
            "source": str(src),
            "bundle_path": str(dest),
            "bundle_relative_path": str(dest.relative_to(output)),
            **file_integrity(dest),
        }
    )


def file_integrity(path: Path) -> dict[str, Any]:
    return {
        "size_bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def share_check(output: Path, copied: list[dict[str, Any]]) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    for item in copied:
        source = item.get("source", "")
        bundle_path = item.get("bundle_path", "")
        path = Path(bundle_path)
        if source.endswith("settings.json") or source.endswith(".local.json"):
            issues.append({"path": bundle_path, "reason": "forbidden local/private file copied"})
            continue
        if not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                issues.append({"path": bundle_path, "reason": "possible API key or bearer token"})
                break
    return {
        "ok": not issues,
        "checked_files": len(copied),
        "issue_count": len(issues),
        "issues": issues,
    }


def status_summary(status: dict[str, Any]) -> dict[str, Any]:
    mainline = status.get("mainline", {}) if isinstance(status.get("mainline"), dict) else {}
    provider = mainline.get("provider", {}) if isinstance(mainline.get("provider"), dict) else {}
    runtime = provider.get("runtime_provider", {}) if isinstance(provider.get("runtime_provider"), dict) else {}
    gates = mainline.get("gates", {}) if isinstance(mainline.get("gates"), dict) else {}
    return {
        "phase": str(status.get("phase") or ""),
        "complete": bool(status.get("complete")),
        "ready_for_candidate_ab": bool(status.get("ready_for_candidate_ab")),
        "default_provider": str(provider.get("default_provider") or ""),
        "runtime_provider_type": str(runtime.get("provider_type") or ""),
        "runtime_key_status": str(runtime.get("key_status") or ""),
        "backend_running": bool(gates.get("backend_running")),
        "real_provider_ready": bool(gates.get("real_provider_ready")),
        "canary_collected": bool(gates.get("canary_collected")),
        "baseline_collected": bool(gates.get("baseline_collected")),
    }


def render_readme(manifest: dict[str, Any], status: dict[str, Any]) -> str:
    blockers = status.get("blockers", []) if isinstance(status.get("blockers"), list) else []
    next_actions = status.get("next_actions", []) if isinstance(status.get("next_actions"), list) else []
    run_plan = status.get("run_plan", {}) if isinstance(status.get("run_plan"), dict) else {}
    copied = manifest.get("copied_files", []) if isinstance(manifest.get("copied_files"), list) else []
    missing = manifest.get("missing_files", []) if isinstance(manifest.get("missing_files"), list) else []
    sharing = manifest.get("share_check", {}) if isinstance(manifest.get("share_check"), dict) else {}

    blocker_text = "\n".join(f"- {item}" for item in blockers) or "- None"
    action_text = "\n".join(f"{index}. {item}" for index, item in enumerate(next_actions, 1)) or "1. None"
    copied_text = "\n".join(f"- `{item.get('bundle_path')}`" for item in copied if isinstance(item, dict)) or "- None"
    missing_text = "\n".join(f"- `{item}`" for item in missing) or "- None"
    omitted_text = "\n".join(f"- `{item}`" for item in OMITTED_FILES)

    return f"""# Werewolf AgentTeam Handoff

Generated at: `{manifest['generated_at']}`

## Status

- Phase: `{status.get('phase', '')}`
- Complete: `{status.get('complete', False)}`
- Ready for candidate A/B: `{status.get('ready_for_candidate_ab', False)}`
- Immediate next command:

```bash
{run_plan.get('immediate_next_command', '')}
```

## Blockers

{blocker_text}

## Next Actions

{action_text}

## Included Files

{copied_text}

## Missing Optional Files

{missing_text}

## Share Check

- Safe to share: `{sharing.get('ok', False)}`
- Checked files: `{sharing.get('checked_files', 0)}`
- Issues: `{sharing.get('issue_count', 0)}`

## Integrity

SHA-256 hashes and file sizes are recorded in `manifest.json` under `copied_files` and `generated_files`.
Verify them from the workspace root:

```bash
./scripts/verify-handoff-bundle.sh {manifest.get('output_dir', 'artifacts/handoff/latest')}
```

## Not Included

The bundle intentionally omits local secrets and machine-specific experiment configs:

{omitted_text}
"""


def main() -> int:
    args = parse_args()
    refresh_results: list[dict[str, Any]] = []
    if not args.no_refresh:
        refresh_results = run_refresh()

    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    copied: list[dict[str, Any]] = []
    missing: list[str] = []
    for item in INCLUDED_FILES:
        copy_file(Path(item), output, copied, missing)

    status = read_json(Path("artifacts/project_status/status.json"))
    sharing = share_check(output, copied)
    readme_path = output / "README.md"
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": utc_now(),
        "output_dir": str(output),
        "readme": str(readme_path),
        "refresh": refresh_results,
        "status_summary": status_summary(status),
        "copied_files": copied,
        "missing_files": missing,
        "omitted_files": OMITTED_FILES,
        "share_check": sharing,
    }
    readme_path.write_text(render_readme(manifest, status).rstrip() + "\n", encoding="utf-8")
    manifest["generated_files"] = [
        {
            "name": "README.md",
            "bundle_path": str(readme_path),
            "bundle_relative_path": "README.md",
            **file_integrity(readme_path),
        }
    ]
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Generated handoff bundle: {output / 'README.md'}")
    print(f"Generated handoff manifest: {output / 'manifest.json'}")
    print(f"Copied {len(copied)} file(s); missing {len(missing)} optional file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
