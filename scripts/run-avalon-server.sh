#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/repos/Avalon-LLM"

TASK="${1:-avalon-dev-naive}"
WORKERS="${2:-3}"
exec .venv/bin/python -m src.start_task -a --start "$TASK" "$WORKERS"
