#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/repos/wolfcha"

exec pnpm dev -H 127.0.0.1 -p "${PORT:-3000}"
