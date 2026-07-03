#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

ONUW_INDEX="artifacts/normalized_onuw_logs/index.json"
ONUW_REPORT_DIR="artifacts/onuw_evaluation_report"
ONUW_DASHBOARD_DIR="artifacts/onuw_review_dashboard"

./scripts/normalize-onuw-logs.sh "$@"
python3 tools/generate_evaluation_report.py --index "$ONUW_INDEX" --output "$ONUW_REPORT_DIR"
exec ./scripts/generate-review-dashboard.sh --index "$ONUW_INDEX" --report "$ONUW_REPORT_DIR/report.json" --output "$ONUW_DASHBOARD_DIR"
