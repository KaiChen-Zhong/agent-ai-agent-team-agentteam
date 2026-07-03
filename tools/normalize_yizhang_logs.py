#!/usr/bin/env python3
"""Normalize yizhang Werewolf AI game logs into a shared analysis schema."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "agentteam.normalized_game.v1"
DEFAULT_INPUT_DIR = Path("repos/yizhang-werewolf-ai/backend/data/games")
DEFAULT_OUTPUT_DIR = Path("artifacts/normalized_logs")

WOLF_ROLES = {
    "werewolf",
    "wolf_beauty",
    "white_wolf",
    "hidden_wolf",
    "wolf_king",
    "evil_spirit_knight",
    "stone_gargoyle",
}

PHASE_ORDER = {
    "setup": 0,
    "night": 10,
    "day_announce": 20,
    "day_discuss": 30,
    "day_vote": 40,
    "hunter_revenge": 50,
    "game_over": 60,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Normalize yizhang-werewolf-ai game logs into artifacts/normalized_logs."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT_DIR,
        help=f"Directory containing yizhang game logs. Default: {DEFAULT_INPUT_DIR}",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for normalized logs. Default: {DEFAULT_OUTPUT_DIR}",
    )
    parser.add_argument(
        "--source",
        default="yizhang-werewolf-ai",
        help="Source system name written into normalized logs.",
    )
    parser.add_argument(
        "--redact-private",
        action="store_true",
        help="Remove private agent thoughts and werewolf-team chat messages from event payloads.",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Write compact JSON instead of indented JSON.",
    )
    parser.add_argument(
        "--batch-run",
        type=Path,
        help="Optional batch run JSON. Matching game ids receive experiment and batch metadata.",
    )
    parser.add_argument(
        "--only-batch-run",
        action="store_true",
        help="When --batch-run is provided, normalize only game ids listed in that batch run.",
    )
    parser.add_argument(
        "--pricing",
        type=Path,
        help="Optional model pricing JSON. Used to estimate LLM costs from token telemetry.",
    )
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_optional_json(path: Path | None) -> dict[str, Any]:
    if not path:
        return {}
    if not path.exists():
        raise FileNotFoundError(f"Batch run JSON not found: {path}")
    data = read_json(path)
    data["_normalizer_batch_run_file"] = str(path)
    return data


def read_optional_pricing(path: Path | None) -> dict[str, Any]:
    if not path:
        return {}
    if not path.exists():
        raise FileNotFoundError(f"Pricing JSON not found: {path}")
    data = read_json(path)
    data["_pricing_file"] = str(path)
    return data


def write_json(path: Path, data: dict[str, Any], compact: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def as_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        for key in ("value", "name", "role", "status"):
            if key in value:
                return as_value(value[key])
        return ""
    return str(value)


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def as_float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def role_faction(role: str) -> str:
    if not role:
        return "unknown"
    if role in WOLF_ROLES:
        return "werewolf"
    return "village"


def normalize_player(player: dict[str, Any]) -> dict[str, Any]:
    role = as_value(player.get("role"))
    return {
        "name": as_value(player.get("name")),
        "role": role,
        "faction": role_faction(role),
        "status": as_value(player.get("status")) or "unknown",
        "is_ai": bool(player.get("is_ai", True)),
        "provider": as_value(player.get("llm_provider")),
        "model": as_value(player.get("model_name")),
        "vote_right": bool(player.get("vote_right", True)),
    }


def normalize_players(raw_players: list[Any]) -> list[dict[str, Any]]:
    return [normalize_player(item) for item in raw_players if isinstance(item, dict)]


def normalize_agent_strategy(raw_strategy: Any) -> dict[str, Any]:
    if not isinstance(raw_strategy, dict):
        return {}
    return {
        "schema_version": as_value(raw_strategy.get("schema_version")),
        "strategy_id": as_value(raw_strategy.get("strategy_id")),
        "strategy_version": as_value(raw_strategy.get("strategy_version")),
        "prompt_version": as_value(raw_strategy.get("prompt_version")),
        "memory_mode": as_value(raw_strategy.get("memory_mode")),
        "source_file": as_value(raw_strategy.get("source_file")),
        "description": as_value(raw_strategy.get("description")),
    }


def strategy_variables(agent_strategy: dict[str, Any]) -> dict[str, str]:
    variables: dict[str, str] = {}
    for key in ("strategy_id", "strategy_version", "prompt_version", "memory_mode"):
        value = as_value(agent_strategy.get(key))
        if value:
            variables[key] = value
    return variables


def count_roles(players: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(player["role"] or "unknown" for player in players)
    return dict(sorted(counts.items()))


def event_sort_key(event: dict[str, Any]) -> tuple[int, int, int, int]:
    return (
        as_int(event.get("round"), 0),
        PHASE_ORDER.get(as_value(event.get("phase")), 99),
        as_int(event.get("_source_priority"), 99),
        as_int(event.get("source_index"), 0),
    )


def normalize_history_events(log: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for source_index, item in enumerate(log.get("history", []) or []):
        if not isinstance(item, dict):
            continue
        round_number = item.get("round", item.get("round_number", log.get("round_number", 0)))
        phase = as_value(item.get("phase", log.get("phase")))
        events.append(
            {
                "round": as_int(round_number),
                "phase": phase,
                "type": "history",
                "event": as_value(item.get("type")) or "unknown",
                "visibility": "system",
                "payload": item,
                "source_collection": "history",
                "source_index": source_index,
                "_source_priority": 0,
            }
        )
    return events


def normalize_speech_events(log: dict[str, Any], redact_private: bool) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for source_index, item in enumerate(log.get("speeches", []) or []):
        if not isinstance(item, dict):
            continue
        event = {
            "round": as_int(item.get("round_number")),
            "phase": as_value(item.get("phase")) or "day_discuss",
            "type": "speech",
            "visibility": "public",
            "speaker": as_value(item.get("speaker")),
            "public_speech": as_value(item.get("public_speech")),
            "skill_info": as_value(item.get("skill_info")),
            "source_collection": "speeches",
            "source_index": source_index,
            "_source_priority": 20,
        }
        if not redact_private:
            event["private_thought"] = as_value(item.get("inner_thought"))
        events.append(event)
    return events


def normalize_wolf_chat_events(log: dict[str, Any], redact_private: bool) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for source_index, item in enumerate(log.get("wolf_chat", []) or []):
        if not isinstance(item, dict):
            continue
        events.append(
            {
                "round": as_int(item.get("round_number")),
                "phase": "night",
                "type": "wolf_chat",
                "visibility": "werewolf_team",
                "speaker": as_value(item.get("speaker")),
                "message": "" if redact_private else as_value(item.get("message")),
                "kill_target": as_value(item.get("kill_target")),
                "visible_to": item.get("visible_to", []) if isinstance(item.get("visible_to"), list) else [],
                "source_collection": "wolf_chat",
                "source_index": source_index,
                "_source_priority": 10,
            }
        )
    return events


def normalize_vote_events(log: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    seen: set[tuple[int, int, str, str]] = set()
    for source_index, item in enumerate(log.get("votes", []) or []):
        if not isinstance(item, dict):
            continue
        round_number = as_int(item.get("round_number", log.get("round_number", 0)))
        voter = as_value(item.get("voter"))
        target = as_value(item.get("target"))
        seen.add((round_number, 0, voter, target))
        events.append(
            {
                "round": round_number,
                "phase": "day_vote",
                "type": "vote",
                "visibility": "public",
                "voter": voter,
                "target": target,
                "vote_round": as_int(item.get("vote_round")),
                "source_collection": "votes",
                "source_index": source_index,
                "_source_priority": 30,
            }
        )

    history_index = 0
    for item in log.get("history", []) or []:
        if not isinstance(item, dict) or item.get("type") != "day_vote":
            continue
        round_number = as_int(item.get("round", item.get("round_number", log.get("round_number", 0))))
        vote_rounds = item.get("vote_rounds", [])
        if isinstance(vote_rounds, list) and vote_rounds:
            for vote_round_index, vote_round in enumerate(vote_rounds, start=1):
                if not isinstance(vote_round, dict):
                    continue
                actual_vote_round = as_int(vote_round.get("round"), vote_round_index)
                for vote in vote_round.get("votes", []) or []:
                    if not isinstance(vote, dict):
                        continue
                    voter = as_value(vote.get("voter"))
                    target = as_value(vote.get("target"))
                    key = (round_number, actual_vote_round, voter, target)
                    if key in seen:
                        continue
                    seen.add(key)
                    events.append(
                        {
                            "round": round_number,
                            "phase": "day_vote",
                            "type": "vote",
                            "visibility": "public",
                            "voter": voter,
                            "target": target,
                            "vote_round": actual_vote_round,
                            "source_collection": "history.day_vote.vote_rounds",
                            "source_index": history_index,
                            "_source_priority": 30,
                        }
                    )
                    history_index += 1
            continue

        for vote in item.get("votes", []) or []:
            if not isinstance(vote, dict):
                continue
            voter = as_value(vote.get("voter"))
            target = as_value(vote.get("target"))
            key = (round_number, 0, voter, target)
            if key in seen:
                continue
            seen.add(key)
            events.append(
                {
                    "round": round_number,
                    "phase": "day_vote",
                    "type": "vote",
                    "visibility": "public",
                    "voter": voter,
                    "target": target,
                    "vote_round": 0,
                    "source_collection": "history.day_vote.votes",
                    "source_index": history_index,
                    "_source_priority": 30,
                }
            )
            history_index += 1
    return events


def normalize_terminal_events(log: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    round_number = as_int(log.get("round_number"))
    for source_index, player_name in enumerate(log.get("night_kills", []) or []):
        events.append(
            {
                "round": round_number,
                "phase": "night",
                "type": "night_kill",
                "visibility": "system",
                "player": as_value(player_name),
                "source_collection": "night_kills",
                "source_index": source_index,
                "_source_priority": 40,
            }
        )
    if log.get("day_eliminated"):
        events.append(
            {
                "round": round_number,
                "phase": "day_vote",
                "type": "day_elimination",
                "visibility": "system",
                "player": as_value(log.get("day_eliminated")),
                "source_collection": "day_eliminated",
                "source_index": 0,
                "_source_priority": 41,
            }
        )
    return events


def normalize_events(log: dict[str, Any], redact_private: bool) -> list[dict[str, Any]]:
    events = []
    events.extend(normalize_history_events(log))
    events.extend(normalize_wolf_chat_events(log, redact_private))
    events.extend(normalize_speech_events(log, redact_private))
    events.extend(normalize_vote_events(log))
    events.extend(normalize_terminal_events(log))
    events.sort(key=event_sort_key)

    for index, event in enumerate(events):
        event["index"] = index
        event.pop("_source_priority", None)
    return events


def pricing_value(entry: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = as_float_or_none(entry.get(key))
        if value is not None:
            return value
    return None


def match_pricing_entry(call: dict[str, Any], pricing: dict[str, Any]) -> dict[str, Any] | None:
    entries = pricing.get("prices", []) if isinstance(pricing.get("prices"), list) else []
    provider = as_value(call.get("provider")).strip().lower()
    models = [
        as_value(call.get("response_model")).strip().lower(),
        as_value(call.get("requested_model")).strip().lower(),
    ]
    models = [model for model in models if model]

    ranked_matches: list[tuple[int, dict[str, Any]]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_provider = as_value(entry.get("provider", "*")).strip().lower() or "*"
        entry_model = as_value(entry.get("model", "*")).strip().lower() or "*"
        if entry_provider not in {"*", provider}:
            continue
        if entry_model != "*" and entry_model not in models:
            continue
        score = (4 if entry_model in models else 0) + (2 if entry_provider == provider else 0)
        ranked_matches.append((score, entry))

    if not ranked_matches:
        return None
    return sorted(ranked_matches, key=lambda item: item[0], reverse=True)[0][1]


def estimate_llm_cost(call: dict[str, Any], pricing: dict[str, Any]) -> tuple[float | None, str]:
    if not pricing:
        return None, ""
    entry = match_pricing_entry(call, pricing)
    if not entry:
        return None, ""

    input_price = pricing_value(entry, "input_per_1m_tokens", "prompt_per_1m_tokens", "input_per_million")
    output_price = pricing_value(entry, "output_per_1m_tokens", "completion_per_1m_tokens", "output_per_million")
    total_price = pricing_value(entry, "total_per_1m_tokens", "total_per_million")

    prompt_tokens = as_int(call.get("prompt_tokens"))
    completion_tokens = as_int(call.get("completion_tokens"))
    total_tokens = as_int(call.get("total_tokens"))

    if input_price is not None or output_price is not None:
        cost = (prompt_tokens * (input_price or 0.0) + completion_tokens * (output_price or 0.0)) / 1_000_000
    elif total_price is not None:
        cost = total_tokens * total_price / 1_000_000
    else:
        return None, ""

    source = as_value(pricing.get("_pricing_file")) or as_value(entry.get("source")) or "pricing_config"
    return round(cost, 8), source


def normalize_llm_call(item: dict[str, Any], pricing: dict[str, Any] | None = None) -> dict[str, Any]:
    raw_usage = item.get("raw_usage", {}) if isinstance(item.get("raw_usage"), dict) else {}
    call = {
        "call_id": as_value(item.get("call_id")),
        "call_type": as_value(item.get("call_type")) or "agent_action",
        "player": as_value(item.get("player")),
        "role": as_value(item.get("role")),
        "phase": as_value(item.get("phase")),
        "round": as_int(item.get("round_number", item.get("round"))),
        "provider": as_value(item.get("provider")),
        "requested_model": as_value(item.get("requested_model")),
        "response_model": as_value(item.get("response_model")),
        "prompt_version": as_value(item.get("prompt_version")),
        "strategy_version": as_value(item.get("strategy_version")),
        "memory_mode": as_value(item.get("memory_mode")),
        "status": as_value(item.get("status")) or "ok",
        "error": as_value(item.get("error")),
        "latency_ms": float(item.get("latency_ms") or 0),
        "prompt_tokens": as_int(item.get("prompt_tokens")),
        "completion_tokens": as_int(item.get("completion_tokens")),
        "total_tokens": as_int(item.get("total_tokens")),
        "estimated_cost_usd": as_float_or_none(item.get("estimated_cost_usd")),
        "pricing_source": as_value(item.get("pricing_source")),
        "temperature": float(item.get("temperature") or 0),
        "max_tokens": as_int(item.get("max_tokens")),
        "raw_usage": raw_usage,
        "created_at": as_value(item.get("created_at")),
    }
    if call["estimated_cost_usd"] is None:
        cost, source = estimate_llm_cost(call, pricing or {})
        call["estimated_cost_usd"] = cost
        call["pricing_source"] = source
    return call


def normalize_llm_calls(raw_calls: list[Any], pricing: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    return [normalize_llm_call(item, pricing) for item in raw_calls if isinstance(item, dict)]


def build_metrics(
    log: dict[str, Any],
    players: list[dict[str, Any]],
    events: list[dict[str, Any]],
    llm_calls: list[dict[str, Any]],
) -> dict[str, Any]:
    speech_events = [event for event in events if event.get("type") == "speech"]
    public_speech_events = [event for event in speech_events if event.get("public_speech")]
    vote_events = [event for event in events if event.get("type") == "vote"]
    wolf_chat_events = [event for event in events if event.get("type") == "wolf_chat"]
    successful_calls = [call for call in llm_calls if call.get("status") == "ok"]
    cost_values = [call.get("estimated_cost_usd") for call in llm_calls if call.get("estimated_cost_usd") is not None]
    total_latency_ms = round(sum(float(call.get("latency_ms") or 0) for call in llm_calls), 2)
    llm_call_count = len(llm_calls)
    player_count = len(players)
    werewolf_player_count = sum(1 for player in players if player.get("faction") == "werewolf")
    public_speech_chars = sum(len(as_value(event.get("public_speech")).strip()) for event in public_speech_events)
    unique_voters = {as_value(event.get("voter")) for event in vote_events if as_value(event.get("voter"))}
    vote_targets = Counter(as_value(event.get("target")) for event in vote_events if as_value(event.get("target")))
    wolf_chat_speakers = {as_value(event.get("speaker")) for event in wolf_chat_events if as_value(event.get("speaker"))}
    total_tokens = sum(as_int(call.get("total_tokens")) for call in llm_calls)
    return {
        "player_count": player_count,
        "werewolf_player_count": werewolf_player_count,
        "village_player_count": sum(1 for player in players if player.get("faction") == "village"),
        "survivor_count": sum(1 for player in players if player.get("status") == "alive"),
        "speech_count": len(speech_events),
        "public_speech_count": len(public_speech_events),
        "public_speech_chars": public_speech_chars,
        "avg_public_speech_chars": round(public_speech_chars / len(public_speech_events), 2)
        if public_speech_events
        else 0.0,
        "avg_speeches_per_player": round(len(speech_events) / player_count, 2) if player_count else 0.0,
        "vote_count": len(vote_events),
        "unique_voter_count": len(unique_voters),
        "vote_participation_rate": round(100.0 * len(unique_voters) / player_count, 2) if player_count else 0.0,
        "avg_votes_per_player": round(len(vote_events) / player_count, 2) if player_count else 0.0,
        "max_votes_received": max(vote_targets.values()) if vote_targets else 0,
        "top_vote_target": vote_targets.most_common(1)[0][0] if vote_targets else "",
        "wolf_chat_count": len(wolf_chat_events),
        "wolf_chat_speaker_count": len(wolf_chat_speakers),
        "wolf_chat_participation_rate": round(100.0 * len(wolf_chat_speakers) / werewolf_player_count, 2)
        if werewolf_player_count
        else 0.0,
        "history_event_count": sum(1 for event in events if event.get("type") == "history"),
        "night_kill_count": len(log.get("night_kills", []) or []),
        "event_count": len(events),
        "llm_call_count": llm_call_count,
        "llm_success_count": len(successful_calls),
        "llm_error_count": sum(1 for call in llm_calls if call.get("status") == "error"),
        "llm_prompt_tokens": sum(as_int(call.get("prompt_tokens")) for call in llm_calls),
        "llm_completion_tokens": sum(as_int(call.get("completion_tokens")) for call in llm_calls),
        "llm_total_tokens": total_tokens,
        "llm_total_latency_ms": total_latency_ms,
        "llm_avg_latency_ms": round(total_latency_ms / llm_call_count, 2) if llm_call_count else 0.0,
        "llm_calls_per_speech": round(llm_call_count / len(speech_events), 2) if speech_events else 0.0,
        "llm_tokens_per_public_speech_char": round(total_tokens / public_speech_chars, 2)
        if public_speech_chars
        else None,
        "public_speech_chars_per_1k_tokens": round(1000.0 * public_speech_chars / total_tokens, 2)
        if total_tokens
        else None,
        "llm_estimated_cost_usd": round(sum(float(value) for value in cost_values), 6) if cost_values else None,
        "llm_cost_available_count": len(cost_values),
    }


def normalize_game_log(
    log: dict[str, Any],
    source_path: Path,
    source_name: str,
    redact_private: bool,
    batch_metadata: dict[str, Any] | None = None,
    pricing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    players = normalize_players(log.get("players", []) or [])
    events = normalize_events(log, redact_private)
    agent_strategy = normalize_agent_strategy(log.get("agent_strategy", {}))
    llm_calls = normalize_llm_calls(log.get("llm_calls", []) or [], pricing)
    role_counts = count_roles(players)
    metrics = build_metrics(log, players, events, llm_calls)
    experiment_variables = strategy_variables(agent_strategy)

    normalized = {
        "schema_version": SCHEMA_VERSION,
        "source": source_name,
        "source_file": str(source_path),
        "game_id": as_value(log.get("game_id")) or source_path.stem,
        "created_at": as_value(log.get("created_at")),
        "finished_at": as_value(log.get("finished_at")),
        "winner": as_value(log.get("winner")),
        "rounds": as_int(log.get("round_number")),
        "phase": as_value(log.get("phase")),
        "player_count": len(players),
        "role_counts": role_counts,
        "rules": log.get("rules", {}) if isinstance(log.get("rules"), dict) else {},
        "agent_strategy": agent_strategy,
        "experiment_variables": experiment_variables,
        "players": players,
        "events": events,
        "llm_calls": llm_calls,
        "metrics": metrics,
    }
    if pricing:
        normalized["pricing"] = {
            "schema_version": as_value(pricing.get("schema_version")),
            "pricing_file": as_value(pricing.get("_pricing_file")),
            "currency": as_value(pricing.get("currency") or "USD"),
            "unit": as_value(pricing.get("unit") or "per_1m_tokens"),
        }
    if batch_metadata:
        batch_variables = batch_metadata.get("experiment", {}).get("variables", {})
        if isinstance(batch_variables, dict):
            experiment_variables.update(batch_variables)
        normalized["experiment"] = batch_metadata.get("experiment", {})
        normalized["experiment_variables"] = experiment_variables
        normalized["batch_run"] = {
            "run_id": batch_metadata.get("run_id", ""),
            "batch_run_file": batch_metadata.get("batch_run_file", ""),
            "game_index": batch_metadata.get("game", {}).get("index"),
            "game_status": batch_metadata.get("game", {}).get("status", ""),
            "duration_seconds": batch_metadata.get("game", {}).get("duration_seconds", 0),
        }
    return normalized


def safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or "game"


def output_path_for(log: dict[str, Any], source_path: Path, output_dir: Path, used: set[str]) -> Path:
    game_id = safe_filename(as_value(log.get("game_id")) or source_path.stem)
    candidate = f"{game_id}.json"
    if candidate not in used:
        used.add(candidate)
        return output_dir / candidate

    fallback = f"{game_id}-{safe_filename(source_path.stem)}.json"
    suffix = 2
    while fallback in used:
        fallback = f"{game_id}-{safe_filename(source_path.stem)}-{suffix}.json"
        suffix += 1
    used.add(fallback)
    return output_dir / fallback


def list_input_files(input_dir: Path) -> list[Path]:
    if not input_dir.exists():
        return []
    return sorted(path for path in input_dir.glob("*.json") if path.is_file())


def build_index(
    input_dir: Path,
    output_dir: Path,
    source_name: str,
    games: list[dict[str, Any]],
    errors: list[dict[str, str]],
    batch_run: dict[str, Any] | None = None,
    pricing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    winner_counts = Counter(game.get("winner") or "unknown" for game in games)
    batch_run = batch_run or {}
    experiment = batch_run.get("experiment", {}) if isinstance(batch_run.get("experiment"), dict) else {}
    aggregate_cost_values = [
        float(game.get("metrics", {}).get("llm_estimated_cost_usd"))
        for game in games
        if game.get("metrics", {}).get("llm_estimated_cost_usd") is not None
    ]
    aggregate_player_count = sum(as_int(game.get("player_count")) for game in games)
    aggregate_speech_count = sum(as_int(game.get("metrics", {}).get("speech_count")) for game in games)
    aggregate_public_speech_count = sum(as_int(game.get("metrics", {}).get("public_speech_count")) for game in games)
    aggregate_public_speech_chars = sum(as_int(game.get("metrics", {}).get("public_speech_chars")) for game in games)
    aggregate_vote_count = sum(as_int(game.get("metrics", {}).get("vote_count")) for game in games)
    aggregate_wolf_player_count = sum(as_int(game.get("metrics", {}).get("werewolf_player_count")) for game in games)
    aggregate_wolf_chat_speaker_count = sum(as_int(game.get("metrics", {}).get("wolf_chat_speaker_count")) for game in games)
    aggregate_llm_tokens = sum(as_int(game.get("metrics", {}).get("llm_total_tokens")) for game in games)
    return {
        "schema_version": SCHEMA_VERSION,
        "source": source_name,
        "generated_at": utc_now(),
        "experiment": experiment,
        "batch_run": {
            "run_id": batch_run.get("run_id", ""),
            "batch_run_file": batch_run.get("_normalizer_batch_run_file", ""),
            "generated_at": batch_run.get("generated_at", ""),
            "template_id": batch_run.get("template_id", ""),
            "requested_games": batch_run.get("requested_games", 0),
            "summary": batch_run.get("summary", {}),
        },
        "pricing": {
            "schema_version": as_value(pricing.get("schema_version")) if pricing else "",
            "pricing_file": as_value(pricing.get("_pricing_file")) if pricing else "",
            "currency": as_value(pricing.get("currency") or "USD") if pricing else "",
            "unit": as_value(pricing.get("unit") or "per_1m_tokens") if pricing else "",
        },
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "game_count": len(games),
        "error_count": len(errors),
        "winner_counts": dict(sorted(winner_counts.items())),
        "aggregate_metrics": {
            "player_count": aggregate_player_count,
            "event_count": sum(as_int(game.get("metrics", {}).get("event_count")) for game in games),
            "speech_count": aggregate_speech_count,
            "public_speech_count": aggregate_public_speech_count,
            "public_speech_chars": aggregate_public_speech_chars,
            "avg_public_speech_chars": round(aggregate_public_speech_chars / aggregate_public_speech_count, 2)
            if aggregate_public_speech_count
            else 0.0,
            "avg_speeches_per_player": round(aggregate_speech_count / aggregate_player_count, 2)
            if aggregate_player_count
            else 0.0,
            "vote_count": aggregate_vote_count,
            "avg_votes_per_player": round(aggregate_vote_count / aggregate_player_count, 2)
            if aggregate_player_count
            else 0.0,
            "avg_vote_participation_rate": round(
                sum(float(game.get("metrics", {}).get("vote_participation_rate") or 0) for game in games) / len(games),
                2,
            )
            if games
            else 0.0,
            "wolf_chat_count": sum(as_int(game.get("metrics", {}).get("wolf_chat_count")) for game in games),
            "wolf_chat_speaker_count": aggregate_wolf_chat_speaker_count,
            "avg_wolf_chat_participation_rate": round(
                100.0 * aggregate_wolf_chat_speaker_count / aggregate_wolf_player_count,
                2,
            )
            if aggregate_wolf_player_count
            else 0.0,
            "llm_call_count": sum(as_int(game.get("metrics", {}).get("llm_call_count")) for game in games),
            "llm_total_tokens": aggregate_llm_tokens,
            "llm_total_latency_ms": round(
                sum(float(game.get("metrics", {}).get("llm_total_latency_ms") or 0) for game in games),
                2,
            ),
            "llm_tokens_per_public_speech_char": round(aggregate_llm_tokens / aggregate_public_speech_chars, 2)
            if aggregate_public_speech_chars
            else None,
            "public_speech_chars_per_1k_tokens": round(
                1000.0 * aggregate_public_speech_chars / aggregate_llm_tokens,
                2,
            )
            if aggregate_llm_tokens
            else None,
            "llm_estimated_cost_usd": round(sum(aggregate_cost_values), 6) if aggregate_cost_values else None,
            "llm_cost_available_count": sum(
                as_int(game.get("metrics", {}).get("llm_cost_available_count")) for game in games
            ),
        },
        "games": games,
        "errors": errors,
    }


def batch_metadata_by_game_id(batch_run: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if not batch_run:
        return {}
    experiment = batch_run.get("experiment", {}) if isinstance(batch_run.get("experiment"), dict) else {}
    result: dict[str, dict[str, Any]] = {}
    for game in batch_run.get("games", []) or []:
        if not isinstance(game, dict):
            continue
        game_id = as_value(game.get("game_id"))
        if not game_id:
            continue
        result[game_id] = {
            "experiment": experiment,
            "run_id": batch_run.get("run_id", ""),
            "batch_run_file": batch_run.get("_normalizer_batch_run_file", ""),
            "game": game,
        }
    return result


def batch_game_ids(batch_run: dict[str, Any]) -> set[str]:
    return set(batch_metadata_by_game_id(batch_run))


def main() -> int:
    args = parse_args()
    input_dir = args.input
    output_dir = args.output
    output_dir.mkdir(parents=True, exist_ok=True)

    batch_run = read_optional_json(args.batch_run)
    pricing = read_optional_pricing(args.pricing)
    metadata_by_game_id = batch_metadata_by_game_id(batch_run)
    files = list_input_files(input_dir)
    if args.only_batch_run:
        if not batch_run:
            raise RuntimeError("--only-batch-run requires --batch-run")
        ids = batch_game_ids(batch_run)
        files = [
            path
            for path in files
            if path.stem in ids or any(path.stem.startswith(f"{game_id}_") for game_id in ids)
        ]
    games: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    used_output_names: set[str] = set()

    for source_path in files:
        try:
            raw_log = read_json(source_path)
            raw_game_id = as_value(raw_log.get("game_id")) or source_path.stem
            normalized = normalize_game_log(
                raw_log,
                source_path,
                args.source,
                args.redact_private,
                metadata_by_game_id.get(raw_game_id),
                pricing,
            )
            output_path = output_path_for(normalized, source_path, output_dir, used_output_names)
            write_json(output_path, normalized, args.compact)
            games.append(
                {
                    "game_id": normalized["game_id"],
                    "source_file": str(source_path),
                    "normalized_file": str(output_path),
                    "created_at": normalized.get("created_at", ""),
                    "finished_at": normalized.get("finished_at", ""),
                    "winner": normalized.get("winner", ""),
                    "rounds": normalized.get("rounds", 0),
                    "player_count": normalized.get("player_count", 0),
                    "role_counts": normalized.get("role_counts", {}),
                    "metrics": normalized.get("metrics", {}),
                    "agent_strategy": normalized.get("agent_strategy", {}),
                    "experiment": normalized.get("experiment", {}),
                    "experiment_variables": normalized.get("experiment_variables", {}),
                    "batch_run": normalized.get("batch_run", {}),
                }
            )
        except Exception as exc:  # noqa: BLE001 - keep batch conversion moving and report all failures.
            errors.append({"source_file": str(source_path), "error": str(exc)})

    index = build_index(input_dir, output_dir, args.source, games, errors, batch_run, pricing)
    write_json(output_dir / "index.json", index, args.compact)

    if not files:
        print(f"No game logs found in {input_dir}. Wrote empty index to {output_dir / 'index.json'}.")
    else:
        print(f"Normalized {len(games)} game log(s) into {output_dir}.")
        if errors:
            print(f"Failed to normalize {len(errors)} file(s). See {output_dir / 'index.json'}.")

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
