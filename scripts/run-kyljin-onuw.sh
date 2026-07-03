#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/repos/KylJin-Werewolf"

ENV_NAME="${1:-werewolf_easy}"
SAVE_PATH="${2:-./logs}"
exec .venv/bin/python main.py --env "$ENV_NAME" --num_runs 1 --num_repeats 1 --random --cli --save_path "$SAVE_PATH"
