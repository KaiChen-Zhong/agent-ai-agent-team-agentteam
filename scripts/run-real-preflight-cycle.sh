#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BACKEND_PORT="${BACKEND_PORT:-8000}"
BASE_URL="${BASE_URL:-http://127.0.0.1:${BACKEND_PORT}/api}"
API_KEY_ENV="${API_KEY_ENV:-MAINLINE_API_KEY}"
PROVIDER_NAME="${PROVIDER_NAME:-OpenAI Compatible}"
PROVIDER_TYPE="${PROVIDER_TYPE:-openai_compatible}"
PROVIDER_BASE_URL="${PROVIDER_BASE_URL:-https://api.openai.com/v1}"
PROVIDER_MODELS="${PROVIDER_MODELS:-gpt-4.1-mini}"
MODEL="${MODEL:-${PROVIDER_MODELS%%,*}}"
PRICING_FILE="${PRICING_FILE:-}"
CANARY_COST_USD="${CANARY_COST_USD:-}"
BASELINE_COST_USD="${BASELINE_COST_USD:-}"
FORCE_LOCAL_CONFIGS="${FORCE_LOCAL_CONFIGS:-0}"
STARTED_BACKEND_PID=""
SETTINGS_FILE="repos/yizhang-werewolf-ai/backend/data/settings.json"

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

current_real_provider() {
  python3 - "$SETTINGS_FILE" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
if not path.exists():
    raise SystemExit(1)
data = json.loads(path.read_text(encoding="utf-8"))
providers = [item for item in data.get("providers", []) if isinstance(item, dict)]
default_name = str(data.get("default_provider") or "")
provider = next((item for item in providers if item.get("name") == default_name), None)
if not provider:
    raise SystemExit(1)
key = str(provider.get("api_key") or "").strip()
upper = key.upper()
key_status = "configured"
if provider.get("provider_type") == "smoke_local":
    key_status = "smoke"
elif not key:
    key_status = "missing"
elif any(marker in upper for marker in ("YOUR_", "REPLACE_", "PLACEHOLDER", "CHANGEME", "CHANGE_ME", "TODO")):
    key_status = "placeholder"
models = [str(item) for item in provider.get("models", []) if item]
if key_status != "configured" or not models:
    raise SystemExit(1)
print("\t".join([
    str(provider.get("name") or ""),
    str(provider.get("provider_type") or ""),
    str(provider.get("base_url") or ""),
    models[0],
]))
PY
}

cleanup() {
  if [[ -n "$STARTED_BACKEND_PID" ]] && kill -0 "$STARTED_BACKEND_PID" 2>/dev/null; then
    kill "$STARTED_BACKEND_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

if [[ -n "${!API_KEY_ENV:-}" ]]; then
  echo "Configuring real provider from \$$API_KEY_ENV"
  ./scripts/configure-mainline-provider.sh \
    --name "$PROVIDER_NAME" \
    --provider-type "$PROVIDER_TYPE" \
    --base-url "$PROVIDER_BASE_URL" \
    --models "$PROVIDER_MODELS" \
    --api-key-env "$API_KEY_ENV" \
    --set-default
elif provider_row="$(current_real_provider)"; then
  IFS=$'\t' read -r PROVIDER_NAME PROVIDER_TYPE PROVIDER_BASE_URL MODEL <<< "$provider_row"
  echo "Using existing configured default provider: $PROVIDER_NAME / $MODEL"
else
  cat <<EOF
Real preflight cannot run yet: no configured real default provider and \$$API_KEY_ENV is not set.

Set a key and rerun, for example:
  export $API_KEY_ENV="replace-with-your-real-key"
  ./scripts/run-real-preflight-cycle.sh

Optional overrides:
  PROVIDER_NAME="OpenAI Compatible"
  PROVIDER_TYPE="openai_compatible"
  PROVIDER_BASE_URL="https://api.openai.com/v1"
  PROVIDER_MODELS="gpt-4.1-mini"
EOF
  exit 2
fi

if backend_healthy; then
  echo "Using existing backend at $BASE_URL"
else
  echo "Starting backend at $BASE_URL"
  PORT="$BACKEND_PORT" ./scripts/run-yizhang-backend.sh &
  STARTED_BACKEND_PID="$!"
  wait_for_backend
fi

echo "Installing baseline strategy"
./scripts/install-mainline-strategy.sh configs/agent_strategy.baseline.v1.json

prepare_args=(
  --write-local-configs
  --provider "$PROVIDER_NAME"
  --provider-type "$PROVIDER_TYPE"
  --model "$MODEL"
)
if [[ -n "$PRICING_FILE" ]]; then
  prepare_args+=(--pricing "$PRICING_FILE")
fi
if [[ -n "$CANARY_COST_USD" ]]; then
  prepare_args+=(--canary-cost-usd "$CANARY_COST_USD")
fi
if [[ -n "$BASELINE_COST_USD" ]]; then
  prepare_args+=(--baseline-cost-usd "$BASELINE_COST_USD")
fi
if [[ "$FORCE_LOCAL_CONFIGS" == "1" ]]; then
  prepare_args+=(--force)
fi

echo "Writing provider-pinned local canary/baseline configs"
./scripts/prepare-real-mainline-run.sh "${prepare_args[@]}"

echo "Testing provider"
./scripts/test-mainline-provider.sh --base-url "$BASE_URL" --provider "$PROVIDER_NAME" --model "$MODEL"

echo "Running baseline dry-run preflight"
./scripts/check-mainline-baseline-ready.sh configs/experiments/mainline_9p_hunter_baseline.local.json

echo "Refreshing project status"
./scripts/generate-project-status.sh

echo "Real preflight cycle passed"
echo "- provider: $PROVIDER_NAME / $MODEL"
echo "- canary config: configs/experiments/mainline_9p_hunter_canary.local.json"
echo "- baseline config: configs/experiments/mainline_9p_hunter_baseline.local.json"
echo "- next: ./scripts/run-mainline-canary.sh configs/experiments/mainline_9p_hunter_canary.local.json"
