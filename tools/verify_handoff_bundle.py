#!/usr/bin/env python3
"""Verify a Werewolf AgentTeam handoff bundle manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify handoff bundle file hashes and share-check status.")
    parser.add_argument("bundle", nargs="?", default="artifacts/handoff/latest", type=Path)
    parser.add_argument("--allow-share-issues", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def read_manifest(bundle: Path) -> tuple[Path, dict[str, Any]]:
    manifest_path = bundle / "manifest.json" if bundle.is_dir() else bundle
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"manifest must be a JSON object: {manifest_path}")
    return manifest_path, data


def file_path(bundle: Path, item: dict[str, Any]) -> Path:
    relative = str(item.get("bundle_relative_path") or "")
    if relative:
        return bundle / relative
    raw = Path(str(item.get("bundle_path") or ""))
    return raw if raw.exists() else bundle / raw.name


def verify(bundle: Path, allow_share_issues: bool) -> dict[str, Any]:
    manifest_path, manifest = read_manifest(bundle)
    root = manifest_path.parent
    failures: list[str] = []
    checked = 0
    expected_items = []
    for key in ("copied_files", "generated_files"):
        values = manifest.get(key, [])
        if isinstance(values, list):
            expected_items.extend(values)
    for item in expected_items:
        if not isinstance(item, dict):
            failures.append("manifest file list contains a non-object item")
            continue
        path = file_path(root, item)
        if not path.exists():
            failures.append(f"missing file: {path}")
            continue
        checked += 1
        expected_size = item.get("size_bytes")
        if expected_size is not None and path.stat().st_size != int(expected_size):
            failures.append(f"size mismatch: {path}")
        expected_hash = str(item.get("sha256") or "")
        if expected_hash and hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
            failures.append(f"sha256 mismatch: {path}")

    share_check = manifest.get("share_check", {}) if isinstance(manifest.get("share_check"), dict) else {}
    if not allow_share_issues and not share_check.get("ok", False):
        failures.append("share_check is not ok")

    return {
        "ok": not failures,
        "manifest": str(manifest_path),
        "checked_files": checked,
        "expected_files": len(expected_items),
        "share_ok": bool(share_check.get("ok", False)),
        "failures": failures,
    }


def main() -> int:
    args = parse_args()
    result = verify(args.bundle, args.allow_share_issues)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Handoff bundle: {result['manifest']}")
        print(f"Files: {result['checked_files']}/{result['expected_files']}")
        print(f"Share check: {'OK' if result['share_ok'] else 'FAIL'}")
        if result["failures"]:
            print("Failures:")
            for item in result["failures"]:
                print(f"- {item}")
        else:
            print("Verification passed.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
