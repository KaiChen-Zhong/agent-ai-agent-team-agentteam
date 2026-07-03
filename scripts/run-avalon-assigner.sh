#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/repos/Avalon-LLM"

CONFIG="${1:-./configs/assignments/test_avalon.yaml}"
exec .venv/bin/python -m src.assigner --config "$CONFIG"
