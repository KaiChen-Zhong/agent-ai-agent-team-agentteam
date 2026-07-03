#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/repos/kano-aiwolf-nlp-server"

CONFIG="${1:-./default_en_5.yml}"
exec ./aiwolf-nlp-server-darwin-arm64 -c "$CONFIG"
