#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BACKEND_PORT="${BACKEND_PORT:-8000}"
BASE_URL="${BASE_URL:-http://127.0.0.1:${BACKEND_PORT}/api}"
CONFIG="${1:-configs/experiments/mainline_9p_hunter_canary.local.json}"
STARTED_BACKEND_PID=""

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

cleanup() {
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

echo "Running real preflight cycle"
./scripts/run-real-preflight-cycle.sh

echo "Running real canary: $CONFIG"
./scripts/run-mainline-canary.sh "$CONFIG"

echo "Checking real canary result"
set +e
./scripts/check-real-canary-result.sh
CANARY_GATE_EXIT=$?
set -e

echo "Refreshing project status and handoff bundle"
./scripts/generate-project-status.sh
./scripts/generate-handoff-bundle.sh
./scripts/verify-handoff-bundle.sh artifacts/handoff/latest

if [[ "$CANARY_GATE_EXIT" -ne 0 ]]; then
  echo "Real canary cycle finished, but canary gate failed with exit $CANARY_GATE_EXIT."
  exit "$CANARY_GATE_EXIT"
fi

python3 - <<'PY'
import json
from pathlib import Path

batch = json.loads(Path("artifacts/batch_runs/latest.json").read_text(encoding="utf-8"))
summary = batch.get("summary", {})
print("Real canary cycle passed")
print(f"- batch: {batch.get('run_id')} status={batch.get('status')} completed={summary.get('completed')}/{batch.get('requested_games')}")
print("- next: ./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_baseline.local.json")
PY
