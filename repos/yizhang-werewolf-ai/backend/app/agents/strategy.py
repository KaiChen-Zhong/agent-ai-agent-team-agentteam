import json
import os
from copy import deepcopy
from pathlib import Path
from typing import Any

from app.config import STRATEGY_PACK_FILE
from app.models.game import Role, WOLF_ROLES


STRATEGY_SCHEMA_VERSION = "agentteam.strategy_pack.v1"

DEFAULT_STRATEGY_PACK: dict[str, Any] = {
    "schema_version": STRATEGY_SCHEMA_VERSION,
    "strategy_id": "baseline",
    "strategy_version": "baseline.v1",
    "prompt_version": "yizhang-agentcontext-current",
    "memory_mode": "long_term_retrieval",
    "description": "Default lightweight strategy pack for reproducible personal and small-team baseline runs.",
    "global_directives": [
        "先基于公开信息和自己的合法私有信息建立判断，再决定发言、投票或技能动作。",
        "公开发言必须给出可复核依据：引用具体发言、票型、死亡、身份声明或座位关系。",
        "避免只喊身份或术语；每个结论至少配一个理由，每个关键行动说明收益和风险。",
        "如果新信息推翻旧判断，先在 inner_thought 说明改判原因，再用 private_note 输出完整新版工作区。",
    ],
    "faction_directives": {
        "werewolf": [
            "明确当前公开身份口径：悍跳、倒钩、冲锋、深水、穿神或穿民都必须有具体收益。",
            "不要把名单外玩家当作确认队友；公开逻辑要模拟闭眼好人视角，避免暴露夜晚信息。",
            "夜晚刀口优先服务胜利条件：屠边局要持续判断清神边还是清民边更可行。",
        ],
        "village": [
            "找狼时同时看发言、票型和行为；单句疑点只作为线索，不直接当结论。",
            "处理身份声明时先核对技能信息是否自洽，再结合站边、投票和死亡顺序判断可信度。",
            "不要把银水、金水或强势发言当成永久免死；持续复核其后续行为。",
        ],
    },
    "role_directives": {
        "seer": [
            "报验人结果、验人理由和警徽流要清晰连续；不要只报结果不盘狼坑。",
            "查杀后观察谁保、谁踩、谁回避评价；金水反水时单独解释你的视角。",
        ],
        "witch": [
            "用药前同时评估轮次、身份暴露风险和是否能验证关键身份。",
            "公开报银水或毒人时必须说明夜晚、目标和心路，避免信息断裂。",
        ],
        "hunter": [
            "不要因为能开枪就跳过推理；开枪目标必须来自公开证据或明确身份矛盾。",
            "被放逐前优先让全场明确你的枪口收益，而不是只用身份威胁。",
        ],
        "villager": [
            "平民的价值是票权和逻辑；发言至少给出一个可被别人验证的身份判断或关系链判断。",
            "必要时可以挡刀或逼身份，但要说明收益，避免无意义乱穿衣服。",
        ],
    },
}


def _read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Strategy pack must be a JSON object: {path}")
    return data


def _strategy_file_from_env() -> Path | None:
    raw = os.getenv("WEREWOLF_STRATEGY_FILE", "").strip()
    return Path(raw) if raw else None


def load_active_strategy_pack() -> dict[str, Any]:
    path = _strategy_file_from_env()
    if path is None and STRATEGY_PACK_FILE.exists():
        path = STRATEGY_PACK_FILE
    if path is None:
        pack = deepcopy(DEFAULT_STRATEGY_PACK)
        pack["source_file"] = "builtin"
        return pack

    if not path.exists():
        raise FileNotFoundError(f"Strategy pack not found: {path}")
    pack = _read_json(path)
    pack.setdefault("schema_version", STRATEGY_SCHEMA_VERSION)
    pack.setdefault("strategy_id", "custom")
    pack.setdefault("strategy_version", "custom")
    pack.setdefault("prompt_version", "custom")
    pack.setdefault("memory_mode", "custom")
    pack["source_file"] = str(path)
    return pack


def strategy_metadata(pack: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": str(pack.get("schema_version") or STRATEGY_SCHEMA_VERSION),
        "strategy_id": str(pack.get("strategy_id") or ""),
        "strategy_version": str(pack.get("strategy_version") or ""),
        "prompt_version": str(pack.get("prompt_version") or ""),
        "memory_mode": str(pack.get("memory_mode") or ""),
        "source_file": str(pack.get("source_file") or ""),
        "description": str(pack.get("description") or ""),
    }


def _as_lines(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _role_directives(pack: dict[str, Any], role: Role) -> list[str]:
    role_map = pack.get("role_directives", {})
    if not isinstance(role_map, dict):
        return []
    lines = _as_lines(role_map.get(role.value))
    if role in WOLF_ROLES:
        lines.extend(_as_lines(role_map.get("werewolf_role")))
    return lines


def _faction_directives(pack: dict[str, Any], role: Role) -> list[str]:
    faction_map = pack.get("faction_directives", {})
    if not isinstance(faction_map, dict):
        return []
    key = "werewolf" if role in WOLF_ROLES else "village"
    return _as_lines(faction_map.get(key))


def render_strategy_pack(pack: dict[str, Any], role: Role) -> str:
    metadata = strategy_metadata(pack)
    lines = [
        "## Active Strategy Pack",
        f"- strategy_id: {metadata['strategy_id']}",
        f"- strategy_version: {metadata['strategy_version']}",
        f"- prompt_version: {metadata['prompt_version']}",
        f"- memory_mode: {metadata['memory_mode']}",
        f"- source_file: {metadata['source_file']}",
    ]
    if metadata["description"]:
        lines.append(f"- description: {metadata['description']}")

    sections = [
        ("Global directives", _as_lines(pack.get("global_directives"))),
        ("Faction directives", _faction_directives(pack, role)),
        ("Role directives", _role_directives(pack, role)),
    ]
    for title, items in sections:
        if not items:
            continue
        lines.append("")
        lines.append(f"### {title}")
        lines.extend(f"- {item}" for item in items)

    return "\n".join(lines)
