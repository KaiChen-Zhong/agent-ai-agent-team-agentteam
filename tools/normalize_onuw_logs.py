#!/usr/bin/env python3
"""Normalize KylJin One Night Ultimate Werewolf logs into the shared schema."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "agentteam.normalized_game.v1"
DEFAULT_INPUT = Path("repos/KylJin-Werewolf/dataset_process/gpt4_dataset")
DEFAULT_OUTPUT = Path("artifacts/normalized_onuw_logs")
SOURCE_NAME = "kyljin-onuw"
GAME_FAMILY = "onuw"
WEREWOLF_ROLES = {"werewolf", "minion"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Normalize KylJin ONUW JSON logs into the shared schema.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help=f"Input file or directory. Default: {DEFAULT_INPUT}")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help=f"Output directory. Default: {DEFAULT_OUTPUT}")
    parser.add_argument("--limit", type=int, default=0, help="Maximum files to normalize. 0 means all files.")
    parser.add_argument("--compact", action="store_true", help="Write compact JSON instead of indented JSON.")
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object JSON: {path}")
    return data


def write_json(path: Path, data: dict[str, Any], compact: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def as_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def role_value(role: Any) -> str:
    value = as_text(role).strip()
    value = re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_").lower()
    return value or "unknown"


def role_faction(role: str) -> str:
    if role in WEREWOLF_ROLES:
        return "werewolf"
    if role and role != "unknown":
        return "village"
    return "unknown"


def winner_value(raw_winner: Any) -> str:
    winner = as_text(raw_winner).strip().lower()
    if "werewolf" in winner:
        return "werewolf"
    if "village" in winner:
        return "village"
    if "draw" in winner:
        return "draw"
    return winner or "unknown"


def list_input_files(input_path: Path, limit: int) -> list[Path]:
    if input_path.is_file():
        files = [input_path]
    elif input_path.exists():
        files = sorted(path for path in input_path.glob("*.json") if path.is_file())
    else:
        files = []
    return files[:limit] if limit and limit > 0 else files


def visible_to_list(raw_visible_to: Any) -> list[str]:
    if isinstance(raw_visible_to, list):
        return [as_text(item) for item in raw_visible_to]
    if raw_visible_to in (None, "", "all"):
        return [] if raw_visible_to == "all" else []
    return [as_text(raw_visible_to)]


def visibility(raw_visible_to: Any) -> str:
    if raw_visible_to == "all":
        return "public"
    return "private"


def infer_phase(content: str, current_phase: str) -> str:
    lowered = content.lower()
    if "game over" in lowered:
        return "game_over"
    if "now vote" in lowered or "i am voting for" in lowered or "give up my vote" in lowered:
        return "day_vote"
    if "night phase ends" in lowered or "start discussion" in lowered:
        return "day_discuss"
    if any(marker in lowered for marker in ["wake up", "close your eyes", "role pool", "switch", "swapped"]):
        return "night"
    return current_phase


def event_type(message: dict[str, Any], phase: str) -> str:
    agent = as_text(message.get("agent_name"))
    content = as_text(message.get("content")).lower()
    if agent.lower() == "moderator":
        return "history"
    if "i am voting for" in content or "give up my vote" in content:
        return "vote"
    if phase == "day_discuss" and message.get("visible_to") == "all":
        return "speech"
    return "private_action" if message.get("visible_to") != "all" else "message"


def parse_vote_target(content: str) -> str:
    match = re.search(r"i am voting for\s+([A-Za-z0-9_ -]+)\.?", content, re.IGNORECASE)
    if not match:
        return ""
    return match.group(1).strip().rstrip(".").lower()


def normalize_events(messages: list[Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    phase = "night"
    round_number = 1
    for source_index, message in enumerate(messages):
        if not isinstance(message, dict):
            continue
        content = as_text(message.get("content"))
        phase = infer_phase(content, phase)
        event = {
            "index": len(events),
            "round": round_number,
            "phase": phase,
            "type": event_type(message, phase),
            "visibility": visibility(message.get("visible_to")),
            "speaker": as_text(message.get("agent_name")),
            "source_collection": "messages",
            "source_index": source_index,
            "turn": as_int(message.get("turn")),
            "timestamp": as_text(message.get("timestamp")),
            "content": content,
            "public_speech": content if event_type(message, phase) == "speech" else "",
            "private_thought": as_text(message.get("thought")),
            "belief": as_text(message.get("belief")),
            "strategy": as_text(message.get("strategy")),
            "visible_to": visible_to_list(message.get("visible_to")),
        }
        if event["type"] == "history":
            event["event"] = "moderator"
            event["payload"] = message
        elif event["type"] == "vote":
            event["voter"] = event["speaker"]
            event["target"] = parse_vote_target(content)
        events.append(event)
    return events


def eliminated_players(votes: dict[str, Any]) -> list[str]:
    vote_counts = {as_text(player): as_int(count) for player, count in votes.items()}
    if not vote_counts:
        return []
    max_vote = max(vote_counts.values())
    if max_vote <= 0:
        return []
    elected = [player for player, count in vote_counts.items() if count == max_vote]
    if len(elected) == 1 or max_vote > 1:
        return elected
    return []


def normalize_players(evaluation: dict[str, Any]) -> list[dict[str, Any]]:
    roles_assigned = evaluation.get("roles_assigned", {}) if isinstance(evaluation.get("roles_assigned"), dict) else {}
    roles_ground_truth = (
        evaluation.get("roles_ground_truth", {}) if isinstance(evaluation.get("roles_ground_truth"), dict) else {}
    )
    backends = evaluation.get("player_backends", {}) if isinstance(evaluation.get("player_backends"), dict) else {}
    votes = evaluation.get("voting_result", {}) if isinstance(evaluation.get("voting_result"), dict) else {}
    eliminated = set(eliminated_players(votes))
    players = sorted(set(roles_assigned) | set(roles_ground_truth) | set(backends) | set(votes))

    result: list[dict[str, Any]] = []
    for name in players:
        final_role = role_value(roles_ground_truth.get(name, roles_assigned.get(name, "")))
        original_role = role_value(roles_assigned.get(name, ""))
        backend = as_text(backends.get(name))
        result.append(
            {
                "name": name,
                "role": final_role,
                "original_role": original_role,
                "faction": role_faction(final_role),
                "status": "dead" if name in eliminated else "alive",
                "is_ai": True,
                "provider": backend,
                "model": backend,
                "vote_right": True,
                "votes_received": as_int(votes.get(name)),
            }
        )
    return result


def count_roles(players: list[dict[str, Any]]) -> dict[str, int]:
    return dict(sorted(Counter(player.get("role") or "unknown" for player in players).items()))


def build_metrics(evaluation: dict[str, Any], players: list[dict[str, Any]], events: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "player_count": len(players),
        "werewolf_player_count": sum(1 for player in players if player.get("faction") == "werewolf"),
        "village_player_count": sum(1 for player in players if player.get("faction") == "village"),
        "survivor_count": sum(1 for player in players if player.get("status") == "alive"),
        "speech_count": sum(1 for event in events if event.get("type") == "speech"),
        "public_speech_count": sum(1 for event in events if event.get("type") == "speech" and event.get("public_speech")),
        "vote_count": sum(1 for event in events if event.get("type") == "vote"),
        "wolf_chat_count": 0,
        "history_event_count": sum(1 for event in events if event.get("type") == "history"),
        "night_kill_count": 0,
        "event_count": len(events),
        "private_action_count": sum(1 for event in events if event.get("type") == "private_action"),
        "eliminated_count": len(eliminated_players(evaluation.get("voting_result", {}))),
    }


def normalize_game_log(raw: dict[str, Any], source_path: Path) -> dict[str, Any]:
    evaluation = raw.get("evaluation", {}) if isinstance(raw.get("evaluation"), dict) else {}
    messages = raw.get("messages", []) if isinstance(raw.get("messages"), list) else []
    game_id = source_path.stem
    players = normalize_players(evaluation)
    events = normalize_events(messages)
    winner = winner_value(evaluation.get("winner"))
    role_counts = count_roles(players)
    metrics = build_metrics(evaluation, players, events)
    timestamps = [as_text(message.get("timestamp")) for message in messages if isinstance(message, dict) and message.get("timestamp")]
    created_at = timestamps[0] if timestamps else ""
    finished_at = timestamps[-1] if timestamps else ""

    return {
        "schema_version": SCHEMA_VERSION,
        "source": SOURCE_NAME,
        "game_family": GAME_FAMILY,
        "source_file": str(source_path),
        "game_id": game_id,
        "created_at": created_at,
        "finished_at": finished_at,
        "winner": winner,
        "source_winner": as_text(evaluation.get("winner")),
        "rounds": 1,
        "phase": "game_over" if winner else "",
        "player_count": len(players),
        "role_counts": role_counts,
        "rules": {
            "game_family": GAME_FAMILY,
            "roles_assigned": evaluation.get("roles_assigned", {}),
            "roles_ground_truth": evaluation.get("roles_ground_truth", {}),
            "role_pool": evaluation.get("role_pool", []),
            "voting_result": evaluation.get("voting_result", {}),
            "eliminated_players": eliminated_players(evaluation.get("voting_result", {})),
        },
        "players": players,
        "events": events,
        "metrics": metrics,
    }


def safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or "game"


def build_index(input_path: Path, output_dir: Path, games: list[dict[str, Any]], errors: list[dict[str, str]]) -> dict[str, Any]:
    winner_counts = Counter(game.get("winner") or "unknown" for game in games)
    return {
        "schema_version": SCHEMA_VERSION,
        "source": SOURCE_NAME,
        "game_family": GAME_FAMILY,
        "generated_at": utc_now(),
        "experiment": {},
        "batch_run": {},
        "input_dir": str(input_path),
        "output_dir": str(output_dir),
        "game_count": len(games),
        "error_count": len(errors),
        "winner_counts": dict(sorted(winner_counts.items())),
        "aggregate_metrics": {
            "player_count": sum(as_int(game.get("player_count")) for game in games),
            "event_count": sum(as_int(game.get("metrics", {}).get("event_count")) for game in games),
            "speech_count": sum(as_int(game.get("metrics", {}).get("speech_count")) for game in games),
            "vote_count": sum(as_int(game.get("metrics", {}).get("vote_count")) for game in games),
            "wolf_chat_count": sum(as_int(game.get("metrics", {}).get("wolf_chat_count")) for game in games),
        },
        "games": games,
        "errors": errors,
    }


def main() -> int:
    args = parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    files = list_input_files(args.input, args.limit)
    games: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for source_path in files:
        try:
            raw = read_json(source_path)
            normalized = normalize_game_log(raw, source_path)
            output_path = args.output / f"{safe_filename(normalized['game_id'])}.json"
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
                    "game_family": GAME_FAMILY,
                }
            )
        except Exception as exc:  # noqa: BLE001 - preserve partial benchmark conversion.
            errors.append({"source_file": str(source_path), "error": str(exc)})

    index = build_index(args.input, args.output, games, errors)
    write_json(args.output / "index.json", index, args.compact)

    if not files:
        print(f"No ONUW logs found in {args.input}. Wrote empty index to {args.output / 'index.json'}.")
    else:
        print(f"Normalized {len(games)} ONUW log(s) into {args.output}.")
        if errors:
            print(f"Failed to normalize {len(errors)} file(s). See {args.output / 'index.json'}.")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
