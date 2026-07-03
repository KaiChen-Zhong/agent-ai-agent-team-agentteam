#!/usr/bin/env python3
"""Archive evaluation and review artifacts into a stable experiment/run directory."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ARCHIVE_SCHEMA_VERSION = "agentteam.evaluation_archive.v1"
DEFAULT_REPORT_DIR = Path("artifacts/evaluation_report")
DEFAULT_DASHBOARD_DIR = Path("artifacts/review_dashboard")
DEFAULT_OUTPUT_ROOT = Path("artifacts/reports")
DEFAULT_INDEX_OUTPUT_DIR = Path("artifacts/report_index")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Copy report, dashboard, batch, and normalized index artifacts into artifacts/reports/<experiment>/<run>."
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=DEFAULT_REPORT_DIR,
        help=f"Directory containing report.json and report.md. Default: {DEFAULT_REPORT_DIR}",
    )
    parser.add_argument(
        "--dashboard-dir",
        type=Path,
        default=DEFAULT_DASHBOARD_DIR,
        help=f"Directory containing dashboard.json and index.html. Default: {DEFAULT_DASHBOARD_DIR}",
    )
    parser.add_argument("--batch-run", type=Path, help="Optional batch run JSON to copy into the archive.")
    parser.add_argument(
        "--output-root",
        type=Path,
        default=DEFAULT_OUTPUT_ROOT,
        help=f"Archive root. Default: {DEFAULT_OUTPUT_ROOT}",
    )
    parser.add_argument("--experiment-id", help="Override experiment id for the archive path.")
    parser.add_argument("--run-id", help="Override run id for the archive path.")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing archive directory.")
    parser.add_argument("--no-latest", action="store_true", help="Do not update <experiment>/latest.json.")
    parser.add_argument("--no-index", action="store_true", help="Do not regenerate the cross-run report index.")
    parser.add_argument(
        "--index-output",
        type=Path,
        default=DEFAULT_INDEX_OUTPUT_DIR,
        help=f"Report index output directory. Default: {DEFAULT_INDEX_OUTPUT_DIR}",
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


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def safe_id(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or fallback


def timestamp_id(value: str) -> str:
    if not value:
        return datetime.now().strftime("%Y%m%d_%H%M%S")
    return safe_id(value.replace(":", "").replace("-", "").replace("+00:00", "Z"), "run")


def as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def derive_experiment_id(report: dict[str, Any], override: str | None, report_dir: Path) -> str:
    if override:
        return override
    experiment = report.get("experiment", {})
    if isinstance(experiment, dict) and experiment.get("experiment_id"):
        return str(experiment["experiment_id"])

    experiment_counts = report.get("experiment_counts", {})
    if isinstance(experiment_counts, dict):
        named = [key for key in experiment_counts if key and key != "ad_hoc"]
        if len(named) == 1:
            return str(named[0])

    report_dir_name = report_dir.name
    if report_dir_name == "evaluation_report":
        return "mainline_ad_hoc"
    if report_dir_name.endswith("_evaluation_report"):
        return report_dir_name.removesuffix("_evaluation_report")
    return safe_id(report_dir_name, "ad_hoc")


def derive_run_id(report: dict[str, Any], override: str | None) -> str:
    if override:
        return override
    batch_run = report.get("batch_run", {})
    if isinstance(batch_run, dict) and batch_run.get("run_id"):
        return str(batch_run["run_id"])
    return f"report_{timestamp_id(str(report.get('generated_at') or ''))}"


def copy_if_exists(source: Path, destination: Path, files: dict[str, str], key: str, warnings: list[str]) -> None:
    if not source.exists():
        warnings.append(f"Missing optional artifact: {source}")
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    files[key] = str(destination)


def copy_dir_if_exists(source: Path, destination: Path, files: dict[str, str], key: str, warnings: list[str]) -> None:
    if not source.exists() or not source.is_dir():
        warnings.append(f"Missing optional artifact directory: {source}")
        return
    if destination.exists():
        shutil.rmtree(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination)
    files[key] = str(destination)


def copy_memory_snapshots(
    batch_run_data: dict[str, Any],
    archive_dir: Path,
    files: dict[str, str],
    warnings: list[str],
) -> dict[str, Any]:
    memory = batch_run_data.get("memory", {})
    if not isinstance(memory, dict):
        return {}

    archived: dict[str, Any] = {
        "agent_memory_dir": str(memory.get("agent_memory_dir", "")),
        "snapshot_root": str(memory.get("snapshot_root", "")),
        "snapshot_before": bool(memory.get("snapshot_before")),
        "reset_before": bool(memory.get("reset_before")),
        "snapshot_after": bool(memory.get("snapshot_after")),
        "reset": memory.get("reset", {}) if isinstance(memory.get("reset"), dict) else {},
        "before_snapshot_dir": "",
        "after_snapshot_dir": "",
    }

    before_snapshot_dir = str(memory.get("before_snapshot_dir") or "")
    if before_snapshot_dir:
        destination = archive_dir / "memory_snapshots" / "before"
        copy_dir_if_exists(Path(before_snapshot_dir), destination, files, "memory_snapshot_before_dir", warnings)
        if destination.exists():
            archived["before_snapshot_dir"] = str(destination)

    after_snapshot_dir = str(memory.get("after_snapshot_dir") or "")
    if after_snapshot_dir:
        destination = archive_dir / "memory_snapshots" / "after"
        copy_dir_if_exists(Path(after_snapshot_dir), destination, files, "memory_snapshot_after_dir", warnings)
        if destination.exists():
            archived["after_snapshot_dir"] = str(destination)

    return archived


def archive_artifacts(
    report_dir: Path,
    dashboard_dir: Path,
    output_root: Path,
    batch_run: Path | None,
    experiment_id_override: str | None,
    run_id_override: str | None,
    overwrite: bool,
    update_latest: bool,
) -> dict[str, Any]:
    report_json = report_dir / "report.json"
    if not report_json.exists():
        raise FileNotFoundError(f"Required report JSON not found: {report_json}")

    report = read_json(report_json)
    experiment_id = safe_id(derive_experiment_id(report, experiment_id_override, report_dir), "ad_hoc")
    run_id = safe_id(derive_run_id(report, run_id_override), "run")
    archive_dir = output_root / experiment_id / run_id

    if archive_dir.exists():
        if not overwrite:
            raise FileExistsError(f"Archive already exists: {archive_dir}. Use --overwrite to replace it.")
        shutil.rmtree(archive_dir)
    archive_dir.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []
    files: dict[str, str] = {}

    copy_if_exists(report_json, archive_dir / "report.json", files, "report_json", warnings)
    copy_if_exists(report_dir / "report.md", archive_dir / "report.md", files, "report_md", warnings)
    copy_if_exists(dashboard_dir / "dashboard.json", archive_dir / "dashboard.json", files, "dashboard_json", warnings)
    copy_if_exists(dashboard_dir / "index.html", archive_dir / "review_dashboard.html", files, "review_dashboard_html", warnings)

    batch_run_path = batch_run
    report_batch = report.get("batch_run", {})
    if batch_run_path is None and isinstance(report_batch, dict) and report_batch.get("batch_run_file"):
        batch_run_path = Path(str(report_batch["batch_run_file"]))
    batch_run_data: dict[str, Any] = {}
    if batch_run_path:
        copy_if_exists(batch_run_path, archive_dir / "batch_run.json", files, "batch_run_json", warnings)
        if batch_run_path.exists():
            batch_run_data = read_json(batch_run_path)

    source_index = report.get("source_index")
    if source_index:
        copy_if_exists(Path(str(source_index)), archive_dir / "normalized_index.json", files, "normalized_index_json", warnings)

    readiness = report.get("readiness", {}) if isinstance(report.get("readiness"), dict) else {}
    batch_summary = report_batch.get("summary", {}) if isinstance(report_batch, dict) and isinstance(report_batch.get("summary"), dict) else {}
    archived_memory = copy_memory_snapshots(batch_run_data, archive_dir, files, warnings) if batch_run_data else {}
    manifest = {
        "schema_version": ARCHIVE_SCHEMA_VERSION,
        "generated_at": utc_now(),
        "experiment_id": experiment_id,
        "run_id": run_id,
        "archive_dir": str(archive_dir),
        "report_dir": str(report_dir),
        "dashboard_dir": str(dashboard_dir),
        "source_index": str(source_index or ""),
        "readiness": {
            "status": readiness.get("status", ""),
            "decision": readiness.get("decision", ""),
            "comparison_eligible_games": as_int(readiness.get("comparison_eligible_games")),
            "high_priority_review_games": as_int(readiness.get("high_priority_review_games")),
        },
        "batch": {
            "run_id": report_batch.get("run_id", "") if isinstance(report_batch, dict) else "",
            "requested_games": as_int(report_batch.get("requested_games")) if isinstance(report_batch, dict) else 0,
            "completed": as_int(batch_summary.get("completed")),
            "failed": as_int(batch_summary.get("failed")),
            "timeouts": as_int(batch_summary.get("timeouts")),
        },
        "memory": archived_memory,
        "report": {
            "generated_at": report.get("generated_at", ""),
            "game_count": as_int(report.get("game_count")),
            "completed_game_count": as_int(report.get("completed_game_count")),
            "experiment": report.get("experiment", {}) if isinstance(report.get("experiment"), dict) else {},
            "pricing": report.get("pricing", {}) if isinstance(report.get("pricing"), dict) else {},
        },
        "files": files,
        "warnings": warnings,
    }

    manifest_path = archive_dir / "manifest.json"
    write_json(manifest_path, manifest)
    manifest["manifest_file"] = str(manifest_path)
    write_json(manifest_path, manifest)

    if update_latest:
        write_json(output_root / experiment_id / "latest.json", manifest)

    return manifest


def print_text(manifest: dict[str, Any]) -> None:
    print(f"Archived evaluation artifacts: {manifest['archive_dir']}")
    print(f"Manifest: {manifest['manifest_file']}")
    if manifest.get("report_index_file"):
        print(f"Report index: {manifest['report_index_file']}")
    print(
        "Readiness: "
        f"{manifest['readiness']['status']}, "
        f"eligible={manifest['readiness']['comparison_eligible_games']}, "
        f"high_review={manifest['readiness']['high_priority_review_games']}"
    )
    if manifest["warnings"]:
        print("Warnings:")
        for warning in manifest["warnings"]:
            print(f"- {warning}")


def regenerate_report_index(archive_root: Path, index_output: Path) -> dict[str, Any]:
    command = [
        sys.executable,
        "tools/generate_report_index.py",
        "--archive-root",
        str(archive_root),
        "--output",
        str(index_output),
    ]
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    return {
        "exit_code": completed.returncode,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
        "index_file": str(index_output / "index.md") if completed.returncode == 0 else "",
        "index_json": str(index_output / "index.json") if completed.returncode == 0 else "",
        "runs_csv": str(index_output / "runs.csv") if completed.returncode == 0 else "",
    }


def main() -> int:
    args = parse_args()
    try:
        manifest = archive_artifacts(
            report_dir=args.report_dir,
            dashboard_dir=args.dashboard_dir,
            output_root=args.output_root,
            batch_run=args.batch_run,
            experiment_id_override=args.experiment_id,
            run_id_override=args.run_id,
            overwrite=args.overwrite,
            update_latest=not args.no_latest,
        )
        if not args.no_index:
            index_result = regenerate_report_index(args.output_root, args.index_output)
            manifest["report_index"] = index_result
            manifest["report_index_file"] = index_result.get("index_file", "")
            if index_result["exit_code"] != 0:
                manifest.setdefault("warnings", []).append(
                    f"Report index regeneration failed with exit code {index_result['exit_code']}: {index_result.get('stderr') or index_result.get('stdout')}"
                )
            write_json(Path(manifest["manifest_file"]), manifest)
            if not args.no_latest:
                write_json(args.output_root / manifest["experiment_id"] / "latest.json", manifest)
    except Exception as exc:  # noqa: BLE001 - command-line tool should produce a stable error.
        result = {"ok": False, "error": str(exc)}
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"Archive failed: {exc}")
        return 1

    manifest["ok"] = True
    if args.json:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    else:
        print_text(manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
