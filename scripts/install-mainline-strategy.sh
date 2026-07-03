#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

SOURCE="${1:-configs/agent_strategy.baseline.v1.json}"
TARGET="repos/yizhang-werewolf-ai/backend/data/strategy_pack.json"

python3 -m json.tool "$SOURCE" >/dev/null
mkdir -p "$(dirname "$TARGET")"
cp "$SOURCE" "$TARGET"

echo "Installed strategy pack: $SOURCE -> $TARGET"
