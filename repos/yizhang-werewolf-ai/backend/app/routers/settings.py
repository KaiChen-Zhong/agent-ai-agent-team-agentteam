import asyncio
import json
import time
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.agents.strategy import load_active_strategy_pack, strategy_metadata
from app.config import SETTINGS_FILE
from app.llm.factory import create_client
from app.models.agent import AppSettings, ProviderConfig

router = APIRouter()

PLACEHOLDER_KEY_MARKERS = (
    "YOUR_",
    "REPLACE_",
    "PLACEHOLDER",
    "CHANGEME",
    "CHANGE_ME",
    "TODO",
)


def provider_key_status(provider: ProviderConfig) -> str:
    if provider.provider_type == "smoke_local":
        return "smoke"
    api_key = provider.api_key.strip()
    if not api_key:
        return "missing"
    upper_key = api_key.upper()
    if any(marker in upper_key for marker in PLACEHOLDER_KEY_MARKERS):
        return "placeholder"
    return "configured"


def _default_model_for_provider(models: list[str]) -> str:
    preferred = "glm-5.1"
    return preferred if preferred in models else (models[0] if models else "")


def _json_content(content: str) -> dict:
    text = content.strip()
    if text.startswith("```"):
        first_newline = text.find("\n")
        text = text[first_newline + 1 if first_newline >= 0 else 3 :]
        if text.endswith("```"):
            text = text[:-3].strip()
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("Provider returned JSON, but not a JSON object.")
    return data


def _load_settings() -> AppSettings:
    if SETTINGS_FILE.exists():
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return AppSettings(**data)
    return AppSettings()


def _save_settings(s: AppSettings):
    SETTINGS_FILE.write_text(s.model_dump_json(indent=2), encoding="utf-8")


def get_all_providers() -> list[ProviderConfig]:
    return _load_settings().providers


def get_provider(name: str) -> ProviderConfig:
    settings = _load_settings()
    for p in settings.providers:
        if p.name == name:
            return p
    raise HTTPException(404, f"Provider '{name}' not found")


@router.get("/providers")
async def list_providers():
    settings = _load_settings()
    return {
        "providers": [
            {
                "name": p.name,
                "provider_type": p.provider_type,
                "base_url": p.base_url,
                "models": p.models,
                "has_key": provider_key_status(p) in {"configured", "smoke"},
                "key_status": provider_key_status(p),
                "is_smoke": p.provider_type == "smoke_local",
            }
            for p in settings.providers
        ],
        "default_provider": settings.default_provider,
    }


@router.get("/strategy")
async def get_strategy():
    pack = load_active_strategy_pack()
    return {"strategy": strategy_metadata(pack)}


class ProviderInput(BaseModel):
    name: str
    provider_type: str
    api_key: Optional[str] = None
    base_url: str = ""
    models: list[str] = []


class ProviderTestInput(BaseModel):
    model: str = ""
    timeout_seconds: float = 30.0


@router.post("/providers")
async def save_provider(inp: ProviderInput):
    settings = _load_settings()
    existing_provider = next((p for p in settings.providers if p.name == inp.name), None)
    existing = [p for p in settings.providers if p.name != inp.name]
    payload = inp.model_dump()
    if inp.api_key is None:
        payload["api_key"] = existing_provider.api_key if existing_provider else ""
    existing.append(ProviderConfig(**payload))
    settings.providers = existing
    _save_settings(settings)
    return {"ok": True}


@router.post("/providers/{name}/test")
async def test_provider(name: str, inp: ProviderTestInput | None = None):
    inp = inp or ProviderTestInput()
    provider = get_provider(name)
    key_status = provider_key_status(provider)
    if key_status == "placeholder":
        raise HTTPException(400, f"Provider '{name}' still has a placeholder API key.")
    if key_status == "missing":
        raise HTTPException(400, f"Provider '{name}' is missing an API key.")

    model = inp.model.strip() or _default_model_for_provider(provider.models)
    if not model:
        raise HTTPException(400, f"Provider '{name}' has no model configured.")

    timeout_seconds = min(max(float(inp.timeout_seconds or 30.0), 3.0), 120.0)
    client = create_client(provider.provider_type, provider.api_key, provider.base_url)
    messages = [
        {"role": "system", "content": "You are a provider connectivity checker. Return JSON only."},
        {
            "role": "user",
            "content": (
                'provider_connectivity_test: return exactly {"ok": true, "message": "provider test passed"} '
                "as one JSON object."
            ),
        },
    ]

    started = time.monotonic()
    try:
        response = await asyncio.wait_for(
            client.chat(messages=messages, model=model, temperature=0.0, max_tokens=80, json_mode=True),
            timeout=timeout_seconds,
        )
        parsed = _json_content(response.content)
    except asyncio.TimeoutError as exc:
        raise HTTPException(504, f"Provider '{name}' test timed out after {timeout_seconds:g}s.") from exc
    except Exception as exc:
        raise HTTPException(502, f"Provider '{name}' test failed: {type(exc).__name__}: {exc}") from exc

    if parsed.get("ok") is not True:
        raise HTTPException(502, f"Provider '{name}' returned JSON but did not confirm ok=true.")

    return {
        "ok": True,
        "provider": provider.name,
        "provider_type": provider.provider_type,
        "key_status": key_status,
        "model_requested": model,
        "model_returned": response.model,
        "duration_ms": round((time.monotonic() - started) * 1000),
        "usage": response.usage,
        "message": str(parsed.get("message", "")),
        "content_preview": response.content[:240],
    }


@router.delete("/providers/{name}")
async def delete_provider(name: str):
    settings = _load_settings()
    settings.providers = [p for p in settings.providers if p.name != name]
    _save_settings(settings)
    return {"ok": True}


class DefaultProviderInput(BaseModel):
    default_provider: str = ""


@router.post("/default-provider")
async def set_default_provider(inp: DefaultProviderInput):
    settings = _load_settings()
    if inp.default_provider:
        names = {p.name for p in settings.providers}
        if inp.default_provider not in names:
            raise HTTPException(404, f"Provider '{inp.default_provider}' not found")
    settings.default_provider = inp.default_provider
    _save_settings(settings)
    return {"ok": True, "default_provider": settings.default_provider}


@router.post("/import-ccswitch")
async def import_ccswitch():
    from app.memory.ccswitch import read_ccswitch_providers
    providers = read_ccswitch_providers()
    if not providers:
        raise HTTPException(404, "No providers found in CC Switch. Make sure CC Switch is installed and has configured providers.")

    settings = _load_settings()
    existing_names = {p.name for p in settings.providers}
    imported = 0
    for p in providers:
        if p["name"] not in existing_names:
            settings.providers.append(ProviderConfig(**p))
            imported += 1
    _save_settings(settings)
    return {"ok": True, "imported": imported}
