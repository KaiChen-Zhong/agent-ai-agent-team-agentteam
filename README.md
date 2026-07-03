# Werewolf AgentTeam Lab

面向个人和小团队的狼人杀多智能体协作与博弈实验台。

这个仓库不是从零重写一个多智能体框架，而是把可运行的狼人杀游戏系统、LLM Agent 决策、批量实验、日志归一化、评估报告和复盘 UI 串成一条本地优先的实战链路。目标是用真实对局数据迭代 Agent 策略，而不是停留在框架 demo。

## 当前能力

- 9 人猎人板子狼人杀对局：夜间行动、白天发言、投票、淘汰、胜负判定。
- 多 LLM Provider：支持 OpenAI-compatible、Claude-compatible、本地兼容接口，以及无 key 的 Smoke Local 测试 Provider。
- Agent 决策链：角色私有信息、公开历史、长期记忆、策略包、结构化输出解析。
- 批量采样：canary、baseline、candidate A/B 实验配置，支持中断恢复。
- 成本与稳定性 guard：调用次数、token、timeout、provider preflight、模型 JSON 输出测试。
- 日志归一化：把原始游戏日志转换为稳定的 `agentteam.normalized_game.v1`。
- 评估报告：胜负、发言、投票、LLM 调用、质量 flags、comparison readiness。
- Review Center：静态复盘 dashboard 和产品内 `/review` 页面，用于人工标注和复核。
- 小团队交接包：生成项目状态、run plan、报告索引和可分享 handoff bundle。

## 目录结构

```text
.
├── repos/yizhang-werewolf-ai/     # 主线可运行产品：FastAPI backend + React/Vite frontend
├── scripts/                       # 一键运行、配置、采样、评估、归档脚本
├── tools/                         # 批处理、归一化、评估、dashboard、gate 检查工具
├── configs/                       # 示例配置、策略包、实验模板
└── docs/                          # 路线图、实验说明、日志 schema、复盘流程
```

大型第三方参考仓库和本地运行产物没有提交到 GitHub。相关选型和路线见 [docs/PRACTICAL_ROUTE.md](docs/PRACTICAL_ROUTE.md)。

## 快速启动

安装后端依赖：

```bash
cd repos/yizhang-werewolf-ai/backend
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

安装前端依赖：

```bash
cd repos/yizhang-werewolf-ai/frontend
npm install
```

从仓库根目录启动主线系统：

```bash
./scripts/run-mainline.sh
```

默认地址：

- Frontend: `http://127.0.0.1:5173`
- Backend API: `http://127.0.0.1:8000/api`
- Review Center: `http://127.0.0.1:5173/review`

## 配置模型 Provider

不要提交真实 key。先复制示例配置：

```bash
mkdir -p repos/yizhang-werewolf-ai/backend/data
cp configs/yizhang-settings.example.json repos/yizhang-werewolf-ai/backend/data/settings.json
```

推荐用环境变量写入真实 key：

```bash
MAINLINE_API_KEY="replace-with-your-key" ./scripts/configure-mainline-provider.sh \
  --name "OpenAI Compatible" \
  --provider-type openai_compatible \
  --base-url "https://api.openai.com/v1" \
  --models "gpt-4.1-mini" \
  --api-key-env MAINLINE_API_KEY \
  --set-default
```

也可以先用无 key 的 Smoke Local 检查本地流程：

```bash
./scripts/install-smoke-provider.sh
./scripts/run-local-smoke-review-cycle.sh
```

Smoke 只验证工程链路，不作为模型质量证据。

## 真实模型实验流程

推荐最小闭环：

```bash
./scripts/run-real-preflight-cycle.sh
./scripts/run-real-canary-cycle.sh
```

canary 通过后再考虑 10 局 baseline：

```bash
./scripts/run-mainline-batch.sh \
  --config configs/experiments/mainline_9p_hunter_baseline.local.json \
  --strategy-pack configs/agent_strategy.baseline.v1.json \
  --pricing configs/model_pricing.local.json

./scripts/check-real-baseline-result.sh
```

真实 baseline 会消耗大量 token，先跑 canary 是必要的成本控制。

## 评估与复盘

归一化最新游戏日志：

```bash
./scripts/normalize-mainline-logs.sh
```

生成评估报告和 review dashboard：

```bash
./scripts/evaluate-mainline.sh
./scripts/generate-review-dashboard.sh
./scripts/archive-evaluation.sh
./scripts/generate-report-index.sh
```

刷新小团队交接包：

```bash
./scripts/generate-project-status.sh
./scripts/generate-handoff-bundle.sh
./scripts/verify-handoff-bundle.sh artifacts/handoff/latest
```

详细说明：

- [docs/FINAL_GOAL_AND_SMALL_TEAM_ROADMAP.md](docs/FINAL_GOAL_AND_SMALL_TEAM_ROADMAP.md)
- [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md)
- [docs/REVIEW_WORKFLOW.md](docs/REVIEW_WORKFLOW.md)
- [docs/NORMALIZED_LOG_SCHEMA.md](docs/NORMALIZED_LOG_SCHEMA.md)

## 已验证的主线状态

本地已跑通真实 Provider canary：

- Board: `9p_hunter`
- Completed: `1/1`
- Failed/timeouts: `0/0`
- Winner: `werewolf`
- LLM calls: `74`
- Total tokens: `1,222,664`
- Canary gate: `PASS`

这说明工程链路已闭环：真实模型调用、完整对局、日志落盘、归一化、评估、归档、handoff bundle 都能完成。单局 canary 不是 A/B 结论，baseline 仍需单独采样。

## 安全边界

以下内容不应提交：

- `.env`、`.env.local`
- `*.local.json`
- `repos/yizhang-werewolf-ai/backend/data/settings.json`
- game logs、review annotations、memory snapshots
- `artifacts/`
- `node_modules/`、`.venv/`、`__pycache__/`
- 任何个人路径、账号、API key、token

本仓库只包含示例配置和公开代码。真实 key 应通过本地文件、环境变量或 UI 设置管理。

## License

MIT. See [LICENSE](LICENSE).
