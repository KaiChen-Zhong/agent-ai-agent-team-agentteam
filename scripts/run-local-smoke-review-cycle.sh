#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BACKEND_PORT="${BACKEND_PORT:-8000}"
BASE_URL="${BASE_URL:-http://127.0.0.1:${BACKEND_PORT}/api}"
CONFIG="${1:-configs/experiments/mainline_6p_smoke.example.json}"
SETTINGS_FILE="repos/yizhang-werewolf-ai/backend/data/settings.json"
STARTED_BACKEND_PID=""
ORIGINAL_DEFAULT_PROVIDER="$(
  python3 - "$SETTINGS_FILE" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
if path.exists():
    data = json.loads(path.read_text(encoding="utf-8"))
    print(str(data.get("default_provider") or ""))
PY
)"

backend_healthy() {
  python3 - "$BASE_URL" <<'PY'
import sys
import urllib.request

try:
    with urllib.request.urlopen(sys.argv[1].rstrip("/") + "/health", timeout=2) as response:
        raise SystemExit(0 if response.status == 200 else 1)
except Exception:
    raise SystemExit(1)
PY
}

wait_for_backend() {
  python3 - "$BASE_URL" <<'PY'
import sys
import time
import urllib.request

url = sys.argv[1].rstrip("/") + "/health"
deadline = time.monotonic() + 60
last_error = ""
while time.monotonic() < deadline:
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            if response.status == 200:
                raise SystemExit(0)
    except Exception as exc:  # noqa: BLE001 - shell helper reports the last connection error.
        last_error = str(exc)
    time.sleep(1)
print(f"Backend did not become healthy at {url}: {last_error}", file=sys.stderr)
raise SystemExit(1)
PY
}

restore_default_provider() {
  if [[ -z "$ORIGINAL_DEFAULT_PROVIDER" ]]; then
    return
  fi
  python3 - "$SETTINGS_FILE" "$ORIGINAL_DEFAULT_PROVIDER" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
provider = sys.argv[2]
data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
data["default_provider"] = provider
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"Restored default provider to {provider}")
PY
}

cleanup() {
  restore_default_provider || true
  if [[ -n "$STARTED_BACKEND_PID" ]] && kill -0 "$STARTED_BACKEND_PID" 2>/dev/null; then
    kill "$STARTED_BACKEND_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

if backend_healthy; then
  echo "Using existing backend at $BASE_URL"
else
  echo "Starting backend at $BASE_URL"
  PORT="$BACKEND_PORT" ./scripts/run-yizhang-backend.sh &
  STARTED_BACKEND_PID="$!"
  wait_for_backend
fi

echo "Installing Smoke Local provider and baseline strategy"
SET_DEFAULT=1 ./scripts/install-smoke-provider.sh
./scripts/install-mainline-strategy.sh configs/agent_strategy.baseline.v1.json

echo "Running smoke batch: $CONFIG"
./scripts/run-mainline-batch.sh --config "$CONFIG" --base-url "$BASE_URL"

echo "Refreshing project status and handoff bundle"
./scripts/generate-project-status.sh
./scripts/generate-handoff-bundle.sh
./scripts/verify-handoff-bundle.sh artifacts/handoff/latest

python3 - <<'PY'
import json
from pathlib import Path

batch = json.loads(Path("artifacts/batch_runs/latest.json").read_text(encoding="utf-8"))
report = json.loads(Path("artifacts/evaluation_report/report.json").read_text(encoding="utf-8"))
handoff = json.loads(Path("artifacts/handoff/latest/manifest.json").read_text(encoding="utf-8"))
summary = batch.get("summary", {})
handoff_file_count = len(handoff.get("copied_files", [])) + len(handoff.get("generated_files", []))

print("Local smoke review cycle complete")
print(f"- batch: {batch.get('run_id')} status={batch.get('status')} completed={summary.get('completed')}/{batch.get('requested_games')}")
print(f"- report: readiness={report.get('readiness', {}).get('status') or report.get('status')} games={report.get('game_count')}")
print(f"- handoff: share_ok={handoff.get('share_check', {}).get('ok')} files={handoff_file_count}")
print("- note: smoke output validates plumbing only; do not use it as model-quality evidence")
PY
