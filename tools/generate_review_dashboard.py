#!/usr/bin/env python3
"""Generate a static review dashboard from normalized logs and evaluation output."""

from __future__ import annotations

import argparse
import html
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_INDEX = Path("artifacts/normalized_logs/index.json")
DEFAULT_REPORT = Path("artifacts/evaluation_report/report.json")
DEFAULT_OUTPUT_DIR = Path("artifacts/review_dashboard")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a static Werewolf AgentTeam review dashboard.")
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX, help=f"Normalized index. Default: {DEFAULT_INDEX}")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help=f"Evaluation report JSON. Default: {DEFAULT_REPORT}")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for index.html and dashboard.json. Default: {DEFAULT_OUTPUT_DIR}",
    )
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected object JSON: {path}")
    return data


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def as_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def resolve_path(index_path: Path, raw_path: str) -> Path:
    path = Path(raw_path)
    candidates = [path] if path.is_absolute() else [Path.cwd() / path, index_path.parent / path, index_path.parent / path.name]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def report_game_map(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for item in report.get("game_summaries", []) or []:
        if isinstance(item, dict) and item.get("game_id"):
            result[str(item["game_id"])] = item
    return result


def option_values(games: list[dict[str, Any]], key: str) -> list[str]:
    values = sorted({as_text(game.get(key)) for game in games if as_text(game.get(key))})
    return values


def event_preview(event: dict[str, Any]) -> str:
    for key in ("public_speech", "message", "event", "target", "player"):
        value = as_text(event.get(key)).strip()
        if value:
            return value[:180]
    payload = event.get("payload")
    if isinstance(payload, dict):
        return json.dumps(payload, ensure_ascii=False)[:180]
    return ""


def normalize_event(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "index": as_int(event.get("index")),
        "round": as_int(event.get("round")),
        "phase": as_text(event.get("phase")),
        "type": as_text(event.get("type")),
        "visibility": as_text(event.get("visibility")),
        "actor": as_text(event.get("speaker") or event.get("voter") or event.get("player")),
        "target": as_text(event.get("target") or event.get("kill_target")),
        "text": event_preview(event),
        "private_thought": as_text(event.get("private_thought")),
    }


def normalize_player(player: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": as_text(player.get("name")),
        "role": as_text(player.get("role")),
        "faction": as_text(player.get("faction")),
        "status": as_text(player.get("status")),
        "provider": as_text(player.get("provider")),
        "model": as_text(player.get("model")),
    }


def moment_label(event_type: str) -> str:
    return {
        "night_kill": "夜间击杀",
        "day_elimination": "白天放逐",
        "hunter_revenge": "猎人开枪",
        "vote": "投票",
        "wolf_chat": "狼人夜聊",
        "private_action": "夜间行动",
        "speech": "公开发言",
        "message": "讨论推理",
    }.get(event_type, event_type or "事件")


def moment_importance(event_type: str) -> str:
    if event_type in {"night_kill", "day_elimination", "hunter_revenge", "vote"}:
        return "high"
    if event_type in {"wolf_chat", "private_action"}:
        return "medium"
    return "low"


def moment_summary(event: dict[str, Any]) -> str:
    event_type = as_text(event.get("type"))
    actor = as_text(event.get("actor"))
    target = as_text(event.get("target"))
    text = as_text(event.get("text")).strip()
    private_thought = as_text(event.get("private_thought")).strip()

    if event_type == "vote" and actor:
        return f"{actor} voted {target or 'unknown'}"
    if event_type in {"night_kill", "day_elimination", "hunter_revenge"} and (actor or target):
        subject = target or actor
        return f"{moment_label(event_type)}: {subject}"
    if event_type == "wolf_chat" and target:
        return f"{actor or 'werewolf'} discussed target {target}"
    if text:
        return text[:220]
    if private_thought:
        return private_thought[:220]
    return moment_label(event_type)


def build_key_moments(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    type_counts: Counter[str] = Counter()
    selectable_types = {
        "night_kill",
        "day_elimination",
        "hunter_revenge",
        "vote",
        "wolf_chat",
        "private_action",
        "speech",
        "message",
    }
    soft_limits = {
        "speech": 8,
        "message": 8,
        "private_action": 6,
        "wolf_chat": 6,
    }

    for event in events:
        event_type = as_text(event.get("type"))
        if event_type not in selectable_types:
            continue
        if event_type in soft_limits and type_counts[event_type] >= soft_limits[event_type]:
            continue
        type_counts[event_type] += 1
        candidates.append(
            {
                "event_index": as_int(event.get("index")),
                "round": as_int(event.get("round")),
                "phase": as_text(event.get("phase")),
                "type": event_type,
                "label": moment_label(event_type),
                "importance": moment_importance(event_type),
                "visibility": as_text(event.get("visibility")),
                "actor": as_text(event.get("actor")),
                "target": as_text(event.get("target")),
                "summary": moment_summary(event),
                "private_thought": as_text(event.get("private_thought"))[:260],
            }
        )

    if len(candidates) <= 24:
        return candidates

    importance_score = {"high": 3, "medium": 2, "low": 1}
    selected = sorted(
        candidates,
        key=lambda item: (importance_score.get(as_text(item.get("importance")), 0), -as_int(item.get("event_index"))),
        reverse=True,
    )[:24]
    return sorted(selected, key=lambda item: as_int(item.get("event_index")))


def load_games(index_path: Path, index: dict[str, Any], report: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    games: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    summaries = report_game_map(report)

    for item in index.get("games", []) or []:
        if not isinstance(item, dict):
            continue
        raw_path = as_text(item.get("normalized_file"))
        if not raw_path:
            errors.append({"source": as_text(item.get("game_id"), "unknown"), "error": "missing normalized_file"})
            continue
        path = resolve_path(index_path, raw_path)
        try:
            game = read_json(path)
        except Exception as exc:  # noqa: BLE001 - dashboard should still render partial data.
            errors.append({"source": raw_path, "error": str(exc)})
            continue

        game_id = as_text(game.get("game_id"), path.stem)
        variables = game.get("experiment_variables", {}) if isinstance(game.get("experiment_variables"), dict) else {}
        agent_strategy = game.get("agent_strategy", {}) if isinstance(game.get("agent_strategy"), dict) else {}
        experiment = game.get("experiment", {}) if isinstance(game.get("experiment"), dict) else {}
        metrics = game.get("metrics", {}) if isinstance(game.get("metrics"), dict) else {}
        summary = summaries.get(game_id, {})
        flags = summary.get("flags", []) if isinstance(summary.get("flags"), list) else []
        events = [normalize_event(event) for event in game.get("events", []) if isinstance(event, dict)]

        games.append(
            {
                "game_id": game_id,
                "source": as_text(game.get("source")),
                "normalized_file": str(path),
                "game_family": as_text(game.get("game_family") or summary.get("game_family") or "werewolf"),
                "experiment_id": as_text(experiment.get("experiment_id") or summary.get("experiment_id") or "ad_hoc"),
                "prompt_version": as_text(
                    variables.get("prompt_version") or agent_strategy.get("prompt_version") or summary.get("prompt_version")
                ),
                "strategy_version": as_text(
                    variables.get("strategy_version") or agent_strategy.get("strategy_version") or summary.get("strategy_version")
                ),
                "memory_mode": as_text(
                    variables.get("memory_mode") or agent_strategy.get("memory_mode") or summary.get("memory_mode")
                ),
                "winner": as_text(game.get("winner") or summary.get("winner") or "unknown"),
                "rounds": as_int(game.get("rounds") or summary.get("rounds")),
                "player_count": as_int(game.get("player_count") or summary.get("player_count")),
                "event_count": as_int(metrics.get("event_count") or summary.get("event_count")),
                "speech_count": as_int(metrics.get("speech_count") or summary.get("speech_count")),
                "public_speech_chars": as_int(metrics.get("public_speech_chars") or summary.get("public_speech_chars")),
                "avg_public_speech_chars": float(
                    metrics.get("avg_public_speech_chars") or summary.get("avg_public_speech_chars") or 0
                ),
                "vote_count": as_int(metrics.get("vote_count") or summary.get("vote_count")),
                "vote_participation_rate": float(
                    metrics.get("vote_participation_rate") or summary.get("vote_participation_rate") or 0
                ),
                "wolf_chat_count": as_int(metrics.get("wolf_chat_count") or summary.get("wolf_chat_count")),
                "wolf_chat_participation_rate": float(
                    metrics.get("wolf_chat_participation_rate") or summary.get("wolf_chat_participation_rate") or 0
                ),
                "llm_call_count": as_int(metrics.get("llm_call_count") or summary.get("llm_call_count")),
                "llm_total_tokens": as_int(metrics.get("llm_total_tokens") or summary.get("llm_total_tokens")),
                "llm_avg_latency_ms": float(metrics.get("llm_avg_latency_ms") or summary.get("llm_avg_latency_ms") or 0),
                "public_speech_chars_per_1k_tokens": metrics.get(
                    "public_speech_chars_per_1k_tokens",
                    summary.get("public_speech_chars_per_1k_tokens"),
                ),
                "llm_estimated_cost_usd": metrics.get("llm_estimated_cost_usd", summary.get("llm_estimated_cost_usd")),
                "comparison_eligible": bool(summary.get("comparison_eligible", not flags)),
                "review_priority": as_text(summary.get("review_priority", "low")),
                "review_reasons": summary.get("review_reasons", []) if isinstance(summary.get("review_reasons"), list) else [],
                "flags": flags,
                "role_diagnostics": summary.get("role_diagnostics", {}) if isinstance(summary.get("role_diagnostics"), dict) else {},
                "players": [normalize_player(player) for player in game.get("players", []) if isinstance(player, dict)],
                "events": events,
                "key_moments": build_key_moments(events),
            }
        )

    return games, errors


def build_dashboard_data(index_path: Path, report_path: Path, index: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    games, load_errors = load_games(index_path, index, report)
    flags = sorted({flag for game in games for flag in game.get("flags", [])})
    return {
        "schema_version": "agentteam.review_dashboard.v1",
        "generated_at": utc_now(),
        "source_index": str(index_path),
        "source_report": str(report_path),
        "overview": report.get("overview", {}),
        "readiness": report.get("readiness", {}),
        "role_diagnostics": report.get("role_diagnostics", {}),
        "pricing": report.get("pricing", index.get("pricing", {}) if isinstance(index.get("pricing"), dict) else {}),
        "recommendations": report.get("recommendations", []),
        "experiment": report.get("experiment", {}),
        "batch_run": report.get("batch_run", {}),
        "game_count": len(games),
        "quality_flags": report.get("quality_flags", []),
        "load_errors": load_errors + (report.get("load_errors", []) if isinstance(report.get("load_errors"), list) else []),
        "filters": {
            "experiments": option_values(games, "experiment_id"),
            "families": option_values(games, "game_family"),
            "prompts": option_values(games, "prompt_version"),
            "strategies": option_values(games, "strategy_version"),
            "memory_modes": option_values(games, "memory_mode"),
            "winners": option_values(games, "winner"),
            "flags": flags,
        },
        "games": games,
    }


def render_html(data: dict[str, Any]) -> str:
    data_json = json.dumps(data, ensure_ascii=False)
    escaped_json = html.escape(data_json, quote=False)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Werewolf AgentTeam Review Dashboard</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f7f8fa;
      --surface: #ffffff;
      --surface-2: #eef2f5;
      --text: #1d252d;
      --muted: #5e6b76;
      --line: #d7dee5;
      --accent: #0b6f85;
      --accent-2: #7a5c00;
      --bad: #a43131;
      --good: #227447;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font: 14px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}
    header {{
      background: var(--surface);
      border-bottom: 1px solid var(--line);
      padding: 18px 24px;
    }}
    h1 {{
      margin: 0 0 6px;
      font-size: 24px;
      letter-spacing: 0;
    }}
    h2 {{
      margin: 0 0 12px;
      font-size: 16px;
      letter-spacing: 0;
    }}
    main {{
      display: grid;
      grid-template-columns: minmax(280px, 340px) minmax(0, 1fr);
      gap: 18px;
      padding: 18px 24px 28px;
    }}
    aside, section {{
      min-width: 0;
    }}
    .panel {{
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
      margin-bottom: 16px;
    }}
    .meta {{
      color: var(--muted);
      font-size: 12px;
      overflow-wrap: anywhere;
    }}
    .metrics {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }}
    .metric {{
      background: var(--surface-2);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 10px;
      min-height: 64px;
    }}
    .metric strong {{
      display: block;
      font-size: 20px;
      line-height: 1.1;
    }}
    .metric span {{
      color: var(--muted);
      font-size: 12px;
    }}
    label {{
      display: grid;
      gap: 5px;
      margin-bottom: 10px;
      color: var(--muted);
      font-size: 12px;
      font-weight: 600;
    }}
    select, input {{
      width: 100%;
      min-height: 34px;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 7px 9px;
      background: #fff;
      color: var(--text);
      font: inherit;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 8px;
      overflow: hidden;
    }}
    th, td {{
      border-bottom: 1px solid var(--line);
      padding: 9px 10px;
      text-align: left;
      vertical-align: top;
    }}
    th {{
      background: var(--surface-2);
      font-size: 12px;
      color: var(--muted);
      white-space: nowrap;
    }}
    tr[data-selected="true"] {{
      outline: 2px solid var(--accent);
      outline-offset: -2px;
    }}
    button {{
      min-height: 32px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: #fff;
      color: var(--text);
      cursor: pointer;
      font: inherit;
      padding: 6px 10px;
    }}
    button.primary {{
      background: var(--accent);
      color: #fff;
      border-color: var(--accent);
    }}
    .toolbar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 10px;
      flex-wrap: wrap;
    }}
    .tagline {{
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
    }}
    .tag {{
      display: inline-flex;
      align-items: center;
      min-height: 22px;
      border-radius: 999px;
      background: var(--surface-2);
      color: var(--muted);
      padding: 2px 8px;
      font-size: 12px;
      max-width: 100%;
    }}
    .flag {{
      color: var(--bad);
      background: #f8e9e9;
    }}
    .winner-village {{ color: var(--good); font-weight: 700; }}
    .winner-werewolf {{ color: var(--bad); font-weight: 700; }}
    .detail-grid {{
      display: grid;
      grid-template-columns: minmax(180px, 280px) minmax(0, 1fr);
      gap: 14px;
    }}
    .scroll {{
      max-height: 520px;
      overflow: auto;
      border: 1px solid var(--line);
      border-radius: 8px;
    }}
    .empty {{
      border: 1px dashed var(--line);
      border-radius: 8px;
      padding: 18px;
      color: var(--muted);
      background: var(--surface);
    }}
    @media (max-width: 900px) {{
      main, .detail-grid {{
        grid-template-columns: 1fr;
      }}
      header, main {{
        padding-left: 14px;
        padding-right: 14px;
      }}
    }}
  </style>
</head>
<body>
  <script id="dashboard-data" type="application/json">{escaped_json}</script>
  <header>
    <h1>Werewolf AgentTeam Review Dashboard</h1>
    <div class="meta" id="header-meta"></div>
  </header>
  <main>
    <aside>
      <div class="panel">
        <h2>Overview</h2>
        <div class="metrics" id="metrics"></div>
      </div>
      <div class="panel">
        <h2>Filters</h2>
        <label>Search<input id="search" type="search" placeholder="game, model, player, flag"></label>
        <label>Game Family<select id="family"></select></label>
        <label>Experiment<select id="experiment"></select></label>
        <label>Prompt<select id="prompt"></select></label>
        <label>Strategy<select id="strategy"></select></label>
        <label>Memory<select id="memory"></select></label>
        <label>Winner<select id="winner"></select></label>
        <label>Flag<select id="flag"></select></label>
        <button id="reset">Reset</button>
      </div>
      <div class="panel">
        <h2>Recommendations</h2>
        <div id="recommendations" class="meta"></div>
      </div>
    </aside>
    <section>
      <div class="toolbar">
        <div>
          <h2>Games</h2>
          <div class="meta" id="result-count"></div>
        </div>
        <button class="primary" id="flagged-only">Flagged Only</button>
      </div>
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>Game</th>
              <th>Experiment</th>
              <th>Winner</th>
              <th>Events</th>
              <th>Versions</th>
              <th>Flags</th>
            </tr>
          </thead>
          <tbody id="game-table"></tbody>
        </table>
      </div>
      <div class="panel" id="detail-panel">
        <h2>Selected Game</h2>
        <div id="game-detail" class="empty">No game selected.</div>
      </div>
    </section>
  </main>
  <script>
    const DATA = JSON.parse(document.getElementById('dashboard-data').textContent);
    const state = {{ selectedGameId: null, flaggedOnly: false }};
    const fields = ['family', 'experiment', 'prompt', 'strategy', 'memory', 'winner', 'flag'];

    function byId(id) {{ return document.getElementById(id); }}
    function text(value) {{ return value === undefined || value === null || value === '' ? '-' : String(value); }}
    function formatCost(value) {{ return value === undefined || value === null || value === '' ? '-' : `$${{Number(value).toFixed(6)}}`; }}
    function clsWinner(winner) {{ return winner === 'village' ? 'winner-village' : winner === 'werewolf' ? 'winner-werewolf' : ''; }}
    function escapeHtml(value) {{
      return text(value).replace(/[&<>"']/g, ch => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[ch]));
    }}
    function tags(items, extraClass='') {{
      if (!items || items.length === 0) return '<span class="tag">-</span>';
      return items.map(item => `<span class="tag ${{extraClass}}">${{escapeHtml(item)}}</span>`).join(' ');
    }}
    function optionList(id, values) {{
      const el = byId(id);
      el.innerHTML = '<option value="">All</option>' + values.map(value => `<option>${{escapeHtml(value)}}</option>`).join('');
    }}
    function renderMeta() {{
      byId('header-meta').textContent = `Generated ${{DATA.generated_at}} from ${{DATA.source_index}} and ${{DATA.source_report}}`;
    }}
    function renderMetrics() {{
      const overview = DATA.overview || {{}};
      const metrics = [
        ['Games', DATA.game_count || 0],
        ['Completed', text(DATA.batch_run?.summary?.completed ?? DATA.game_count ?? 0)],
        ['Eligible', text(DATA.readiness?.comparison_eligible_games)],
        ['Review high', text(DATA.readiness?.high_priority_review_games)],
        ['Avg rounds', text(overview.avg_rounds)],
        ['Avg speeches', text(overview.avg_speeches_per_game)],
        ['Speech chars', text(overview.total_public_speech_chars)],
        ['Chars / 1k tok', text(overview.avg_public_speech_chars_per_1k_tokens)],
        ['Avg votes', text(overview.avg_votes_per_game)],
        ['Vote part.', overview.avg_vote_participation_rate ? `${{overview.avg_vote_participation_rate}}%` : '-'],
        ['LLM calls', text(overview.total_llm_calls)],
        ['LLM tokens', text(overview.total_llm_tokens)],
        ['LLM latency', overview.avg_llm_latency_ms ? `${{overview.avg_llm_latency_ms}} ms` : '-'],
        ['LLM cost', formatCost(overview.estimated_llm_cost_usd)],
        ['Seer checks', text(DATA.role_diagnostics?.seer?.check_count)],
        ['Seer wolf hits', text(DATA.role_diagnostics?.seer?.wolf_hit_count)],
        ['Witch actions', text(DATA.role_diagnostics?.witch?.night_action_count)],
        ['Hunter shots', text(DATA.role_diagnostics?.hunter?.shot_count)],
        ['Sample', text(overview.sample_size_note)]
      ];
      byId('metrics').innerHTML = metrics.map(([label, value]) => `<div class="metric"><strong>${{escapeHtml(value)}}</strong><span>${{escapeHtml(label)}}</span></div>`).join('');
    }}
    function renderRecommendations() {{
      const items = DATA.recommendations || [];
      byId('recommendations').innerHTML = items.length ? '<ul>' + items.map(item => `<li>${{escapeHtml(item)}}</li>`).join('') + '</ul>' : 'No recommendations.';
    }}
    function initFilters() {{
      optionList('experiment', DATA.filters?.experiments || []);
      optionList('family', DATA.filters?.families || []);
      optionList('prompt', DATA.filters?.prompts || []);
      optionList('strategy', DATA.filters?.strategies || []);
      optionList('memory', DATA.filters?.memory_modes || []);
      optionList('winner', DATA.filters?.winners || []);
      optionList('flag', DATA.filters?.flags || []);
      byId('reset').addEventListener('click', () => {{
        byId('search').value = '';
        fields.forEach(id => byId(id).value = '');
        state.flaggedOnly = false;
        state.selectedGameId = null;
        byId('flagged-only').textContent = 'Flagged Only';
        render();
      }});
      byId('flagged-only').addEventListener('click', () => {{
        state.flaggedOnly = !state.flaggedOnly;
        byId('flagged-only').textContent = state.flaggedOnly ? 'All Games' : 'Flagged Only';
        render();
      }});
      byId('search').addEventListener('input', render);
      fields.forEach(id => byId(id).addEventListener('change', render));
    }}
    function searchBlob(game) {{
      const players = (game.players || []).map(p => `${{p.name}} ${{p.role}} ${{p.provider}} ${{p.model}}`).join(' ');
      const flags = (game.flags || []).join(' ');
      const roleDiagnostics = JSON.stringify(game.role_diagnostics || {{}});
      return `${{game.game_id}} ${{game.game_family}} ${{game.experiment_id}} ${{game.prompt_version}} ${{game.strategy_version}} ${{game.memory_mode}} ${{game.winner}} ${{players}} ${{flags}} ${{roleDiagnostics}}`.toLowerCase();
    }}
    function filteredGames() {{
      const q = byId('search').value.trim().toLowerCase();
      return (DATA.games || []).filter(game => {{
        if (state.flaggedOnly && (!game.flags || game.flags.length === 0)) return false;
        if (q && !searchBlob(game).includes(q)) return false;
        if (byId('family').value && game.game_family !== byId('family').value) return false;
        if (byId('experiment').value && game.experiment_id !== byId('experiment').value) return false;
        if (byId('prompt').value && game.prompt_version !== byId('prompt').value) return false;
        if (byId('strategy').value && game.strategy_version !== byId('strategy').value) return false;
        if (byId('memory').value && game.memory_mode !== byId('memory').value) return false;
        if (byId('winner').value && game.winner !== byId('winner').value) return false;
        if (byId('flag').value && !(game.flags || []).includes(byId('flag').value)) return false;
        return true;
      }});
    }}
    function renderGames(games) {{
      byId('result-count').textContent = `${{games.length}} of ${{DATA.games?.length || 0}} games`;
      if (games.length === 0) {{
        byId('game-table').innerHTML = '<tr><td colspan="6" class="meta">No games match the current filters.</td></tr>';
        renderDetail(null);
        return;
      }}
      if (!state.selectedGameId || !games.some(game => game.game_id === state.selectedGameId)) {{
        state.selectedGameId = games[0].game_id;
      }}
      byId('game-table').innerHTML = games.map(game => `
        <tr data-game-id="${{escapeHtml(game.game_id)}}" data-selected="${{game.game_id === state.selectedGameId}}">
          <td><button data-open="${{escapeHtml(game.game_id)}}">${{escapeHtml(game.game_id)}}</button><div class="meta">${{escapeHtml(game.normalized_file)}}</div></td>
          <td>${{escapeHtml(game.game_family || '-')}}<div class="meta">${{escapeHtml(game.experiment_id || 'ad_hoc')}}</div></td>
          <td class="${{clsWinner(game.winner)}}">${{escapeHtml(game.winner)}}</td>
          <td>${{game.event_count}} events<br><span class="meta">${{game.speech_count}} speech / ${{game.public_speech_chars || 0}} chars / ${{game.vote_count}} vote</span><br><span class="meta">${{game.wolf_chat_count}} wolf / ${{game.vote_participation_rate || 0}}% vote part.</span><br><span class="meta">${{game.llm_call_count || 0}} llm / ${{game.llm_total_tokens || 0}} tokens / ${{text(game.public_speech_chars_per_1k_tokens)}} chars-1k / ${{formatCost(game.llm_estimated_cost_usd)}}</span></td>
          <td>${{tags([game.prompt_version || 'prompt:-', game.strategy_version || 'strategy:-', game.memory_mode || 'memory:-'])}}</td>
          <td>${{tags([game.comparison_eligible ? 'eligible' : 'hold', game.review_priority || 'low'])}} ${{tags(game.flags || [], 'flag')}}</td>
        </tr>`).join('');
      document.querySelectorAll('[data-open]').forEach(button => {{
        button.addEventListener('click', event => {{
          state.selectedGameId = event.currentTarget.getAttribute('data-open');
          render();
        }});
      }});
      renderDetail(games.find(game => game.game_id === state.selectedGameId));
    }}
    function renderPlayers(players) {{
      if (!players || players.length === 0) return '<div class="empty">No players.</div>';
      return `<table><thead><tr><th>Name</th><th>Role</th><th>Faction</th><th>Status</th><th>Model</th></tr></thead><tbody>${{players.map(p => `<tr><td>${{escapeHtml(p.name)}}</td><td>${{escapeHtml(p.role)}}</td><td>${{escapeHtml(p.faction)}}</td><td>${{escapeHtml(p.status)}}</td><td>${{escapeHtml(p.provider)}} / ${{escapeHtml(p.model)}}</td></tr>`).join('')}}</tbody></table>`;
    }}
    function renderEvents(events) {{
      if (!events || events.length === 0) return '<div class="empty">No events.</div>';
      return `<div class="scroll"><table><thead><tr><th>#</th><th>Round</th><th>Phase</th><th>Type</th><th>Actor</th><th>Target</th><th>Text</th></tr></thead><tbody>${{events.map(e => `<tr><td>${{e.index}}</td><td>${{e.round}}</td><td>${{escapeHtml(e.phase)}}</td><td>${{escapeHtml(e.type)}}</td><td>${{escapeHtml(e.actor)}}</td><td>${{escapeHtml(e.target)}}</td><td>${{escapeHtml(e.text)}}${{e.private_thought ? `<div class="meta">private: ${{escapeHtml(e.private_thought).slice(0, 180)}}</div>` : ''}}</td></tr>`).join('')}}</tbody></table></div>`;
    }}
    function renderKeyMoments(moments) {{
      if (!moments || moments.length === 0) return '<div class="empty">No key moments.</div>';
      return `<div class="scroll"><table><thead><tr><th>#</th><th>Round</th><th>Phase</th><th>Moment</th><th>Actor</th><th>Summary</th></tr></thead><tbody>${{moments.map(m => `<tr><td>${{m.event_index}}</td><td>${{m.round}}</td><td>${{escapeHtml(m.phase)}}</td><td>${{escapeHtml(m.label)}}<div class="meta">${{escapeHtml(m.importance)}}</div></td><td>${{escapeHtml(m.actor)}}${{m.target ? `<div class="meta">target: ${{escapeHtml(m.target)}}</div>` : ''}}</td><td>${{escapeHtml(m.summary)}}${{m.private_thought ? `<div class="meta">private: ${{escapeHtml(m.private_thought).slice(0, 180)}}</div>` : ''}}</td></tr>`).join('')}}</tbody></table></div>`;
    }}
    function renderRoleDiagnostics(diagnostics) {{
      diagnostics = diagnostics || {{}};
      const seer = diagnostics.seer || {{}};
      const witch = diagnostics.witch || {{}};
      const hunter = diagnostics.hunter || {{}};
      const seerChecks = (seer.checks || []).slice(0, 4).map(item => {{
        const result = item.is_wolf === true ? 'wolf' : item.is_wolf === false ? 'good' : 'unknown';
        return `${{item.seer || '-'}} checked ${{item.target || '-'}}: ${{result}}`;
      }}).join('; ');
      const witchActions = (witch.actions || []).slice(0, 4).map(item => `${{item.witch || '-'}} r${{item.round || '-'}}: ${{item.skill_info || '-'}}`).join('; ');
      const hunterShots = (hunter.shots || []).slice(0, 4).map(item => `${{item.hunter || '-'}} shot ${{item.target || '-'}} (${{item.target_faction || '-'}})`).join('; ');
      return `<table><thead><tr><th>Role</th><th>Players</th><th>Counts</th><th>Evidence</th></tr></thead><tbody>
        <tr><td>seer</td><td>${{escapeHtml((seer.players || []).join(', ') || '-')}}</td><td>${{seer.wolf_hit_count || 0}} wolf hits / ${{seer.check_count || 0}} checks</td><td>${{escapeHtml(seerChecks || '-')}}</td></tr>
        <tr><td>witch</td><td>${{escapeHtml((witch.players || []).join(', ') || '-')}}</td><td>${{witch.night_action_count || 0}} actions / ${{witch.poison_used_count || 0}} poison / ${{witch.save_used_count || 0}} saves</td><td>${{escapeHtml(witchActions || '-')}}</td></tr>
        <tr><td>hunter</td><td>${{escapeHtml((hunter.players || []).join(', ') || '-')}}</td><td>${{hunter.wolf_shot_count || 0}} wolf shots / ${{hunter.shot_count || 0}} shots</td><td>${{escapeHtml(hunterShots || '-')}}</td></tr>
      </tbody></table>`;
    }}
    function renderDetail(game) {{
      if (!game) {{
        byId('game-detail').className = 'empty';
        byId('game-detail').textContent = DATA.game_count ? 'No game selected.' : 'No normalized games are available yet.';
        return;
      }}
      byId('game-detail').className = '';
      byId('game-detail').innerHTML = `
        <div class="tagline">
          ${{tags([game.game_family || 'family:-', game.experiment_id || 'ad_hoc', game.prompt_version || 'prompt:-', game.strategy_version || 'strategy:-', game.memory_mode || 'memory:-'])}}
          ${{tags(game.flags || [], 'flag')}}
        </div>
        <p class="meta">Winner: <span class="${{clsWinner(game.winner)}}">${{escapeHtml(game.winner)}}</span> / rounds: ${{game.rounds}} / players: ${{game.player_count}} / gate: ${{game.comparison_eligible ? 'eligible' : 'hold'}} / review: ${{escapeHtml(game.review_priority || 'low')}} / speech chars: ${{game.public_speech_chars || 0}} / vote participation: ${{game.vote_participation_rate || 0}}% / cost: ${{formatCost(game.llm_estimated_cost_usd)}}</p>
        <div class="detail-grid">
          <div>
            <h2>Players</h2>
            ${{renderPlayers(game.players)}}
            <h2>Role Diagnostics</h2>
            ${{renderRoleDiagnostics(game.role_diagnostics)}}
          </div>
          <div>
            <h2>Key Moments</h2>
            ${{renderKeyMoments(game.key_moments)}}
            <h2>Events</h2>
            ${{renderEvents(game.events)}}
          </div>
        </div>`;
    }}
    function render() {{
      renderGames(filteredGames());
    }}
    renderMeta();
    renderMetrics();
    renderRecommendations();
    initFilters();
    render();
  </script>
</body>
</html>
"""


def main() -> int:
    args = parse_args()
    if not args.index.exists():
        print(f"Missing normalized index: {args.index}")
        return 1
    if not args.report.exists():
        print(f"Missing evaluation report: {args.report}")
        return 1

    index = read_json(args.index)
    report = read_json(args.report)
    data = build_dashboard_data(args.index, args.report, index, report)
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "dashboard.json", data)
    write_text(args.output / "index.html", render_html(data))
    print(f"Generated review dashboard: {args.output / 'index.html'}")
    print(f"Generated review data: {args.output / 'dashboard.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
