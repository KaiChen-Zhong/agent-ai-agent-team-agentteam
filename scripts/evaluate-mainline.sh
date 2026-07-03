#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

NORMALIZE_ARGS=()
EVAL_INDEX="artifacts/normalized_logs/index.json"
EVAL_OUTPUT="artifacts/evaluation_report"
for ((i = 1; i <= $#; i++)); do
  arg="${!i}"
  if [[ "$arg" == "--batch-run" ]]; then
    next_index=$((i + 1))
    if (( next_index <= $# )); then
      NORMALIZE_ARGS+=("--batch-run" "${!next_index}")
      NORMALIZE_ARGS+=("--only-batch-run")
    fi
  elif [[ "$arg" == --batch-run=* ]]; then
    NORMALIZE_ARGS+=("--batch-run" "${arg#--batch-run=}")
    NORMALIZE_ARGS+=("--only-batch-run")
  elif [[ "$arg" == "--pricing" ]]; then
    next_index=$((i + 1))
    if (( next_index <= $# )); then
      NORMALIZE_ARGS+=("--pricing" "${!next_index}")
    fi
  elif [[ "$arg" == --pricing=* ]]; then
    NORMALIZE_ARGS+=("--pricing" "${arg#--pricing=}")
  elif [[ "$arg" == "--index" ]]; then
    next_index=$((i + 1))
    if (( next_index <= $# )); then
      EVAL_INDEX="${!next_index}"
    fi
  elif [[ "$arg" == --index=* ]]; then
    EVAL_INDEX="${arg#--index=}"
  elif [[ "$arg" == "--output" ]]; then
    next_index=$((i + 1))
    if (( next_index <= $# )); then
      EVAL_OUTPUT="${!next_index}"
    fi
  elif [[ "$arg" == --output=* ]]; then
    EVAL_OUTPUT="${arg#--output=}"
  fi
done

if (( ${#NORMALIZE_ARGS[@]} > 0 )); then
  ./scripts/normalize-mainline-logs.sh "${NORMALIZE_ARGS[@]}"
else
  ./scripts/normalize-mainline-logs.sh
fi
python3 tools/generate_evaluation_report.py "$@"
exec ./scripts/generate-review-dashboard.sh --index "$EVAL_INDEX" --report "$EVAL_OUTPUT/report.json"
