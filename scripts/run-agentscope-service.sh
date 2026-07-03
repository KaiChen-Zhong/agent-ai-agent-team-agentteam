#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/repos/agentscope/examples/agent_service"

exec ../../.venv/bin/python main.py
