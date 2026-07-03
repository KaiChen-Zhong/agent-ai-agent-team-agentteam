#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

SETTINGS_FILE="repos/yizhang-werewolf-ai/backend/data/settings.json"
PROVIDER_NAME="${PROVIDER_NAME:-Smoke Local}"
MODEL_NAME="${MODEL_NAME:-smoke-local-v1}"
SET_DEFAULT="${SET_DEFAULT:-1}"

python3 - "$SETTINGS_FILE" "$PROVIDER_NAME" "$MODEL_NAME" "$SET_DEFAULT" <<'PY'
import json
import sys
from pathlib import Path

settings_file = Path(sys.argv[1])
provider_name = sys.argv[2]
model_name = sys.argv[3]
set_default = sys.argv[4] not in {"0", "false", "False", "no", "NO"}

data = json.loads(settings_file.read_text(encoding="utf-8")) if settings_file.exists() else {}
providers = data.get("providers", [])
providers = [item for item in providers if item.get("name") != provider_name]
providers.append(
    {
        "name": provider_name,
        "provider_type": "smoke_local",
        "api_key": "smoke-local",
        "base_url": "",
        "models": [model_name],
    }
)
data["providers"] = providers
if set_default:
    data["default_provider"] = provider_name

settings_file.parent.mkdir(parents=True, exist_ok=True)
settings_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

print(f"Installed {provider_name} provider in {settings_file}")
if set_default:
    print(f"Default provider set to {provider_name}")
else:
    print("Default provider left unchanged")
PY
