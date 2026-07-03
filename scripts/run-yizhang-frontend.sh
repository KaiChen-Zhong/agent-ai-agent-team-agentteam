#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/repos/yizhang-werewolf-ai/frontend"

exec npm run dev -- --host 127.0.0.1 --port "${PORT:-5173}"
