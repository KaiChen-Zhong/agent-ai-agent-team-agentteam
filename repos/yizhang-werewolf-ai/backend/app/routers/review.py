import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.config import REVIEW_ANNOTATIONS_FILE

router = APIRouter()

WORKSPACE_ROOT = Path(__file__).resolve().parents[5]

REVIEW_SOURCES: dict[str, dict[str, str | Path]] = {
    "mainline": {
        "label": "主线实验",
        "description": "本地 yizhang 狼人杀主线对局、批量实验和评测报告。",
        "dashboard": WORKSPACE_ROOT / "artifacts" / "review_dashboard" / "dashboard.json",
    },
    "onuw": {
        "label": "ONUW 基准",
        "description": "KylJin One Night Ultimate Werewolf 公开日志适配后的离线基准。",
        "dashboard": WORKSPACE_ROOT / "artifacts" / "onuw_review_dashboard" / "dashboard.json",
    },
}
DECISION_ARTIFACT = WORKSPACE_ROOT / "artifacts" / "experiment_decision" / "decision.json"
DECISION_HISTORY_INDEX = WORKSPACE_ROOT / "artifacts" / "experiment_decisions" / "index.json"
PROJECT_STATUS_ARTIFACT = WORKSPACE_ROOT / "artifacts" / "project_status" / "status.json"
PROJECT_STATUS_REFRESH_SCRIPT = WORKSPACE_ROOT / "scripts" / "generate-project-status.sh"
PROJECT_STATUS_GENERATOR = WORKSPACE_ROOT / "tools" / "generate_project_status_report.py"
HANDOFF_BUNDLE_SCRIPT = WORKSPACE_ROOT / "scripts" / "generate-handoff-bundle.sh"
HANDOFF_VERIFY_SCRIPT = WORKSPACE_ROOT / "scripts" / "verify-handoff-bundle.sh"
HANDOFF_BUNDLE_MANIFEST = WORKSPACE_ROOT / "artifacts" / "handoff" / "latest" / "manifest.json"
HANDOFF_BUNDLE_DIR = WORKSPACE_ROOT / "artifacts" / "handoff" / "latest"
RUN_PLAN_ARTIFACT = WORKSPACE_ROOT / "artifacts" / "run_plans" / "real_mainline" / "plan.json"
RUN_PLAN_PREPARE_SCRIPT = WORKSPACE_ROOT / "scripts" / "prepare-real-mainline-run.sh"
STRATEGY_INSTALL_SCRIPT = WORKSPACE_ROOT / "scripts" / "install-mainline-strategy.sh"
BASELINE_STRATEGY_PACK = WORKSPACE_ROOT / "configs" / "agent_strategy.baseline.v1.json"
BASELINE_PREFLIGHT_SCRIPT = WORKSPACE_ROOT / "scripts" / "check-mainline-baseline-ready.sh"
BASELINE_PREFLIGHT_CONFIG = WORKSPACE_ROOT / "configs" / "experiments" / "mainline_9p_hunter_baseline.local.json"
CANARY_RESULT_GATE_SCRIPT = WORKSPACE_ROOT / "scripts" / "check-real-canary-result.sh"
BASELINE_RESULT_GATE_SCRIPT = WORKSPACE_ROOT / "scripts" / "check-real-baseline-result.sh"
PRICING_EXAMPLE_FILE = WORKSPACE_ROOT / "configs" / "model_pricing.example.json"
PRICING_LOCAL_FILE = WORKSPACE_ROOT / "configs" / "model_pricing.local.json"
STATUS_SETTINGS = WORKSPACE_ROOT / "repos" / "yizhang-werewolf-ai" / "backend" / "data" / "settings.json"
STATUS_STRATEGY = WORKSPACE_ROOT / "repos" / "yizhang-werewolf-ai" / "backend" / "data" / "strategy_pack.json"
STATUS_LATEST_BATCH = WORKSPACE_ROOT / "artifacts" / "batch_runs" / "latest.json"
STATUS_REPORT = WORKSPACE_ROOT / "artifacts" / "evaluation_report" / "report.json"
STATUS_REPORT_INDEX = WORKSPACE_ROOT / "artifacts" / "report_index" / "index.json"

ANNOTATION_SCHEMA_VERSION = "werewolf.review_annotations.v1"
VALID_REVIEW_STATUSES = {"unreviewed", "reviewed", "needs_fix", "accepted"}
VALID_SEVERITIES = {"none", "low", "medium", "high"}


class ReviewAnnotationInput(BaseModel):
    status: str = "reviewed"
    severity: str = "none"
    reviewer: str = ""
    tags: list[str] = Field(default_factory=list)
    note: str = ""


class LocalConfigWriteInput(BaseModel):
    force: bool = False
    use_local_pricing: bool = True


class PricingInitInput(BaseModel):
    force: bool = False


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(WORKSPACE_ROOT))
    except ValueError:
        return str(path)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"Review artifact not found: {_display_path(path)}") from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail=f"Invalid review artifact JSON: {_display_path(path)}") from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=500, detail=f"Review artifact must be a JSON object: {_display_path(path)}")
    return data


def _read_optional_json(path: Path) -> tuple[dict[str, Any], str]:
    if not path.exists():
        return {}, f"missing: {_display_path(path)}"
    try:
        return _read_json(path), ""
    except HTTPException as exc:
        return {}, str(exc.detail)


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _provider_key_status(provider: dict[str, Any]) -> str:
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


def _select_default_provider(settings: dict[str, Any]) -> dict[str, Any]:
    providers = [item for item in settings.get("providers", []) if isinstance(item, dict)]
    default_name = str(settings.get("default_provider", "")).strip()
    if default_name:
        for provider in providers:
            if provider.get("name") == default_name:
                return provider
    return providers[0] if providers else {}


def _default_model(provider: dict[str, Any]) -> str:
    if provider.get("default_model"):
        return str(provider["default_model"])
    models = provider.get("models", [])
    if not isinstance(models, list):
        return ""
    return str(models[0]) if models else ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _annotation_key(source_id: str, game_id: str) -> str:
    return f"{source_id}::{game_id}"


def _load_annotation_store() -> dict[str, Any]:
    if not REVIEW_ANNOTATIONS_FILE.exists():
        return {"schema_version": ANNOTATION_SCHEMA_VERSION, "annotations": []}

    try:
        data = json.loads(REVIEW_ANNOTATIONS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail=f"Invalid annotation JSON: {REVIEW_ANNOTATIONS_FILE}") from exc

    if not isinstance(data, dict):
        raise HTTPException(status_code=500, detail=f"Annotation store must be a JSON object: {REVIEW_ANNOTATIONS_FILE}")

    annotations = data.get("annotations", [])
    if not isinstance(annotations, list):
        raise HTTPException(status_code=500, detail="Annotation store 'annotations' must be a list")

    return {"schema_version": data.get("schema_version") or ANNOTATION_SCHEMA_VERSION, "annotations": annotations}


def _save_annotation_store(store: dict[str, Any]) -> None:
    REVIEW_ANNOTATIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    REVIEW_ANNOTATIONS_FILE.write_text(json.dumps(store, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _annotation_map(store: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for item in store.get("annotations", []):
        if not isinstance(item, dict):
            continue
        source_id = str(item.get("source_id") or "")
        game_id = str(item.get("game_id") or "")
        if source_id and game_id:
            result[_annotation_key(source_id, game_id)] = item
    return result


def _validate_source(source_id: str) -> None:
    if source_id not in REVIEW_SOURCES:
        raise HTTPException(status_code=404, detail=f"Unknown review source: {source_id}")


def _clean_annotation(source_id: str, game_id: str, annotation: ReviewAnnotationInput, created_at: str | None = None) -> dict[str, Any]:
    status = annotation.status.strip() or "reviewed"
    severity = annotation.severity.strip() or "none"
    if status not in VALID_REVIEW_STATUSES:
        raise HTTPException(status_code=422, detail=f"Invalid review status: {status}")
    if severity not in VALID_SEVERITIES:
        raise HTTPException(status_code=422, detail=f"Invalid review severity: {severity}")

    tags = sorted({tag.strip() for tag in annotation.tags if tag.strip()})
    now = _utc_now()
    return {
        "source_id": source_id,
        "game_id": game_id,
        "status": status,
        "severity": severity,
        "reviewer": annotation.reviewer.strip(),
        "tags": tags,
        "note": annotation.note.strip(),
        "created_at": created_at or now,
        "updated_at": now,
    }


def _source_payload(source_id: str, source: dict[str, str | Path]) -> dict[str, Any]:
    dashboard = source["dashboard"]
    if not isinstance(dashboard, Path):
        raise HTTPException(status_code=500, detail=f"Invalid dashboard path for source: {source_id}")

    payload: dict[str, Any] = {
        "source_id": source_id,
        "label": source["label"],
        "description": source["description"],
        "path": _display_path(dashboard),
        "available": dashboard.exists(),
        "game_count": 0,
        "generated_at": "",
    }

    if dashboard.exists():
        data = _read_json(dashboard)
        payload["game_count"] = int(data.get("game_count") or 0)
        payload["generated_at"] = str(data.get("generated_at") or "")
        payload["source_index"] = str(data.get("source_index") or "")
        payload["source_report"] = str(data.get("source_report") or "")

    return payload


def _decision_payload() -> dict[str, Any]:
    payload: dict[str, Any] = {
        "path": _display_path(DECISION_ARTIFACT),
        "available": DECISION_ARTIFACT.exists(),
        "generated_at": "",
        "decision": {},
        "gate": {},
        "high_signal_deltas": {},
    }
    if not DECISION_ARTIFACT.exists():
        return payload

    data = _read_json(DECISION_ARTIFACT)
    payload["generated_at"] = str(data.get("generated_at") or "")
    payload["schema_version"] = str(data.get("schema_version") or "")
    payload["decision"] = data.get("decision", {}) if isinstance(data.get("decision"), dict) else {}
    payload["gate"] = data.get("gate", {}) if isinstance(data.get("gate"), dict) else {}
    payload["high_signal_deltas"] = (
        data.get("high_signal_deltas", {}) if isinstance(data.get("high_signal_deltas"), dict) else {}
    )
    payload["manual_checklist"] = data.get("manual_checklist", []) if isinstance(data.get("manual_checklist"), list) else []
    payload["inputs"] = data.get("inputs", {}) if isinstance(data.get("inputs"), dict) else {}
    return payload


def _decision_history_payload() -> dict[str, Any]:
    payload: dict[str, Any] = {
        "path": _display_path(DECISION_HISTORY_INDEX),
        "available": DECISION_HISTORY_INDEX.exists(),
        "generated_at": "",
        "decision_count": 0,
        "latest_decision": {},
        "decisions": [],
    }
    if not DECISION_HISTORY_INDEX.exists():
        return payload

    data = _read_json(DECISION_HISTORY_INDEX)
    decisions = data.get("decisions", []) if isinstance(data.get("decisions"), list) else []
    payload["schema_version"] = str(data.get("schema_version") or "")
    payload["generated_at"] = str(data.get("generated_at") or "")
    payload["decision_count"] = int(data.get("decision_count") or len(decisions))
    payload["latest_decision"] = data.get("latest_decision", {}) if isinstance(data.get("latest_decision"), dict) else {}
    payload["decisions"] = [item for item in decisions if isinstance(item, dict)]
    return payload


def _project_status_payload() -> dict[str, Any]:
    payload: dict[str, Any] = {
        "path": _display_path(PROJECT_STATUS_ARTIFACT),
        "available": PROJECT_STATUS_ARTIFACT.exists(),
        "generated_at": "",
        "phase": "",
        "complete": False,
        "ready_for_real_baseline_preflight": False,
        "ready_for_candidate_ab": False,
        "blockers": [],
        "next_actions": [],
        "important_artifacts": [],
        "handoff": {},
        "handoff_bundle": _handoff_bundle_payload(),
        "run_plan": {},
        "pricing": _pricing_payload(),
    }
    if not PROJECT_STATUS_ARTIFACT.exists():
        return payload

    data = _read_json(PROJECT_STATUS_ARTIFACT)
    payload["schema_version"] = str(data.get("schema_version") or "")
    payload["generated_at"] = str(data.get("generated_at") or "")
    payload["phase"] = str(data.get("phase") or "")
    payload["complete"] = bool(data.get("complete"))
    payload["ready_for_real_baseline_preflight"] = bool(data.get("ready_for_real_baseline_preflight"))
    payload["ready_for_candidate_ab"] = bool(data.get("ready_for_candidate_ab"))
    payload["blockers"] = data.get("blockers", []) if isinstance(data.get("blockers"), list) else []
    payload["next_actions"] = data.get("next_actions", []) if isinstance(data.get("next_actions"), list) else []
    payload["important_artifacts"] = (
        data.get("important_artifacts", []) if isinstance(data.get("important_artifacts"), list) else []
    )
    payload["handoff"] = data.get("handoff", {}) if isinstance(data.get("handoff"), dict) else {}
    payload["handoff_bundle"] = _handoff_bundle_payload()
    payload["report_index"] = data.get("report_index", {}) if isinstance(data.get("report_index"), dict) else {}
    payload["decision_index"] = data.get("decision_index", {}) if isinstance(data.get("decision_index"), dict) else {}
    payload["run_plan"] = data.get("run_plan", {}) if isinstance(data.get("run_plan"), dict) else {}
    payload["pricing"] = _pricing_payload()
    return payload


def _handoff_bundle_payload() -> dict[str, Any]:
    if not HANDOFF_BUNDLE_MANIFEST.exists():
        return {
            "available": False,
            "safe_to_share": False,
            "manifest": _display_path(HANDOFF_BUNDLE_MANIFEST),
            "generated_at": "",
            "output_dir": _display_path(HANDOFF_BUNDLE_MANIFEST.parent),
            "readme": _display_path(HANDOFF_BUNDLE_MANIFEST.parent / "README.md"),
            "copied_count": 0,
            "missing_count": 0,
            "status_summary": {},
            "share_check": {},
        }
    data, error = _read_optional_json(HANDOFF_BUNDLE_MANIFEST)
    copied = data.get("copied_files", []) if isinstance(data.get("copied_files"), list) else []
    missing = data.get("missing_files", []) if isinstance(data.get("missing_files"), list) else []
    share_check = data.get("share_check", {}) if isinstance(data.get("share_check"), dict) else {}
    return {
        "available": not bool(error),
        "safe_to_share": bool(share_check.get("ok")) and not bool(error),
        "manifest": _display_path(HANDOFF_BUNDLE_MANIFEST),
        "generated_at": str(data.get("generated_at") or ""),
        "output_dir": str(data.get("output_dir") or _display_path(HANDOFF_BUNDLE_MANIFEST.parent)),
        "readme": str(data.get("readme") or _display_path(HANDOFF_BUNDLE_MANIFEST.parent / "README.md")),
        "copied_count": len(copied),
        "missing_count": len(missing),
        "status_summary": data.get("status_summary", {}) if isinstance(data.get("status_summary"), dict) else {},
        "share_check": share_check,
        "error": error,
    }


def _pricing_payload() -> dict[str, Any]:
    needs_review = False
    usable = False
    reason = ""
    price_count = 0
    if PRICING_LOCAL_FILE.exists():
        data, error = _read_optional_json(PRICING_LOCAL_FILE)
        prices = data.get("prices", []) if isinstance(data.get("prices"), list) else []
        price_count = len([item for item in prices if isinstance(item, dict)])
        text = json.dumps(data, ensure_ascii=False).lower()
        needs_review = bool(error) or "example" in text or price_count == 0
        usable = not needs_review
        if error:
            reason = error
        elif price_count == 0:
            reason = "local pricing has no price rows"
        elif needs_review:
            reason = "local pricing still contains example markers"
        else:
            reason = "local pricing appears customized"
    return {
        "example_file": _display_path(PRICING_EXAMPLE_FILE),
        "example_exists": PRICING_EXAMPLE_FILE.exists(),
        "local_file": _display_path(PRICING_LOCAL_FILE),
        "local_exists": PRICING_LOCAL_FILE.exists(),
        "needs_review": needs_review,
        "usable_for_runs": usable,
        "price_count": price_count,
        "review_reason": reason,
        "note": "Update local prices before using cost estimates for decisions.",
    }


def _refresh_project_status() -> dict[str, Any]:
    if not PROJECT_STATUS_REFRESH_SCRIPT.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Project status refresh script not found: {_display_path(PROJECT_STATUS_REFRESH_SCRIPT)}",
        )
    completed = subprocess.run(
        [str(PROJECT_STATUS_REFRESH_SCRIPT)],
        cwd=WORKSPACE_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if completed.returncode != 0:
        output = "\n".join(part.strip() for part in (completed.stdout, completed.stderr) if part.strip())
        raise HTTPException(
            status_code=500,
            detail=f"Project status refresh failed with exit code {completed.returncode}: {output[-1600:]}",
        )
    payload = _project_status_payload()
    payload["refresh"] = {
        "ok": True,
        "refreshed_at": _utc_now(),
        "stdout": completed.stdout.strip(),
    }
    return payload


def _generate_handoff_bundle() -> dict[str, Any]:
    if not HANDOFF_BUNDLE_SCRIPT.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Handoff bundle script not found: {_display_path(HANDOFF_BUNDLE_SCRIPT)}",
        )
    completed = _run_workspace_command([str(HANDOFF_BUNDLE_SCRIPT)], "Handoff bundle generation", timeout=180)
    payload = _project_status_payload()
    payload["handoff_bundle"] = _handoff_bundle_payload()
    payload["handoff_bundle_generation"] = {
        "ok": True,
        "generated_at": _utc_now(),
        "stdout": completed.stdout.strip(),
    }
    return payload


def _verify_handoff_bundle() -> dict[str, Any]:
    if not HANDOFF_VERIFY_SCRIPT.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Handoff verification script not found: {_display_path(HANDOFF_VERIFY_SCRIPT)}",
        )
    payload = _project_status_payload()
    try:
        completed = subprocess.run(
            [str(HANDOFF_VERIFY_SCRIPT), _display_path(HANDOFF_BUNDLE_DIR), "--json"],
            cwd=WORKSPACE_ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=90,
        )
        result = json.loads(completed.stdout or "{}")
        if not isinstance(result, dict):
            result = {"ok": False, "failures": ["handoff verifier returned non-object JSON"]}
    except subprocess.TimeoutExpired as exc:
        result = {
            "ok": False,
            "manifest": _display_path(HANDOFF_BUNDLE_MANIFEST),
            "checked_files": 0,
            "expected_files": 0,
            "share_ok": False,
            "failures": ["handoff verification timed out"],
            "stdout": str(exc.stdout or "").strip(),
            "stderr": str(exc.stderr or "").strip(),
        }
    except json.JSONDecodeError:
        result = {
            "ok": False,
            "manifest": _display_path(HANDOFF_BUNDLE_MANIFEST),
            "checked_files": 0,
            "expected_files": 0,
            "share_ok": False,
            "failures": ["handoff verifier returned invalid JSON"],
        }
    else:
        result["exit_code"] = completed.returncode
        if completed.stderr.strip():
            result["stderr"] = completed.stderr.strip()
    payload["handoff_bundle"] = _handoff_bundle_payload()
    payload["handoff_bundle_verify"] = {
        "checked_at": _utc_now(),
        **result,
    }
    return payload


def _run_workspace_command(command: list[str], label: str, timeout: int = 90) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        command,
        cwd=WORKSPACE_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if completed.returncode != 0:
        output = "\n".join(part.strip() for part in (completed.stdout, completed.stderr) if part.strip())
        raise HTTPException(
            status_code=500,
            detail=f"{label} failed with exit code {completed.returncode}: {output[-1600:]}",
        )
    return completed


def _process_output_tail(stdout: str = "", stderr: str = "", limit: int = 2400) -> str:
    output = "\n".join(part.strip() for part in (stdout, stderr) if part and part.strip())
    return output[-limit:]


def _regenerate_project_status_from_current_plan() -> None:
    if not PROJECT_STATUS_GENERATOR.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Project status generator not found: {_display_path(PROJECT_STATUS_GENERATOR)}",
        )
    _run_workspace_command(["python3", str(PROJECT_STATUS_GENERATOR)], "Project status generation")


def _write_local_configs(inp: LocalConfigWriteInput) -> dict[str, Any]:
    if not RUN_PLAN_PREPARE_SCRIPT.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Local config prepare script not found: {_display_path(RUN_PLAN_PREPARE_SCRIPT)}",
        )
    command = [str(RUN_PLAN_PREPARE_SCRIPT), "--write-local-configs", "--json"]
    pricing_status = _pricing_payload()
    pricing_file = (
        PRICING_LOCAL_FILE
        if inp.use_local_pricing and PRICING_LOCAL_FILE.exists() and pricing_status.get("usable_for_runs")
        else None
    )
    if pricing_file:
        command.extend(["--pricing", _display_path(pricing_file)])
    if inp.force:
        command.append("--force")
    completed = _run_workspace_command(command, "Local experiment config generation")
    plan, _ = _read_optional_json(RUN_PLAN_ARTIFACT)
    local_configs = plan.get("local_configs", {}) if isinstance(plan.get("local_configs"), dict) else {}
    config_writes = local_configs.get("config_writes", []) if isinstance(local_configs.get("config_writes"), list) else []
    _regenerate_project_status_from_current_plan()
    payload = _project_status_payload()
    written_count = sum(1 for item in config_writes if isinstance(item, dict) and item.get("written"))
    skipped_count = sum(1 for item in config_writes if isinstance(item, dict) and item.get("skipped"))
    payload["local_config_write"] = {
        "ok": True,
        "generated_at": _utc_now(),
        "force": inp.force,
        "use_local_pricing": inp.use_local_pricing,
        "pricing_file": _display_path(pricing_file) if pricing_file else "",
        "pricing_attached": bool(pricing_file),
        "pricing_skipped_reason": "" if pricing_file or not inp.use_local_pricing else str(pricing_status.get("review_reason") or "pricing unavailable"),
        "written_count": written_count,
        "skipped_count": skipped_count,
        "config_writes": config_writes,
        "stdout": completed.stdout.strip(),
    }
    return payload


def _init_pricing(inp: PricingInitInput) -> dict[str, Any]:
    if not PRICING_EXAMPLE_FILE.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Pricing template not found: {_display_path(PRICING_EXAMPLE_FILE)}",
        )
    written = False
    skipped = False
    reason = ""
    if PRICING_LOCAL_FILE.exists() and not inp.force:
        skipped = True
        reason = "already exists; local prices were not overwritten"
    else:
        PRICING_LOCAL_FILE.parent.mkdir(parents=True, exist_ok=True)
        pricing = _read_json(PRICING_EXAMPLE_FILE)
        pricing["notes"] = "Local pricing file initialized from the example template. Replace example prices with current provider pricing before using it for decisions."
        PRICING_LOCAL_FILE.write_text(json.dumps(pricing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written = True
    payload = _project_status_payload()
    payload["pricing_init"] = {
        "ok": True,
        "initialized_at": _utc_now(),
        "force": inp.force,
        "written": written,
        "skipped": skipped,
        "reason": reason,
        "local_file": _display_path(PRICING_LOCAL_FILE),
        "example_file": _display_path(PRICING_EXAMPLE_FILE),
        "note": "Replace example prices with current provider pricing before using cost estimates for decisions.",
    }
    payload["pricing"] = _pricing_payload()
    return payload


def _install_baseline_strategy() -> dict[str, Any]:
    if not STRATEGY_INSTALL_SCRIPT.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Strategy install script not found: {_display_path(STRATEGY_INSTALL_SCRIPT)}",
        )
    if not BASELINE_STRATEGY_PACK.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Baseline strategy pack not found: {_display_path(BASELINE_STRATEGY_PACK)}",
        )
    completed = _run_workspace_command(
        [str(STRATEGY_INSTALL_SCRIPT), _display_path(BASELINE_STRATEGY_PACK)],
        "Baseline strategy installation",
    )
    payload = _project_status_payload()
    payload["strategy_install"] = {
        "ok": True,
        "installed_at": _utc_now(),
        "source_file": _display_path(BASELINE_STRATEGY_PACK),
        "target_file": _display_path(STATUS_STRATEGY),
        "stdout": completed.stdout.strip(),
        "active_strategy": _strategy_status(),
    }
    return payload


def _baseline_preflight_payload() -> dict[str, Any]:
    if not BASELINE_PREFLIGHT_SCRIPT.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Baseline preflight script not found: {_display_path(BASELINE_PREFLIGHT_SCRIPT)}",
        )

    config = _display_path(BASELINE_PREFLIGHT_CONFIG)
    payload = _project_status_payload()
    try:
        completed = subprocess.run(
            [str(BASELINE_PREFLIGHT_SCRIPT), config],
            cwd=WORKSPACE_ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=180,
        )
        payload["baseline_preflight"] = {
            "ok": completed.returncode == 0,
            "exit_code": completed.returncode,
            "checked_at": _utc_now(),
            "config": config,
            "config_exists": BASELINE_PREFLIGHT_CONFIG.exists(),
            "timed_out": False,
            "stdout": completed.stdout.strip(),
            "stderr": completed.stderr.strip(),
            "output_tail": _process_output_tail(completed.stdout, completed.stderr),
        }
    except subprocess.TimeoutExpired as exc:
        stdout = str(exc.stdout or "")
        stderr = str(exc.stderr or "")
        payload["baseline_preflight"] = {
            "ok": False,
            "exit_code": None,
            "checked_at": _utc_now(),
            "config": config,
            "config_exists": BASELINE_PREFLIGHT_CONFIG.exists(),
            "timed_out": True,
            "stdout": stdout.strip(),
            "stderr": stderr.strip(),
            "output_tail": _process_output_tail(stdout, stderr),
        }
    return payload


def _result_gate_check_payload(kind: str, script: Path) -> dict[str, Any]:
    if not script.exists():
        raise HTTPException(
            status_code=500,
            detail=f"{kind.title()} result gate script not found: {_display_path(script)}",
        )

    payload = _project_status_payload()
    try:
        completed = subprocess.run(
            [str(script)],
            cwd=WORKSPACE_ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=90,
        )
        payload["result_gate_check"] = {
            "kind": kind,
            "ok": completed.returncode == 0,
            "exit_code": completed.returncode,
            "checked_at": _utc_now(),
            "timed_out": False,
            "stdout": completed.stdout.strip(),
            "stderr": completed.stderr.strip(),
            "output_tail": _process_output_tail(completed.stdout, completed.stderr),
        }
    except subprocess.TimeoutExpired as exc:
        stdout = str(exc.stdout or "")
        stderr = str(exc.stderr or "")
        payload["result_gate_check"] = {
            "kind": kind,
            "ok": False,
            "exit_code": None,
            "checked_at": _utc_now(),
            "timed_out": True,
            "stdout": stdout.strip(),
            "stderr": stderr.strip(),
            "output_tail": _process_output_tail(stdout, stderr),
        }
    return payload


def _provider_status(settings: dict[str, Any]) -> dict[str, Any]:
    provider = _select_default_provider(settings)
    provider_type = str(provider.get("provider_type", ""))
    key_status = _provider_key_status(provider)
    providers = [item for item in settings.get("providers", []) if isinstance(item, dict)]
    return {
        "default_provider": str(settings.get("default_provider", "") or provider.get("name", "")),
        "provider_count": len(providers),
        "runtime_provider": {
            "name": str(provider.get("name", "")),
            "provider_type": provider_type,
            "default_model": _default_model(provider),
            "key_status": key_status,
            "is_smoke": provider_type == "smoke_local",
        },
        "placeholder_provider_names": [
            str(item.get("name", ""))
            for item in providers
            if _provider_key_status(item) == "placeholder"
        ],
    }


def _strategy_status() -> dict[str, Any]:
    strategy, error = _read_optional_json(STATUS_STRATEGY)
    return {
        "file": _display_path(STATUS_STRATEGY),
        "exists": STATUS_STRATEGY.exists(),
        "error": error,
        "strategy_id": str(strategy.get("strategy_id", "")),
        "strategy_version": str(strategy.get("strategy_version", "")),
        "prompt_version": str(strategy.get("prompt_version", "")),
        "memory_mode": str(strategy.get("memory_mode", "")),
    }


def _batch_status() -> dict[str, Any]:
    batch, error = _read_optional_json(STATUS_LATEST_BATCH)
    summary = batch.get("summary", {}) if isinstance(batch.get("summary"), dict) else {}
    guard = batch.get("budget_guard", {}) if isinstance(batch.get("budget_guard"), dict) else {}
    experiment = batch.get("experiment", {}) if isinstance(batch.get("experiment"), dict) else {}
    return {
        "file": _display_path(STATUS_LATEST_BATCH),
        "exists": STATUS_LATEST_BATCH.exists(),
        "error": error,
        "run_id": str(batch.get("run_id", "")),
        "status": str(batch.get("status", "")),
        "run_mode": str(batch.get("run_mode", "")),
        "experiment_id": str(experiment.get("experiment_id", "")),
        "requested_games": _as_int(batch.get("requested_games")),
        "completed": _as_int(summary.get("completed")),
        "failed": _as_int(summary.get("failed")),
        "timeouts": _as_int(summary.get("timeouts")),
        "total_llm_tokens": _as_int(guard.get("total_llm_tokens")),
        "max_total_llm_tokens": _as_int(guard.get("max_total_llm_tokens")),
        "estimated_cost_usd": guard.get("estimated_cost_usd"),
        "max_estimated_cost_usd": _as_float(guard.get("max_estimated_cost_usd")),
        "updated_at": str(batch.get("updated_at", "")),
        "completed_at": str(batch.get("completed_at", "")),
    }


def _report_status() -> dict[str, Any]:
    report, error = _read_optional_json(STATUS_REPORT)
    readiness = report.get("readiness", {}) if isinstance(report.get("readiness"), dict) else {}
    experiment = report.get("experiment", {}) if isinstance(report.get("experiment"), dict) else {}
    batch_run = report.get("batch_run", {}) if isinstance(report.get("batch_run"), dict) else {}
    return {
        "file": _display_path(STATUS_REPORT),
        "exists": STATUS_REPORT.exists(),
        "error": error,
        "experiment_id": str(experiment.get("experiment_id", "")),
        "batch_run_id": str(batch_run.get("run_id", "")),
        "status": str(readiness.get("status", "")),
        "decision": str(readiness.get("decision", "")),
        "completed_game_count": _as_int(readiness.get("completed_game_count"), _as_int(report.get("completed_game_count"))),
        "required_completed_games": _as_int(readiness.get("required_completed_games"), 10),
        "comparison_eligible_games": _as_int(readiness.get("comparison_eligible_games")),
        "high_priority_review_games": _as_int(readiness.get("high_priority_review_games")),
    }


def _index_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": str(run.get("run_id", "")),
        "readiness_status": str(run.get("readiness_status", "")),
        "completed_game_count": _as_int(run.get("completed_game_count")),
        "comparison_eligible_games": _as_int(run.get("comparison_eligible_games")),
        "high_priority_review_games": _as_int(run.get("high_priority_review_games")),
        "archive_dir": str(run.get("archive_dir", "")),
    }


def _report_index_status() -> dict[str, Any]:
    index, error = _read_optional_json(STATUS_REPORT_INDEX)
    runs = index.get("runs", []) if isinstance(index.get("runs"), list) else []
    canary_runs = [run for run in runs if isinstance(run, dict) and run.get("experiment_id") == "mainline_9p_hunter_canary_v1"]
    baseline_runs = [run for run in runs if isinstance(run, dict) and run.get("experiment_id") == "mainline_9p_hunter_baseline_v1"]
    return {
        "file": _display_path(STATUS_REPORT_INDEX),
        "exists": STATUS_REPORT_INDEX.exists(),
        "error": error,
        "run_count": _as_int(index.get("run_count"), len(runs)),
        "ready_run_count": _as_int(index.get("ready_run_count")),
        "canary_run_count": len(canary_runs),
        "baseline_run_count": len(baseline_runs),
        "latest_canary": _index_run(canary_runs[0]) if canary_runs else {},
        "latest_baseline": _index_run(baseline_runs[0]) if baseline_runs else {},
    }


def _status_gates(provider: dict[str, Any], report: dict[str, Any], index: dict[str, Any], batch: dict[str, Any]) -> dict[str, Any]:
    runtime = provider.get("runtime_provider", {}) if isinstance(provider.get("runtime_provider"), dict) else {}
    provider_real = runtime.get("provider_type") != "smoke_local" and runtime.get("key_status") == "configured"
    canary_done = _as_int((index.get("latest_canary") or {}).get("completed_game_count")) >= 1 if isinstance(index.get("latest_canary"), dict) else False
    baseline_done = _as_int((index.get("latest_baseline") or {}).get("completed_game_count")) >= 10 if isinstance(index.get("latest_baseline"), dict) else False
    latest_batch_active = batch.get("status") in {"running", "evaluating", "archiving"}
    return {
        "backend_running": True,
        "real_provider_ready": provider_real,
        "canary_collected": canary_done,
        "baseline_collected": baseline_done,
        "latest_batch_active": latest_batch_active,
        "latest_report_ready_for_comparison": report.get("status") == "ready_for_comparison",
        "has_archived_runs": _as_int(index.get("run_count")) > 0,
    }


def _status_next_actions(provider: dict[str, Any], gates: dict[str, Any]) -> list[str]:
    runtime = provider.get("runtime_provider", {}) if isinstance(provider.get("runtime_provider"), dict) else {}
    actions: list[str] = []
    if not gates["real_provider_ready"]:
        if runtime.get("provider_type") == "smoke_local":
            actions.append("Configure a real default provider with ./scripts/configure-mainline-provider.sh; Smoke Local is only for plumbing.")
        elif runtime.get("key_status") in {"missing", "placeholder"}:
            actions.append("Set a real API key for the default provider, then rerun ./scripts/test-mainline-provider.sh.")
        else:
            actions.append("Review the default provider configuration before collecting real baseline data.")
    if gates["real_provider_ready"] and not gates["canary_collected"]:
        actions.append("Run the one-game real canary: ./scripts/run-mainline-canary.sh.")
    if gates["canary_collected"] and not gates["baseline_collected"]:
        actions.append("Run ./scripts/check-real-canary-result.sh; if it passes, run the 10-game baseline with configs/experiments/mainline_9p_hunter_baseline.local.json.")
    if gates["baseline_collected"] and not gates["latest_report_ready_for_comparison"]:
        actions.append("Run ./scripts/check-real-baseline-result.sh, then review quality flags or collect enough comparison-eligible games before model/strategy decisions.")
    if gates["baseline_collected"] and gates["latest_report_ready_for_comparison"]:
        actions.append("Run ./scripts/check-real-baseline-result.sh before generating a candidate experiment and comparing it against the baseline.")
    return actions


def _operator_status_payload() -> dict[str, Any]:
    settings, settings_error = _read_optional_json(STATUS_SETTINGS)
    provider = _provider_status(settings)
    strategy = _strategy_status()
    batch = _batch_status()
    report = _report_status()
    report_index = _report_index_status()
    gates = _status_gates(provider, report, report_index, batch)
    warnings: list[str] = []
    if report.get("status") == "smoke_only":
        warnings.append("latest mainline report is smoke-only; do not use it as model or strategy quality evidence")
    return {
        "generated_at": _utc_now(),
        "settings": {"file": _display_path(STATUS_SETTINGS), "exists": STATUS_SETTINGS.exists(), "error": settings_error},
        "provider": provider,
        "strategy": strategy,
        "latest_batch": batch,
        "report": report,
        "report_index": report_index,
        "gates": gates,
        "warnings": warnings,
        "next_actions": _status_next_actions(provider, gates),
        "ready_for_real_baseline_preflight": bool(gates["backend_running"] and gates["real_provider_ready"]),
    }


@router.get("/sources")
async def list_review_sources():
    sources = [_source_payload(source_id, source) for source_id, source in REVIEW_SOURCES.items()]
    default_source = next((source["source_id"] for source in sources if source["available"]), "mainline")
    return {"sources": sources, "default_source": default_source}


@router.get("/decision")
async def get_experiment_decision():
    return _decision_payload()


@router.get("/decision-history")
async def get_experiment_decision_history():
    return _decision_history_payload()


@router.get("/project-status")
async def get_project_status():
    return _project_status_payload()


@router.post("/project-status/refresh")
async def refresh_project_status():
    return _refresh_project_status()


@router.post("/handoff/generate")
async def generate_handoff_bundle():
    return _generate_handoff_bundle()


@router.post("/handoff/verify")
async def verify_handoff_bundle():
    return _verify_handoff_bundle()


@router.post("/local-configs/write")
async def write_local_configs(inp: LocalConfigWriteInput | None = None):
    return _write_local_configs(inp or LocalConfigWriteInput())


@router.post("/pricing/init")
async def init_pricing(inp: PricingInitInput | None = None):
    return _init_pricing(inp or PricingInitInput())


@router.post("/strategy/install-baseline")
async def install_baseline_strategy():
    return _install_baseline_strategy()


@router.post("/baseline-preflight")
async def run_baseline_preflight():
    return _baseline_preflight_payload()


@router.post("/result-gates/canary/check")
async def check_canary_result_gate():
    return _result_gate_check_payload("canary", CANARY_RESULT_GATE_SCRIPT)


@router.post("/result-gates/baseline/check")
async def check_baseline_result_gate():
    return _result_gate_check_payload("baseline", BASELINE_RESULT_GATE_SCRIPT)


@router.get("/operator-status")
async def get_operator_status():
    return _operator_status_payload()


@router.get("/annotations")
async def list_review_annotations(source_id: str | None = None):
    if source_id:
        _validate_source(source_id)
    store = _load_annotation_store()
    annotations = [item for item in store["annotations"] if isinstance(item, dict)]
    if source_id:
        annotations = [item for item in annotations if item.get("source_id") == source_id]
    return {
        "schema_version": ANNOTATION_SCHEMA_VERSION,
        "annotations": sorted(annotations, key=lambda item: (str(item.get("source_id") or ""), str(item.get("game_id") or ""))),
    }


@router.put("/annotations/{source_id}/{game_id}")
async def save_review_annotation(source_id: str, game_id: str, annotation: ReviewAnnotationInput):
    _validate_source(source_id)
    if not game_id.strip():
        raise HTTPException(status_code=422, detail="game_id is required")

    store = _load_annotation_store()
    annotations = _annotation_map(store)
    key = _annotation_key(source_id, game_id)
    existing = annotations.get(key)
    next_annotation = _clean_annotation(
        source_id,
        game_id,
        annotation,
        created_at=str(existing.get("created_at") or "") if existing else None,
    )
    annotations[key] = next_annotation
    store = {"schema_version": ANNOTATION_SCHEMA_VERSION, "annotations": list(annotations.values())}
    _save_annotation_store(store)
    return next_annotation


@router.delete("/annotations/{source_id}/{game_id}")
async def delete_review_annotation(source_id: str, game_id: str):
    _validate_source(source_id)
    store = _load_annotation_store()
    annotations = _annotation_map(store)
    annotations.pop(_annotation_key(source_id, game_id), None)
    store = {"schema_version": ANNOTATION_SCHEMA_VERSION, "annotations": list(annotations.values())}
    _save_annotation_store(store)
    return {"ok": True}


@router.get("/{source_id}")
async def get_review_dashboard(source_id: str):
    source = REVIEW_SOURCES.get(source_id)
    if not source:
        raise HTTPException(status_code=404, detail=f"Unknown review source: {source_id}")

    dashboard = source["dashboard"]
    if not isinstance(dashboard, Path):
        raise HTTPException(status_code=500, detail=f"Invalid dashboard path for source: {source_id}")

    data = _read_json(dashboard)
    data["source_meta"] = _source_payload(source_id, source)
    return data
