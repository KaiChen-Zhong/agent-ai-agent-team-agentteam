#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

./scripts/prepare-real-mainline-run.sh >/dev/null

exec python3 tools/generate_project_status_report.py "$@"
