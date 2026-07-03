#!/usr/bin/env bash
set -uo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

CONFIG="${1:-configs/experiments/mainline_9p_hunter_baseline.local.json}"
if [[ ! -f "$CONFIG" ]]; then
  CONFIG="configs/experiments/mainline_9p_hunter_baseline.example.json"
fi

status=0

echo "== Local deployment check =="
if ! ./scripts/check-health.sh; then
  status=1
fi

echo
echo "== Backend baseline preflight =="
if ! ./scripts/run-mainline-batch.sh --config "$CONFIG" --dry-run; then
  status=1
fi

echo
if [[ "$status" -eq 0 ]]; then
  echo "Mainline baseline is ready to collect samples with: ./scripts/run-mainline-batch.sh --config $CONFIG"
else
  echo "Mainline baseline is not ready. Fix the runtime default provider, provider connectivity, or backend status, then rerun this check."
fi

exit "$status"
