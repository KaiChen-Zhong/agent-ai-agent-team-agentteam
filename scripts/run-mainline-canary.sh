#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

CONFIG="configs/experiments/mainline_9p_hunter_canary.local.json"
if [[ ! -f "$CONFIG" ]]; then
  CONFIG="configs/experiments/mainline_9p_hunter_canary.example.json"
fi

if [[ $# -gt 0 && "${1:0:2}" != "--" ]]; then
  CONFIG="$1"
  shift
fi

exec ./scripts/run-mainline-batch.sh --config "$CONFIG" "$@"
