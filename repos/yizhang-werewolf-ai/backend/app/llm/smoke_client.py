import json
import re
from hashlib import sha256

from .base import LLMClient, LLMResponse


class SmokeClient(LLMClient):
    """Deterministic local client for end-to-end smoke runs without external API keys."""

    async def chat(
        self,
        messages: list[dict],
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        json_mode: bool = False,
    ) -> LLMResponse:
        prompt = "\n".join(str(message.get("content", "")) for message in messages)
        user_prompt = self._latest_user_prompt(messages)
        payload = self._structured_payload(prompt, user_prompt)
        content = json.dumps(payload, ensure_ascii=False)
        prompt_tokens = max(1, len(prompt) // 4)
        completion_tokens = max(1, len(content) // 4)
        return LLMResponse(
            content=content,
            usage={
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
            model=model or "smoke-local",
        )

    def _latest_user_prompt(self, messages: list[dict]) -> str:
        for message in reversed(messages):
            if message.get("role") == "user":
                return str(message.get("content", ""))
        return ""

    def _structured_payload(self, prompt: str, user_prompt: str) -> dict:
        if "provider_connectivity_test" in user_prompt:
            return {
                "ok": True,
                "message": "Smoke Local provider test passed.",
            }

        if '"reflection"' in user_prompt and "role_summary_update" in user_prompt:
            return {
                "reflection": "Smoke Local 复盘：本局仅用于验证流程，不沉淀真实策略质量判断。",
                "key_moments": ["完成一局 smoke 对局并进入赛后复盘流程。"],
                "strategy_updates": ["Smoke 样本只能用于管线检查，真实策略更新必须来自真实 provider 对局。"],
                "useful_takeaways": ["确认日志、评测、归档和索引链路可运行。"],
                "role_summary_update": {
                    "strengths": [],
                    "pitfalls": ["不要把 smoke 行为当作模型能力。"],
                    "signals_to_watch": ["真实 baseline 仍需检查发言质量、投票参与和角色行动。"],
                    "role_tips": [],
                },
            }

        current_player = self._current_player(prompt)
        candidates = self._candidate_names(user_prompt or prompt, current_player)
        target = self._stable_pick(candidates, prompt)
        action = self._action(user_prompt, target)
        speech = self._public_speech(user_prompt, current_player, target)
        return {
            "inner_thought": "Smoke Local 按固定规则输出，用于验证主线流程、日志、评测和复盘链路。",
            "public_speech": speech,
            "private_note": f"身份工作区：smoke 模式记录；当前优先关注 {target or '票型'}。",
            "delete_notes": [],
            "action": action,
        }

    def _current_player(self, prompt: str) -> str:
        match = re.search(r"你是\s*([^，,\n]+)", prompt)
        if match:
            return match.group(1).strip()
        return "我"

    def _candidate_names(self, prompt: str, current_player: str) -> list[str]:
        candidate_lines = [
            r"当前可投候选人/PK候选人[:：]\s*([^\n。]+)",
            r"当前可投目标[:：]\s*([^\n。]+)",
            r"可投目标[:：]\s*([^\n。]+)",
            r"平票目标[:：]\s*([^\n。]+)",
            r"可移交目标[:：]\s*([^\n。]+)",
            r"可选目标[:：]\s*([^\n。]+)",
            r"除你之外的存活玩家[:：]\s*([^\n。]+)",
            r"存活玩家[:：]\s*([^\n。]+)",
        ]
        for pattern in candidate_lines:
            match = re.search(pattern, prompt)
            if match:
                names = self._split_names(match.group(1), current_player)
                if names:
                    return names

        seat_names = re.findall(r"^\s*\d+\.\s*([^\s，,。]+)", prompt, flags=re.MULTILINE)
        names = [name for name in seat_names if name and name != current_player]
        return names

    def _split_names(self, raw: str, current_player: str) -> list[str]:
        cleaned = raw.replace("、", ",").replace("，", ",").replace("/", ",")
        names: list[str] = []
        for item in cleaned.split(","):
            name = item.strip().strip("。.;；:：")
            if not name or name in {"无", "暂无", "none", "null", current_player}:
                continue
            if name not in names:
                names.append(name)
        return names

    def _stable_pick(self, candidates: list[str], prompt: str) -> str:
        if not candidates:
            return ""
        digest = sha256(prompt.encode("utf-8")).digest()
        return candidates[digest[0] % len(candidates)]

    def _action(self, prompt: str, target: str) -> dict | None:
        if "run_for_sheriff" in prompt:
            return {"run_for_sheriff": False}
        if "transfer_badge_target" in prompt:
            return {"transfer_badge_target": target or None}
        if "shoot_target" in prompt:
            return {"shoot_target": target or None}
        if "vote_target" in prompt:
            return {"vote_target": target or "abstain"}
        if "kill_target" in prompt:
            return {"kill_target": target or None}
        if "protect_target" in prompt:
            return {"protect_target": target or None}
        if "use_save" in prompt or "poison_target" in prompt:
            return {"use_save": False, "poison_target": None}
        if "check_target" in prompt:
            return {"check_target": target or None}
        return None

    def _public_speech(self, prompt: str, current_player: str, target: str) -> str:
        if "夜晚" in prompt or "第 " in prompt and " 夜" in prompt:
            return ""
        if "wolf_team_private_chat" in prompt:
            return f"Smoke 计划：先统一刀口 {target or '外置位'}，白天观察票型。"
        if "投票" in prompt:
            return f"我按当前 smoke 票型先投 {target or 'abstain'}，后续看发言修正。"
        if "遗言" in prompt:
            return "这是 smoke 遗言：请根据发言、票型和死亡顺序继续排坑。"
        return f"{current_player} smoke 发言：我先给出可复盘观点，重点观察 {target or '后置位'} 的发言和投票。"
