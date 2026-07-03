#!/usr/bin/env python3
"""Generate evaluation reports from normalized Werewolf AgentTeam logs."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REPORT_SCHEMA_VERSION = "agentteam.evaluation_report.v1"
DEFAULT_INDEX = Path("artifacts/normalized_logs/index.json")
DEFAULT_OUTPUT_DIR = Path("artifacts/evaluation_report")
KNOWN_WINNERS = {"werewolf", "village", "draw"}
COMPARISON_BLOCKING_FLAGS = {
    "missing_or_unknown_winner",
    "no_events",
    "no_speeches",
    "no_votes",
    "missing_finished_at",
    "missing_provider_metadata",
    "missing_model_metadata",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate evaluation reports from normalized game logs.")
    parser.add_argument(
        "--index",
        type=Path,
        default=DEFAULT_INDEX,
        help=f"Normalized log index. Default: {DEFAULT_INDEX}",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for report.md and report.json. Default: {DEFAULT_OUTPUT_DIR}",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=12,
        help="Maximum rows for player and model/provider tables. Default: 12",
    )
    parser.add_argument(
        "--min-games-for-confidence",
        type=int,
        default=10,
        help="Sample-size threshold used for data readiness notes. Default: 10",
    )
    parser.add_argument(
        "--batch-run",
        type=Path,
        help="Optional batch run JSON. Adds experiment metadata to report output.",
    )
    parser.add_argument(
        "--pricing",
        type=Path,
        help="Accepted for evaluate-mainline compatibility; pricing is applied during normalization.",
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
    data["_report_batch_run_file"] = str(path)
    return data


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def as_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def pct(part: int | float, total: int | float) -> float:
    if not total:
        return 0.0
    return round(100.0 * float(part) / float(total), 2)


def avg(values: list[int | float]) -> float:
    if not values:
        return 0.0
    return round(sum(values) / len(values), 2)


def resolve_log_path(index_path: Path, raw_path: str) -> Path:
    path = Path(raw_path)
    candidates = []
    if path.is_absolute():
        candidates.append(path)
    else:
        candidates.extend(
            [
                Path.cwd() / path,
                index_path.parent / path,
                index_path.parent / path.name,
            ]
        )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0] if candidates else path


def new_group_stats() -> dict[str, Any]:
    return {
        "player_games": 0,
        "wins": 0,
        "survivals": 0,
        "speech_count": 0,
        "public_speech_chars": 0,
        "votes_cast": 0,
        "votes_received": 0,
        "wolf_chat_count": 0,
        "night_deaths": 0,
        "day_eliminations": 0,
    }


def add_player_to_stats(stats: dict[str, Any], player: dict[str, Any], events: list[dict[str, Any]], winner: str) -> None:
    name = as_text(player.get("name"), "unknown")
    faction = as_text(player.get("faction"), "unknown")
    player_events = [event for event in events if event.get("speaker") == name]
    speech_events = [event for event in player_events if event.get("type") == "speech"]
    vote_events = [event for event in events if event.get("type") == "vote" and event.get("voter") == name]
    votes_received = [event for event in events if event.get("type") == "vote" and event.get("target") == name]
    wolf_chat_events = [event for event in player_events if event.get("type") == "wolf_chat"]
    night_deaths = [event for event in events if event.get("type") == "night_kill" and event.get("player") == name]
    day_eliminations = [event for event in events if event.get("type") == "day_elimination" and event.get("player") == name]

    stats["player_games"] += 1
    stats["wins"] += int(winner in KNOWN_WINNERS and faction == winner)
    stats["survivals"] += int(player.get("status") == "alive")
    stats["speech_count"] += len(speech_events)
    stats["public_speech_chars"] += sum(len(as_text(event.get("public_speech")).strip()) for event in speech_events)
    stats["votes_cast"] += len(vote_events)
    stats["votes_received"] += len(votes_received)
    stats["wolf_chat_count"] += len(wolf_chat_events)
    stats["night_deaths"] += len(night_deaths)
    stats["day_eliminations"] += len(day_eliminations)


def finalize_group_stats(name: str, stats: dict[str, Any]) -> dict[str, Any]:
    player_games = as_int(stats.get("player_games"))
    speech_count = as_int(stats.get("speech_count"))
    return {
        "name": name,
        "player_games": player_games,
        "wins": as_int(stats.get("wins")),
        "win_rate": pct(as_int(stats.get("wins")), player_games),
        "survivals": as_int(stats.get("survivals")),
        "survival_rate": pct(as_int(stats.get("survivals")), player_games),
        "speech_count": speech_count,
        "avg_speeches_per_player_game": round(speech_count / player_games, 2) if player_games else 0.0,
        "avg_public_speech_chars": round(as_int(stats.get("public_speech_chars")) / speech_count, 2)
        if speech_count
        else 0.0,
        "votes_cast": as_int(stats.get("votes_cast")),
        "avg_votes_cast": round(as_int(stats.get("votes_cast")) / player_games, 2) if player_games else 0.0,
        "votes_received": as_int(stats.get("votes_received")),
        "wolf_chat_count": as_int(stats.get("wolf_chat_count")),
        "night_deaths": as_int(stats.get("night_deaths")),
        "day_eliminations": as_int(stats.get("day_eliminations")),
    }


def sort_group_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda row: (-as_int(row.get("player_games")), -float(row.get("win_rate", 0.0)), row["name"]))


def build_game_gate(summary: dict[str, Any]) -> dict[str, Any]:
    flags = summary.get("flags", []) if isinstance(summary.get("flags"), list) else []
    blocking = [flag for flag in flags if flag in COMPARISON_BLOCKING_FLAGS]
    cautions: list[str] = []

    if as_int(summary.get("llm_error_count")) > 0:
        cautions.append("llm_errors")
    if as_int(summary.get("speech_count")) > 0 and as_float(summary.get("avg_public_speech_chars")) < 12:
        cautions.append("short_public_speeches")
    if (
        as_int(summary.get("player_count")) >= 5
        and as_int(summary.get("vote_count")) > 0
        and as_float(summary.get("vote_participation_rate")) < 50
    ):
        cautions.append("low_vote_participation")
    if as_int(summary.get("llm_total_tokens")) > 0 and as_int(summary.get("public_speech_chars")) == 0:
        cautions.append("tokens_without_public_speech")

    if blocking:
        priority = "high"
    elif cautions:
        priority = "medium"
    else:
        priority = "low"

    return {
        "comparison_eligible": not blocking,
        "review_priority": priority,
        "blocking_reasons": blocking,
        "caution_reasons": cautions,
        "review_reasons": blocking + cautions,
    }


def player_by_name(game: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        as_text(player.get("name")): player
        for player in game.get("players", []) or []
        if isinstance(player, dict) and as_text(player.get("name"))
    }


def players_with_role(game: dict[str, Any], role: str) -> list[str]:
    return [
        as_text(player.get("name"))
        for player in game.get("players", []) or []
        if isinstance(player, dict) and as_text(player.get("role")) == role and as_text(player.get("name"))
    ]


def event_payload(event: dict[str, Any]) -> dict[str, Any]:
    payload = event.get("payload", {})
    return payload if isinstance(payload, dict) else {}


def history_payload_events(events: list[dict[str, Any]], event_type: str) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for event in events:
        if event.get("type") != "history":
            continue
        payload = event_payload(event)
        if as_text(payload.get("type") or event.get("event")) == event_type:
            matches.append(event)
    return matches


def death_records(events: list[dict[str, Any]], players: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen: set[tuple[int, str, str]] = set()
    for event in events:
        player = ""
        phase = as_text(event.get("phase"))
        source = as_text(event.get("type"))
        if event.get("type") == "history":
            payload = event_payload(event)
            if as_text(payload.get("type") or event.get("event")) != "death":
                continue
            player = as_text(payload.get("player"))
            phase = as_text(payload.get("phase") or phase)
            source = "history.death"
        elif event.get("type") in {"night_kill", "day_elimination"}:
            player = as_text(event.get("player"))
        else:
            continue
        if not player:
            continue
        round_number = as_int(event.get("round"))
        key = (round_number, phase, player)
        if key in seen:
            continue
        seen.add(key)
        player_info = players.get(player, {})
        records.append(
            {
                "round": round_number,
                "phase": phase,
                "player": player,
                "role": as_text(player_info.get("role")),
                "faction": as_text(player_info.get("faction")),
                "source": source,
            }
        )
    return records


def seer_diagnostics(game: dict[str, Any], events: list[dict[str, Any]], players: dict[str, dict[str, Any]]) -> dict[str, Any]:
    seers = players_with_role(game, "seer")
    deaths = death_records(events, players)
    checks: list[dict[str, Any]] = []
    for event in history_payload_events(events, "seer_check"):
        payload = event_payload(event)
        checker = as_text(payload.get("player"))
        target = as_text(payload.get("target"))
        target_info = players.get(target, {})
        raw_is_wolf = payload.get("is_wolf")
        is_wolf = raw_is_wolf if isinstance(raw_is_wolf, bool) else None
        target_deaths = [death for death in deaths if death.get("player") == target]
        checks.append(
            {
                "round": as_int(payload.get("round"), as_int(event.get("round"))),
                "seer": checker,
                "target": target,
                "target_role": as_text(target_info.get("role")),
                "target_faction": as_text(target_info.get("faction")),
                "is_wolf": is_wolf,
                "wolf_hit": is_wolf is True,
                "known_good": is_wolf is False,
                "target_dead_by_end": bool(target_deaths),
                "target_day_eliminated": any(death.get("phase") in {"vote", "day_vote"} for death in target_deaths),
            }
        )
    wolf_hits = sum(1 for item in checks if item["wolf_hit"])
    return {
        "players": seers,
        "player_count": len(seers),
        "check_count": len(checks),
        "wolf_hit_count": wolf_hits,
        "known_good_count": sum(1 for item in checks if item["known_good"]),
        "wolf_hit_rate": pct(wolf_hits, len(checks)),
        "checks": checks,
    }


def witch_diagnostics(game: dict[str, Any], events: list[dict[str, Any]], players: dict[str, dict[str, Any]]) -> dict[str, Any]:
    witches = players_with_role(game, "witch")
    actions: list[dict[str, Any]] = []
    for event in events:
        speaker = as_text(event.get("speaker"))
        phase = as_text(event.get("phase"))
        skill_info = as_text(event.get("skill_info"))
        witch_skill_info = any(text in skill_info for text in ("毒", "解药", "狼刀目标", "救"))
        if event.get("type") != "speech" or (speaker not in witches and "witch" not in phase):
            continue
        if "witch" not in phase and not witch_skill_info:
            continue
        if not skill_info:
            continue
        poison_mentioned = "毒" in skill_info
        poison_used = poison_mentioned and not any(text in skill_info for text in ("没有使用毒药", "未使用毒药", "不使用毒药", "不用毒"))
        save_mentioned = any(text in skill_info for text in ("救", "解药"))
        save_used = save_mentioned and not any(text in skill_info for text in ("没有使用解药", "未使用解药", "不救"))
        actions.append(
            {
                "round": as_int(event.get("round")),
                "witch": speaker,
                "phase": phase,
                "skill_info": skill_info,
                "poison_mentioned": poison_mentioned,
                "poison_used": poison_used,
                "save_mentioned": save_mentioned,
                "save_used": save_used,
            }
        )
    deaths = death_records(events, players)
    return {
        "players": witches,
        "player_count": len(witches),
        "night_action_count": len(actions),
        "poison_used_count": sum(1 for item in actions if item["poison_used"]),
        "no_poison_count": sum(1 for item in actions if item["poison_mentioned"] and not item["poison_used"]),
        "save_used_count": sum(1 for item in actions if item["save_used"]),
        "death_count": sum(1 for death in deaths if death.get("player") in witches),
        "actions": actions[:8],
    }


def hunter_diagnostics(game: dict[str, Any], events: list[dict[str, Any]], players: dict[str, dict[str, Any]]) -> dict[str, Any]:
    hunters = players_with_role(game, "hunter")
    deaths = death_records(events, players)
    shots: list[dict[str, Any]] = []
    for event in events:
        payload = event_payload(event)
        event_type = as_text(payload.get("type") or event.get("type") or event.get("event"))
        skill_info = as_text(event.get("skill_info"))
        is_shot = event_type in {"hunter_revenge", "hunter_shot"} or "开枪" in skill_info
        if not is_shot:
            continue
        hunter = as_text(event.get("speaker") or payload.get("player") or payload.get("hunter"))
        target = as_text(event.get("target") or payload.get("target") or payload.get("killed") or payload.get("victim"))
        target_info = players.get(target, {})
        shots.append(
            {
                "round": as_int(event.get("round") or payload.get("round")),
                "hunter": hunter,
                "target": target,
                "target_role": as_text(target_info.get("role")),
                "target_faction": as_text(target_info.get("faction")),
                "target_was_wolf": as_text(target_info.get("faction")) == "werewolf",
                "source": event_type,
            }
        )
    wolf_shots = sum(1 for item in shots if item["target_was_wolf"])
    return {
        "players": hunters,
        "player_count": len(hunters),
        "death_count": sum(1 for death in deaths if death.get("player") in hunters),
        "shot_count": len(shots),
        "wolf_shot_count": wolf_shots,
        "wolf_shot_rate": pct(wolf_shots, len(shots)),
        "shots": shots,
    }


def role_diagnostics(game: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    players = player_by_name(game)
    return {
        "seer": seer_diagnostics(game, events, players),
        "witch": witch_diagnostics(game, events, players),
        "hunter": hunter_diagnostics(game, events, players),
    }


def compact_role_diagnostics(diagnostics: dict[str, Any]) -> str:
    seer = diagnostics.get("seer", {}) if isinstance(diagnostics.get("seer"), dict) else {}
    witch = diagnostics.get("witch", {}) if isinstance(diagnostics.get("witch"), dict) else {}
    hunter = diagnostics.get("hunter", {}) if isinstance(diagnostics.get("hunter"), dict) else {}
    parts = [
        f"seer {as_int(seer.get('wolf_hit_count'))}/{as_int(seer.get('check_count'))}",
        f"witch actions {as_int(witch.get('night_action_count'))}",
        f"hunter shots {as_int(hunter.get('wolf_shot_count'))}/{as_int(hunter.get('shot_count'))}",
    ]
    return "; ".join(parts)


def aggregate_role_diagnostics(game_summaries: list[dict[str, Any]]) -> dict[str, Any]:
    seer_checks = 0
    seer_wolf_hits = 0
    seer_known_good = 0
    witch_actions = 0
    witch_poison = 0
    witch_no_poison = 0
    witch_saves = 0
    witch_deaths = 0
    hunter_deaths = 0
    hunter_shots = 0
    hunter_wolf_shots = 0
    role_presence = {"seer_games": 0, "witch_games": 0, "hunter_games": 0}

    for summary in game_summaries:
        diagnostics = summary.get("role_diagnostics", {})
        if not isinstance(diagnostics, dict):
            continue
        seer = diagnostics.get("seer", {}) if isinstance(diagnostics.get("seer"), dict) else {}
        witch = diagnostics.get("witch", {}) if isinstance(diagnostics.get("witch"), dict) else {}
        hunter = diagnostics.get("hunter", {}) if isinstance(diagnostics.get("hunter"), dict) else {}
        role_presence["seer_games"] += int(as_int(seer.get("player_count")) > 0)
        role_presence["witch_games"] += int(as_int(witch.get("player_count")) > 0)
        role_presence["hunter_games"] += int(as_int(hunter.get("player_count")) > 0)
        seer_checks += as_int(seer.get("check_count"))
        seer_wolf_hits += as_int(seer.get("wolf_hit_count"))
        seer_known_good += as_int(seer.get("known_good_count"))
        witch_actions += as_int(witch.get("night_action_count"))
        witch_poison += as_int(witch.get("poison_used_count"))
        witch_no_poison += as_int(witch.get("no_poison_count"))
        witch_saves += as_int(witch.get("save_used_count"))
        witch_deaths += as_int(witch.get("death_count"))
        hunter_deaths += as_int(hunter.get("death_count"))
        hunter_shots += as_int(hunter.get("shot_count"))
        hunter_wolf_shots += as_int(hunter.get("wolf_shot_count"))

    return {
        **role_presence,
        "seer": {
            "check_count": seer_checks,
            "wolf_hit_count": seer_wolf_hits,
            "known_good_count": seer_known_good,
            "wolf_hit_rate": pct(seer_wolf_hits, seer_checks),
        },
        "witch": {
            "night_action_count": witch_actions,
            "poison_used_count": witch_poison,
            "no_poison_count": witch_no_poison,
            "save_used_count": witch_saves,
            "death_count": witch_deaths,
        },
        "hunter": {
            "death_count": hunter_deaths,
            "shot_count": hunter_shots,
            "wolf_shot_count": hunter_wolf_shots,
            "wolf_shot_rate": pct(hunter_wolf_shots, hunter_shots),
        },
    }


def summarize_game(game: dict[str, Any], log_path: Path) -> dict[str, Any]:
    events = game.get("events", []) if isinstance(game.get("events"), list) else []
    metrics = game.get("metrics", {}) if isinstance(game.get("metrics"), dict) else {}
    winner = as_text(game.get("winner"), "unknown") or "unknown"
    flags: list[str] = []

    if winner not in KNOWN_WINNERS:
        flags.append("missing_or_unknown_winner")
    if not events:
        flags.append("no_events")
    if as_int(metrics.get("speech_count")) == 0:
        flags.append("no_speeches")
    if as_int(metrics.get("vote_count")) == 0 and as_int(game.get("player_count")) >= 5:
        flags.append("no_votes")
    if not game.get("finished_at"):
        flags.append("missing_finished_at")
    if all(not player.get("provider") for player in game.get("players", []) if isinstance(player, dict)):
        flags.append("missing_provider_metadata")
    if all(not player.get("model") for player in game.get("players", []) if isinstance(player, dict)):
        flags.append("missing_model_metadata")

    experiment = game.get("experiment", {}) if isinstance(game.get("experiment"), dict) else {}
    variables = game.get("experiment_variables", {}) if isinstance(game.get("experiment_variables"), dict) else {}
    agent_strategy = game.get("agent_strategy", {}) if isinstance(game.get("agent_strategy"), dict) else {}

    summary = {
        "game_id": as_text(game.get("game_id"), log_path.stem),
        "normalized_file": str(log_path),
        "source": as_text(game.get("source"), "unknown"),
        "game_family": as_text(game.get("game_family"), "werewolf"),
        "experiment_id": as_text(experiment.get("experiment_id"), ""),
        "prompt_version": as_text(variables.get("prompt_version") or agent_strategy.get("prompt_version"), ""),
        "strategy_version": as_text(variables.get("strategy_version") or agent_strategy.get("strategy_version"), ""),
        "memory_mode": as_text(variables.get("memory_mode") or agent_strategy.get("memory_mode"), ""),
        "winner": winner,
        "rounds": as_int(game.get("rounds")),
        "phase": as_text(game.get("phase")),
        "player_count": as_int(game.get("player_count")),
        "event_count": as_int(metrics.get("event_count", len(events))),
        "speech_count": as_int(metrics.get("speech_count")),
        "public_speech_chars": as_int(metrics.get("public_speech_chars")),
        "avg_public_speech_chars": as_float(metrics.get("avg_public_speech_chars")),
        "avg_speeches_per_player": as_float(metrics.get("avg_speeches_per_player")),
        "vote_count": as_int(metrics.get("vote_count")),
        "unique_voter_count": as_int(metrics.get("unique_voter_count")),
        "vote_participation_rate": as_float(metrics.get("vote_participation_rate")),
        "avg_votes_per_player": as_float(metrics.get("avg_votes_per_player")),
        "max_votes_received": as_int(metrics.get("max_votes_received")),
        "top_vote_target": as_text(metrics.get("top_vote_target"), ""),
        "wolf_chat_count": as_int(metrics.get("wolf_chat_count")),
        "wolf_chat_speaker_count": as_int(metrics.get("wolf_chat_speaker_count")),
        "wolf_chat_participation_rate": as_float(metrics.get("wolf_chat_participation_rate")),
        "history_event_count": as_int(metrics.get("history_event_count")),
        "llm_call_count": as_int(metrics.get("llm_call_count")),
        "llm_success_count": as_int(metrics.get("llm_success_count")),
        "llm_error_count": as_int(metrics.get("llm_error_count")),
        "llm_prompt_tokens": as_int(metrics.get("llm_prompt_tokens")),
        "llm_completion_tokens": as_int(metrics.get("llm_completion_tokens")),
        "llm_total_tokens": as_int(metrics.get("llm_total_tokens")),
        "llm_total_latency_ms": as_float(metrics.get("llm_total_latency_ms")),
        "llm_avg_latency_ms": as_float(metrics.get("llm_avg_latency_ms")),
        "llm_calls_per_speech": as_float(metrics.get("llm_calls_per_speech")),
        "llm_tokens_per_public_speech_char": metrics.get("llm_tokens_per_public_speech_char"),
        "public_speech_chars_per_1k_tokens": metrics.get("public_speech_chars_per_1k_tokens"),
        "llm_estimated_cost_usd": metrics.get("llm_estimated_cost_usd"),
        "llm_cost_available_count": as_int(metrics.get("llm_cost_available_count")),
        "role_counts": game.get("role_counts", {}) if isinstance(game.get("role_counts"), dict) else {},
        "role_diagnostics": role_diagnostics(game, events),
        "flags": flags,
    }
    summary.update(build_game_gate(summary))
    return summary


def load_games(index_path: Path, index: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    games = []
    errors = []
    for item in index.get("games", []) or []:
        if not isinstance(item, dict):
            continue
        raw_path = as_text(item.get("normalized_file"))
        if not raw_path:
            errors.append({"source": as_text(item.get("game_id"), "unknown"), "error": "missing normalized_file"})
            continue
        log_path = resolve_log_path(index_path, raw_path)
        try:
            game = read_json(log_path)
            game["_report_normalized_file"] = str(log_path)
            games.append(game)
        except Exception as exc:  # noqa: BLE001 - keep report generation useful with partial data.
            errors.append({"source": raw_path, "error": str(exc)})
    return games, errors


def build_readiness(game_summaries: list[dict[str, Any]], min_games: int) -> dict[str, Any]:
    game_count = len(game_summaries)
    completed_game_count = sum(1 for summary in game_summaries if summary.get("winner") in KNOWN_WINNERS)
    eligible_games = [summary for summary in game_summaries if summary.get("comparison_eligible")]
    high_priority = [summary for summary in game_summaries if summary.get("review_priority") == "high"]
    medium_priority = [summary for summary in game_summaries if summary.get("review_priority") == "medium"]
    reason_counts = Counter(
        reason
        for summary in game_summaries
        for reason in (summary.get("review_reasons", []) if isinstance(summary.get("review_reasons"), list) else [])
    )

    if game_count == 0:
        status = "no_data"
        decision = "collect_games"
    elif len(eligible_games) >= min_games:
        status = "ready_for_comparison"
        decision = "comparison_allowed"
    elif completed_game_count >= min_games and len(eligible_games) < min_games:
        status = "needs_review"
        decision = "review_or_rerun_before_comparison"
    else:
        status = "smoke_only"
        decision = "collect_more_games_before_comparison"

    return {
        "status": status,
        "decision": decision,
        "required_completed_games": min_games,
        "game_count": game_count,
        "completed_game_count": completed_game_count,
        "comparison_eligible_games": len(eligible_games),
        "comparison_ineligible_games": game_count - len(eligible_games),
        "high_priority_review_games": len(high_priority),
        "medium_priority_review_games": len(medium_priority),
        "top_review_reasons": [
            {"reason": reason, "count": count} for reason, count in reason_counts.most_common(8)
        ],
        "comparison_eligible_game_ids": [summary["game_id"] for summary in eligible_games],
        "high_priority_review_game_ids": [summary["game_id"] for summary in high_priority],
    }


def build_recommendations(
    game_count: int,
    completed_game_count: int,
    quality_flags: list[dict[str, Any]],
    min_games: int,
    readiness: dict[str, Any],
) -> list[str]:
    recommendations: list[str] = []
    if game_count == 0:
        recommendations.append("Run several mainline games, then rerun normalization and evaluation.")
        recommendations.append("Keep provider and model metadata populated so future model comparisons are meaningful.")
        return recommendations

    eligible_count = as_int(readiness.get("comparison_eligible_games"))
    if completed_game_count < min_games:
        recommendations.append(f"Collect at least {min_games} completed games before treating win-rate differences as meaningful.")
    if eligible_count < min_games:
        recommendations.append(
            f"Only {eligible_count} game(s) are comparison-eligible; review high-priority samples or rerun before A/B decisions."
        )
    if any(flag["flag"] == "missing_provider_metadata" for flag in quality_flags):
        recommendations.append("Fill provider metadata for every player before comparing providers.")
    if any(flag["flag"] == "missing_model_metadata" for flag in quality_flags):
        recommendations.append("Fill model metadata for every player before comparing models.")
    if any(flag["flag"] in {"no_speeches", "no_votes", "no_events"} for flag in quality_flags):
        recommendations.append("Inspect flagged games before using them in benchmark comparisons.")
    if readiness.get("status") == "ready_for_comparison" and not recommendations:
        recommendations.append("Use this report as the baseline before adding framework adapters or prompt changes.")
    return recommendations


def quality_flag_summary(game_summaries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[str]] = defaultdict(list)
    for game in game_summaries:
        for flag in game.get("flags", []):
            grouped[flag].append(game["game_id"])
    return [{"flag": flag, "count": len(game_ids), "game_ids": game_ids} for flag, game_ids in sorted(grouped.items())]


def analyze(
    index_path: Path,
    index: dict[str, Any],
    games: list[dict[str, Any]],
    load_errors: list[dict[str, str]],
    min_games: int,
    batch_run: dict[str, Any] | None = None,
) -> dict[str, Any]:
    generated_at = utc_now()
    game_summaries: list[dict[str, Any]] = []
    winner_counts: Counter[str] = Counter()
    rounds: list[int] = []
    event_counts: list[int] = []
    speech_counts: list[int] = []
    public_speech_chars: list[int] = []
    avg_public_speech_chars: list[float] = []
    avg_speeches_per_player: list[float] = []
    vote_counts: list[int] = []
    vote_participation_rates: list[float] = []
    avg_votes_per_player: list[float] = []
    wolf_chat_counts: list[int] = []
    wolf_chat_participation_rates: list[float] = []
    llm_call_counts: list[int] = []
    llm_total_tokens: list[int] = []
    llm_avg_latencies: list[float] = []
    llm_calls_per_speech_values: list[float] = []
    speech_chars_per_1k_token_values: list[float] = []
    tokens_per_speech_char_values: list[float] = []
    llm_total_latency_ms = 0.0
    llm_estimated_cost_values: list[float] = []

    role_stats: dict[str, dict[str, Any]] = defaultdict(new_group_stats)
    faction_stats: dict[str, dict[str, Any]] = defaultdict(new_group_stats)
    provider_stats: dict[str, dict[str, Any]] = defaultdict(new_group_stats)
    model_stats: dict[str, dict[str, Any]] = defaultdict(new_group_stats)
    player_stats: dict[str, dict[str, Any]] = defaultdict(new_group_stats)

    for game in games:
        normalized_file = as_text(game.get("_report_normalized_file")) or as_text(game.get("game_id"), "game")
        log_path = Path(normalized_file)
        summary = summarize_game(game, log_path)
        game_summaries.append(summary)

        winner = summary["winner"]
        winner_counts[winner] += 1
        rounds.append(summary["rounds"])
        event_counts.append(summary["event_count"])
        speech_counts.append(summary["speech_count"])
        public_speech_chars.append(summary["public_speech_chars"])
        if summary["avg_public_speech_chars"]:
            avg_public_speech_chars.append(summary["avg_public_speech_chars"])
        if summary["avg_speeches_per_player"]:
            avg_speeches_per_player.append(summary["avg_speeches_per_player"])
        vote_counts.append(summary["vote_count"])
        if summary["vote_participation_rate"]:
            vote_participation_rates.append(summary["vote_participation_rate"])
        if summary["avg_votes_per_player"]:
            avg_votes_per_player.append(summary["avg_votes_per_player"])
        wolf_chat_counts.append(summary["wolf_chat_count"])
        if summary["wolf_chat_participation_rate"]:
            wolf_chat_participation_rates.append(summary["wolf_chat_participation_rate"])
        llm_call_counts.append(summary["llm_call_count"])
        llm_total_tokens.append(summary["llm_total_tokens"])
        llm_total_latency_ms += summary["llm_total_latency_ms"]
        if summary["llm_avg_latency_ms"]:
            llm_avg_latencies.append(summary["llm_avg_latency_ms"])
        if summary["llm_calls_per_speech"]:
            llm_calls_per_speech_values.append(summary["llm_calls_per_speech"])
        if summary["public_speech_chars_per_1k_tokens"] is not None:
            speech_chars_per_1k_token_values.append(as_float(summary["public_speech_chars_per_1k_tokens"]))
        if summary["llm_tokens_per_public_speech_char"] is not None:
            tokens_per_speech_char_values.append(as_float(summary["llm_tokens_per_public_speech_char"]))
        if summary["llm_estimated_cost_usd"] is not None:
            llm_estimated_cost_values.append(as_float(summary["llm_estimated_cost_usd"]))

        events = game.get("events", []) if isinstance(game.get("events"), list) else []
        for player in game.get("players", []) or []:
            if not isinstance(player, dict):
                continue
            name = as_text(player.get("name"), "unknown") or "unknown"
            role = as_text(player.get("role"), "unknown") or "unknown"
            faction = as_text(player.get("faction"), "unknown") or "unknown"
            provider = as_text(player.get("provider"), "unknown") or "unknown"
            model = as_text(player.get("model"), "unknown") or "unknown"
            provider_model = f"{provider}/{model}"

            add_player_to_stats(role_stats[role], player, events, winner)
            add_player_to_stats(faction_stats[faction], player, events, winner)
            add_player_to_stats(provider_stats[provider], player, events, winner)
            add_player_to_stats(model_stats[provider_model], player, events, winner)
            add_player_to_stats(player_stats[name], player, events, winner)

    completed_game_count = sum(1 for summary in game_summaries if summary["winner"] in KNOWN_WINNERS)
    quality_flags = quality_flag_summary(game_summaries)
    readiness = build_readiness(game_summaries, min_games)
    recommendations = build_recommendations(len(games), completed_game_count, quality_flags, min_games, readiness)
    role_diagnostic_summary = aggregate_role_diagnostics(game_summaries)

    batch_run = batch_run or {}
    experiment = batch_run.get("experiment", {}) if isinstance(batch_run.get("experiment"), dict) else {}
    if not experiment and isinstance(index.get("experiment"), dict):
        experiment = index.get("experiment", {})

    experiment_counts = Counter(summary.get("experiment_id") or "ad_hoc" for summary in game_summaries)

    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "generated_at": generated_at,
        "source_index": str(index_path),
        "experiment": experiment,
        "batch_run": {
            "run_id": batch_run.get("run_id", index.get("batch_run", {}).get("run_id", "") if isinstance(index.get("batch_run"), dict) else ""),
            "batch_run_file": batch_run.get("_report_batch_run_file", index.get("batch_run", {}).get("batch_run_file", "") if isinstance(index.get("batch_run"), dict) else ""),
            "generated_at": batch_run.get("generated_at", index.get("batch_run", {}).get("generated_at", "") if isinstance(index.get("batch_run"), dict) else ""),
            "template_id": batch_run.get("template_id", index.get("batch_run", {}).get("template_id", "") if isinstance(index.get("batch_run"), dict) else ""),
            "requested_games": batch_run.get("requested_games", index.get("batch_run", {}).get("requested_games", 0) if isinstance(index.get("batch_run"), dict) else 0),
            "summary": batch_run.get("summary", index.get("batch_run", {}).get("summary", {}) if isinstance(index.get("batch_run"), dict) else {}),
        },
        "experiment_counts": dict(sorted(experiment_counts.items())),
        "pricing": index.get("pricing", {}) if isinstance(index.get("pricing"), dict) else {},
        "normalized_schema_version": index.get("schema_version", ""),
        "normalized_generated_at": index.get("generated_at", ""),
        "game_count": len(games),
        "completed_game_count": completed_game_count,
        "load_error_count": len(load_errors),
        "readiness": readiness,
        "overview": {
            "winner_counts": dict(sorted(winner_counts.items())),
            "completed_game_rate": pct(completed_game_count, len(games)),
            "avg_rounds": avg(rounds),
            "avg_events_per_game": avg(event_counts),
            "avg_speeches_per_game": avg(speech_counts),
            "total_public_speech_chars": sum(public_speech_chars),
            "avg_public_speech_chars": avg(avg_public_speech_chars),
            "avg_speeches_per_player": avg(avg_speeches_per_player),
            "avg_votes_per_game": avg(vote_counts),
            "avg_vote_participation_rate": avg(vote_participation_rates),
            "avg_votes_per_player": avg(avg_votes_per_player),
            "avg_wolf_chats_per_game": avg(wolf_chat_counts),
            "avg_wolf_chat_participation_rate": avg(wolf_chat_participation_rates),
            "avg_llm_calls_per_game": avg(llm_call_counts),
            "total_llm_calls": sum(llm_call_counts),
            "total_llm_tokens": sum(llm_total_tokens),
            "avg_llm_tokens_per_game": avg(llm_total_tokens),
            "total_llm_latency_ms": round(llm_total_latency_ms, 2),
            "avg_llm_latency_ms": avg(llm_avg_latencies),
            "avg_llm_calls_per_speech": avg(llm_calls_per_speech_values),
            "avg_public_speech_chars_per_1k_tokens": avg(speech_chars_per_1k_token_values),
            "avg_llm_tokens_per_public_speech_char": avg(tokens_per_speech_char_values),
            "estimated_llm_cost_usd": round(sum(llm_estimated_cost_values), 6) if llm_estimated_cost_values else None,
            "llm_cost_available_games": len(llm_estimated_cost_values),
            "sample_size_note": "sufficient" if completed_game_count >= min_games else "insufficient",
        },
        "role_diagnostics": role_diagnostic_summary,
        "faction_summary": sort_group_rows(
            [finalize_group_stats(name, stats) for name, stats in faction_stats.items()]
        ),
        "role_summary": sort_group_rows([finalize_group_stats(name, stats) for name, stats in role_stats.items()]),
        "provider_summary": sort_group_rows(
            [finalize_group_stats(name, stats) for name, stats in provider_stats.items()]
        ),
        "model_summary": sort_group_rows([finalize_group_stats(name, stats) for name, stats in model_stats.items()]),
        "player_summary": sort_group_rows([finalize_group_stats(name, stats) for name, stats in player_stats.items()]),
        "game_summaries": sorted(game_summaries, key=lambda item: item["game_id"]),
        "quality_flags": quality_flags,
        "load_errors": load_errors,
        "recommendations": recommendations,
    }


def table(headers: list[str], rows: list[list[Any]]) -> str:
    if not rows:
        return "_No data._"
    output = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        output.append("| " + " | ".join(as_text(value) for value in row) + " |")
    return "\n".join(output)


def render_group_table(rows: list[dict[str, Any]], limit: int) -> str:
    return table(
        [
            "Name",
            "Player-Games",
            "Win Rate",
            "Survival Rate",
            "Avg Speeches",
            "Avg Speech Chars",
            "Votes Cast",
            "Votes Received",
            "Wolf Chats",
        ],
        [
            [
                row["name"],
                row["player_games"],
                f"{row['win_rate']}%",
                f"{row['survival_rate']}%",
                row["avg_speeches_per_player_game"],
                row["avg_public_speech_chars"],
                row["votes_cast"],
                row["votes_received"],
                row["wolf_chat_count"],
            ]
            for row in rows[:limit]
        ],
    )


def render_role_diagnostics_table(diagnostics: dict[str, Any]) -> str:
    seer = diagnostics.get("seer", {}) if isinstance(diagnostics.get("seer"), dict) else {}
    witch = diagnostics.get("witch", {}) if isinstance(diagnostics.get("witch"), dict) else {}
    hunter = diagnostics.get("hunter", {}) if isinstance(diagnostics.get("hunter"), dict) else {}
    return table(
        ["Role", "Games Present", "Primary Count", "Positive Count", "Rate", "Notes"],
        [
            [
                "seer",
                diagnostics.get("seer_games", 0),
                f"{as_int(seer.get('check_count'))} checks",
                f"{as_int(seer.get('wolf_hit_count'))} wolf hits",
                f"{as_float(seer.get('wolf_hit_rate'))}%",
                f"{as_int(seer.get('known_good_count'))} known-good checks",
            ],
            [
                "witch",
                diagnostics.get("witch_games", 0),
                f"{as_int(witch.get('night_action_count'))} night actions",
                f"{as_int(witch.get('poison_used_count'))} poison uses",
                "-",
                f"{as_int(witch.get('save_used_count'))} saves, {as_int(witch.get('no_poison_count'))} no-poison actions, {as_int(witch.get('death_count'))} deaths",
            ],
            [
                "hunter",
                diagnostics.get("hunter_games", 0),
                f"{as_int(hunter.get('shot_count'))} shots",
                f"{as_int(hunter.get('wolf_shot_count'))} wolf shots",
                f"{as_float(hunter.get('wolf_shot_rate'))}%",
                f"{as_int(hunter.get('death_count'))} hunter deaths",
            ],
        ],
    )


def render_report(report: dict[str, Any], output_dir: Path, top: int) -> str:
    overview = report["overview"]
    readiness = report.get("readiness", {})
    experiment = report.get("experiment", {})
    batch_run = report.get("batch_run", {})
    pricing = report.get("pricing", {})
    experiment_id = experiment.get("experiment_id", "") if isinstance(experiment, dict) else ""
    batch_summary = batch_run.get("summary", {}) if isinstance(batch_run, dict) else {}
    pricing_file = pricing.get("pricing_file", "") if isinstance(pricing, dict) else ""
    game_rows = [
        [
            game["game_id"],
            game.get("game_family", "") or "-",
            game.get("experiment_id", "") or "-",
            game.get("prompt_version", "") or "-",
            game.get("strategy_version", "") or "-",
            game.get("memory_mode", "") or "-",
            game["winner"],
            game["rounds"],
            game["player_count"],
            game["event_count"],
            game["speech_count"],
            game["public_speech_chars"],
            game["avg_public_speech_chars"],
            game["vote_count"],
            f"{game['vote_participation_rate']}%",
            game["wolf_chat_count"],
            f"{game['wolf_chat_participation_rate']}%",
            game["llm_call_count"],
            game["llm_total_tokens"],
            game["public_speech_chars_per_1k_tokens"] if game["public_speech_chars_per_1k_tokens"] is not None else "-",
            game["llm_avg_latency_ms"],
            game["llm_estimated_cost_usd"] if game["llm_estimated_cost_usd"] is not None else "-",
            compact_role_diagnostics(game.get("role_diagnostics", {})),
            "yes" if game.get("comparison_eligible") else "no",
            game.get("review_priority", "-"),
            ", ".join(game["flags"]) or "-",
        ]
        for game in report["game_summaries"][:top]
    ]
    quality_rows = [
        [item["flag"], item["count"], ", ".join(item["game_ids"][:top])]
        for item in report["quality_flags"]
    ]

    return f"""# Werewolf AgentTeam Evaluation Report

Generated at: `{report['generated_at']}`

Source index: `{report['source_index']}`

JSON report: `{output_dir / 'report.json'}`

## Experiment

- Experiment id: {experiment_id or "ad_hoc"}
- Description: {experiment.get('description', '') if isinstance(experiment, dict) else ''}
- Config file: `{experiment.get('config_file', '') if isinstance(experiment, dict) else ''}`
- Batch run: `{batch_run.get('batch_run_file', '') if isinstance(batch_run, dict) else ''}`
- Batch summary: {json.dumps(batch_summary, ensure_ascii=False)}
- Variables: {json.dumps(experiment.get('variables', {}) if isinstance(experiment, dict) else {}, ensure_ascii=False)}
- Experiment counts: {json.dumps(report.get('experiment_counts', {}), ensure_ascii=False)}

## Executive Summary

- Normalized games: {report['game_count']}
- Completed games: {report['completed_game_count']} ({overview['completed_game_rate']}%)
- Winner counts: {json.dumps(overview['winner_counts'], ensure_ascii=False)}
- Average rounds: {overview['avg_rounds']}
- Average events per game: {overview['avg_events_per_game']}
- Average speeches per game: {overview['avg_speeches_per_game']}
- Total public speech chars: {overview['total_public_speech_chars']}
- Average public speech chars: {overview['avg_public_speech_chars']}
- Average speeches per player-game: {overview['avg_speeches_per_player']}
- Average votes per game: {overview['avg_votes_per_game']}
- Average vote participation: {overview['avg_vote_participation_rate']}%
- Average votes per player-game: {overview['avg_votes_per_player']}
- Average wolf chat participation: {overview['avg_wolf_chat_participation_rate']}%
- Total LLM calls: {overview['total_llm_calls']}
- Total LLM tokens: {overview['total_llm_tokens']}
- Average LLM latency: {overview['avg_llm_latency_ms']} ms
- Average LLM calls per speech: {overview['avg_llm_calls_per_speech']}
- Average public speech chars per 1k tokens: {overview['avg_public_speech_chars_per_1k_tokens']}
- Average LLM tokens per public speech char: {overview['avg_llm_tokens_per_public_speech_char']}
- Estimated LLM cost: {overview['estimated_llm_cost_usd'] if overview['estimated_llm_cost_usd'] is not None else '-'}
- LLM cost available games: {overview['llm_cost_available_games']}
- Pricing file: `{pricing_file}`
- Sample size: {overview['sample_size_note']}

## Readiness Gate

- Status: {readiness.get('status', '-')}
- Decision: {readiness.get('decision', '-')}
- Required completed games: {readiness.get('required_completed_games', 0)}
- Comparison-eligible games: {readiness.get('comparison_eligible_games', 0)}
- Comparison-ineligible games: {readiness.get('comparison_ineligible_games', 0)}
- High-priority review games: {readiness.get('high_priority_review_games', 0)}
- Medium-priority review games: {readiness.get('medium_priority_review_games', 0)}
- Top review reasons: {json.dumps(readiness.get('top_review_reasons', []), ensure_ascii=False)}

## Recommendations

{chr(10).join(f"- {item}" for item in report['recommendations'])}

## Faction Summary

{render_group_table(report['faction_summary'], top)}

## Role Summary

{render_group_table(report['role_summary'], top)}

## Key Role Diagnostics

{render_role_diagnostics_table(report.get('role_diagnostics', {}))}

## Provider Summary

{render_group_table(report['provider_summary'], top)}

## Model Summary

{render_group_table(report['model_summary'], top)}

## Player Summary

{render_group_table(report['player_summary'], top)}

## Game Details

{table(['Game', 'Family', 'Experiment', 'Prompt', 'Strategy', 'Memory', 'Winner', 'Rounds', 'Players', 'Events', 'Speeches', 'Speech Chars', 'Avg Speech Chars', 'Votes', 'Vote Participation', 'Wolf Chats', 'Wolf Chat Participation', 'LLM Calls', 'LLM Tokens', 'Speech Chars / 1k Tokens', 'Avg LLM Latency', 'LLM Cost', 'Role Diagnostics', 'Eligible', 'Review Priority', 'Flags'], game_rows)}

## Quality Flags

{table(['Flag', 'Count', 'Games'], quality_rows)}

## Load Errors

{table(['Source', 'Error'], [[item.get('source', ''), item.get('error', '')] for item in report['load_errors']])}
"""


def main() -> int:
    args = parse_args()
    if not args.index.exists():
        print(f"Missing normalized index: {args.index}")
        print("Run ./scripts/normalize-mainline-logs.sh first.")
        return 1

    index = read_json(args.index)
    batch_run = read_optional_json(args.batch_run)
    games, load_errors = load_games(args.index, index)
    report = analyze(args.index, index, games, load_errors, args.min_games_for_confidence, batch_run)

    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "report.json", report)
    write_text(args.output / "report.md", render_report(report, args.output, max(1, args.top)))

    print(f"Generated evaluation report: {args.output / 'report.md'}")
    print(f"Generated evaluation data: {args.output / 'report.json'}")
    return 1 if load_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
