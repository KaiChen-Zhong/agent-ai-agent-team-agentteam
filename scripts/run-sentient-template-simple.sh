#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/repos/werewolf-template/src/werewolf_agents/simple_sample"

exec ../../../.venv/bin/python runner.py
