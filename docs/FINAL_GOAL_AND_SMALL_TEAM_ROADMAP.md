# 最终目标与小团队路线图

## 一句话目标

把当前工作区演进成一个本地优先、可复盘、可评测、可扩展的狼人杀 AgentTeam 实验台。

它不是“再造一个大而全的多智能体框架”，而是一个面向个人和小团队的实战系统：

- 能跑真实狼人杀多智能体对局。
- 能批量采样不同模型、提示词、角色策略和记忆配置。
- 能把每局对话、投票、胜负、角色表现转换成稳定指标。
- 能用报告指导下一轮 Agent、Prompt、Memory、Provider 或框架集成决策。
- 能在需要时接入 LangGraph、OpenAI Agents SDK、AgentScope、CAMEL 等框架，但不让框架吞掉玩法主线。

## 最终产品形态

最终系统应当包含 6 个层次。

| 层次 | 目标 | 当前基础 | 后续补齐 |
| --- | --- | --- | --- |
| Game Runtime | 负责狼人杀规则、阶段、技能、投票、胜负判定 | `repos/yizhang-werewolf-ai` | 保持主线，不重写规则引擎 |
| Agent Decision | 负责每个玩家的推理、发言、投票、夜间行动 | yizhang agent + provider registry | 提示词版本、策略配置、工具调用、记忆开关 |
| Experiment Runner | 批量启动对局，记录实验条件 | `tools/run_mainline_batch.py` | 参数矩阵、失败重试 |
| Data Pipeline | 统一日志、指标、质量检查 | `tools/normalize_yizhang_logs.py` + `tools/normalize_onuw_logs.py` + pricing config | 更多 benchmark adapter、行为收益指标 |
| Evaluation | 生成可读报告，支持模型和策略比较 | `tools/generate_evaluation_report.py` + LLM telemetry/cost + `tools/generate_report_index.py` | 置信提示、更多导出格式 |
| UI / Review | 人可看、可复盘、可演示 | static review dashboard + yizhang `/review` + 本地批注 + wolfcha 参考 | 批注历史、队伍共享视图 |

## 适合个人使用的形态

个人模式必须轻。目标是一个人可以在本机完成“改策略、跑样本、看报告、再调整”的闭环。

推荐入口：

```bash
./scripts/run-mainline.sh
./scripts/mainline-status.sh
cp configs/model_pricing.example.json configs/model_pricing.local.json
./scripts/run-real-canary-cycle.sh
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_baseline.local.json --strategy-pack configs/agent_strategy.baseline.v1.json --pricing configs/model_pricing.local.json
./scripts/check-real-baseline-result.sh
```

无 key 时先用 smoke 跑通管线：

```bash
./scripts/install-smoke-provider.sh
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_6p_smoke.example.json
```

Smoke Local 只证明流程可运行，不证明模型或策略有效。

个人模式的核心体验：

| 工作 | 应该怎么做 |
| --- | --- |
| 配模型 | 编辑 `repos/yizhang-werewolf-ai/backend/data/settings.json` 或 UI 设置 |
| 看当前状态 | `mainline-status.sh` + `prepare-real-mainline-run.sh` |
| 跑单局 | 用 yizhang UI 创建/观看/复盘 |
| 跑基线前检查 | `run-real-preflight-cycle.sh` 或 `check-mainline-baseline-ready.sh` |
| 跑真实 canary | `run-real-canary-cycle.sh` |
| 检查 canary 结果 | `check-real-canary-result.sh` |
| 检查 baseline 结果 | `check-real-baseline-result.sh` |
| 跑基线 | `run-mainline-batch.sh --games 10 --template-id 9p_hunter --evaluate` |
| 跑可复现实验 | `run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_baseline.example.json --strategy-pack configs/agent_strategy.baseline.v1.json --pricing configs/model_pricing.local.json` |
| 看结果 | 打开 `artifacts/evaluation_report/report.md` 或 yizhang UI 的 `/review` |
| 改 Agent | `scaffold-strategy-experiment.sh` 生成绑定同一 Provider/Model 的候选策略包和实验配置，然后修改新策略包 |
| 复测 | 重新跑 batch，比较报告 |

个人模式暂时不需要：

- 多人权限系统。
- 云数据库。
- 复杂任务队列。
- 并发大规模 tournament。
- 把所有 agent 框架都接进运行时。

## 适合小团队使用的形态

小团队模式的重点不是“功能更多”，而是“多人改动可追踪、实验可复现、结论可复核”。

建议 2 到 5 人角色分工：

| 角色 | 责任 |
| --- | --- |
| Owner / Tech Lead | 控制架构边界，决定是否接入新框架 |
| Game / Agent Engineer | 维护规则、Agent 行为、提示词、记忆 |
| Evaluation Owner | 维护指标、报告、质量门槛 |
| Product / UX | 观察回放体验，定义小团队需要的 UI |
| Reviewer | 复核实验结论，避免从少量样本过度推断 |

小团队每周循环：

1. 选一个明确问题：例如“狼人阵营胜率过低”或“某模型发言太短”。
2. 固定实验配置：模板、模型、提示词版本、记忆开关、局数。
3. 跑 baseline batch。
4. 看 `report.md` 和 flagged games。
5. 人工复盘 2 到 3 局关键对局。
6. 提一个小改动。
7. 再跑同样局数。
8. 只在指标和复盘都支持时合入。

小团队不要用“感觉更聪明”作为合入理由。至少要有：

- 同模板对比。
- 相近样本量。
- 无明显质量告警。
- 对关键失败局的人工解释。

## 目标架构

```mermaid
flowchart TB
  Human["个人 / 小团队"] --> UI["UI: 对局、复盘、报告入口"]
  Human --> CLI["CLI: health / batch / evaluate"]

  UI --> API["FastAPI Backend"]
  CLI --> API

  API --> Engine["Werewolf Engine\n规则、阶段、技能、胜负"]
  Engine --> AgentInterface["Agent Decision Interface\n发言、投票、夜间行动"]
  AgentInterface --> Provider["Provider Registry\nOpenAI-compatible / Claude / local gateway"]
  AgentInterface --> Memory["Agent Memory\n经验、角色总结、策略笔记"]

  Engine --> RawLogs["Raw Game Logs"]
  RawLogs --> Normalizer["Normalized Logs\nagentteam.normalized_game.v1"]
  Normalizer --> Evaluator["Evaluation Report\nMarkdown / JSON"]
  Evaluator --> ReviewUI["Review Center\n静态 HTML / 产品 UI"]
  ReviewUI --> Decision["下一轮决策\n模型 / Prompt / Memory / Framework"]

  Bench["Avalon / ONUW / AIWolf"] -. adapters .-> Normalizer
  Frameworks["LangGraph / OpenAI Agents SDK / AgentScope / CAMEL"] -. optional .-> AgentInterface
```

## 架构边界

必须保持这些边界清楚，否则项目会很快变成不可维护的框架拼盘。

| 边界 | 负责什么 | 不负责什么 |
| --- | --- | --- |
| Game Engine | 狼人杀规则、阶段流转、状态变化 | 模型调用细节、报表统计 |
| Agent Decision Interface | 给定可见状态，产出行动 | 改写规则、直接写报表 |
| Provider Registry | API key、base_url、model | 决策策略 |
| Experiment Runner | 启动对局、记录实验条件、等待完成 | 解读策略好坏 |
| Normalizer | 把不同来源日志转成统一 schema | 做产品判断 |
| Evaluator | 统计指标、质量告警、生成报告 | 自动宣称哪个 Agent 最好 |
| Framework Adapter | 在明确收益下替换或包裹 Agent/Phase 流程 | 重写主系统 |

## 框架接入原则

当前判断：先不把 LangGraph、OpenAI Agents SDK、AgentScope、CAMEL 放进主玩法路径。

只有满足下面条件才接：

- 已有 10 到 30 局 baseline。
- 能说明当前痛点来自编排、追踪、工具调用、会话管理或服务化，而不是提示词和模型本身。
- 能用报表衡量接入前后的变化。
- 接入点限定在一个边界内，不跨层重写。

具体判断：

| 框架 | 适合接入点 | 什么时候接 |
| --- | --- | --- |
| LangGraph | 显式阶段图、状态机、复杂分支编排 | 当前 GameManager 阶段流转难以维护或需要可视化图状态 |
| OpenAI Agents SDK | 单个玩家决策、tools、guardrails、tracing、sessions | 需要 OpenAI-first 的可观测性、工具调用和安全边界 |
| AgentScope | 多 agent 服务化、团队部署、agent service | 需要把玩家、裁判、评测服务拆成可部署服务 |
| CAMEL | 角色扮演、对话式 agent team 实验 | 需要研究对话协作模式，而不是直接替换规则引擎 |

## 里程碑

### M0: 可运行工作区

状态：已完成。

已具备：

- 多个相关开源项目已部署。
- yizhang 作为主产品基座。
- 健康检查脚本。
- provider template。
- 日志标准化。
- 评测报告。
- baseline batch runner。
- baseline preflight gate，防止误用 Smoke 或占位 key。
- provider connectivity test，防止 key/model/base_url 配好但实际不可用。
- mainline operator status，集中展示 provider、配置、latest batch、readiness 和下一步。
- real mainline run plan，生成真实 canary、baseline、candidate A/B 下一步命令和可选 `.local.json` 配置。
- baseline memory isolation，防止历史 smoke/探索记忆污染真实样本。
- batch budget guard，防止真实模型长跑产生不可控 token 或成本。
- batch checkpoint/resume，防止长批次中断后只能重跑。

### M1: 真实 baseline

目标：用真实 key 跑出第一批可复盘样本。

完成标准：

- `check-health.sh` 通过。
- 后端默认 runtime provider 是真实 provider，不是 Smoke 或占位 key。
- `test-mainline-provider.sh` 通过。
- `prepare-real-mainline-run.sh` 生成真实 canary/baseline 计划；如需固定 Provider/Model，已生成 `.local.json` 配置。
- `check-mainline-baseline-ready.sh` 通过。
- `run-mainline-canary.sh` 至少完成 1 局，且日志、评估、归档完整。
- `check-real-canary-result.sh` 通过，确认不是 smoke/no-key、不是错误模板，且归档、memory snapshot、日志质量均可接受。
- baseline batch 已快照并重置历史 Agent 记忆。
- baseline batch 已配置 token guard；如使用成本决策，需维护真实 pricing 并配置 cost guard。
- 9p_hunter 至少 10 局完成。
- `check-real-baseline-result.sh` 通过，确认 baseline 是真实非 smoke、`ready_for_comparison`、归档完整且 memory snapshot 完整。
- `report.md` 无 `no_events`、`no_speeches`、`no_votes` 核心质量告警。
- 人工复盘至少 3 局。
- 形成第一版问题清单。

建议命令：

```bash
./scripts/check-health.sh
./scripts/mainline-status.sh
./scripts/prepare-real-mainline-run.sh
./scripts/check-mainline-baseline-ready.sh
./scripts/run-mainline-canary.sh configs/experiments/mainline_9p_hunter_canary.local.json
./scripts/check-real-canary-result.sh
./scripts/run-mainline-batch.sh --config configs/experiments/mainline_9p_hunter_baseline.local.json
./scripts/check-real-baseline-result.sh
```

### M2: 实验配置化

目标：让实验可复现，而不是靠命令历史。

状态：基础能力已完成。

已具备：

- `configs/experiments/mainline_9p_hunter_canary.example.json`。
- `configs/experiments/mainline_9p_hunter_baseline.example.json`。
- 实验字段：template、games、provider、model、prompt_version、memory_mode、step_delay、notes。
- batch runner 支持读取实验配置。
- 报告记录 experiment id 和 batch run metadata。
- `tools/compare_evaluation_reports.py` 支持比较两个 experiment report。

完成标准：

- 一条命令跑指定实验。已完成。
- 报告能追溯实验配置。已完成。
- 可以比较两个 experiment 的结果。已完成。

### M3: Agent 策略版本化

目标：把“改 prompt”变成可管理资产。

状态：baseline strategy pack、运行时记录、normalizer/report/review 透传已完成；角色级策略扩展和 memory mode 开关待完成。

已具备：

- `configs/agent_strategy.baseline.v1.json` 是可复制的策略资产。
- `scripts/scaffold-strategy-experiment.sh` 可生成候选策略包和配套 experiment config，并可写入 Provider/Model/预算约束，减少手工复制错误。
- `scripts/install-mainline-strategy.sh` 可安装策略包到 yizhang 后端。
- `scripts/install-smoke-provider.sh` 可安装本地 smoke provider，用于无 key 验证流程。
- yizhang 后端 `/api/settings/strategy` 可查看当前 active strategy。
- 新 mainline 对局会把 active strategy 写入 `agent_strategy`，LLM 调用记录也带 `prompt_version`、`strategy_version`、`memory_mode`。
- Experiment config 的 `variables` 可记录 `prompt_version`、`strategy_version`、`memory_mode`。
- Normalized logs 会从运行时 `agent_strategy` 和 batch-run metadata 写入这些变量。
- Evaluation report 的 game details 会显示 Prompt、Strategy、Memory。
- Experiment comparison report 可以比较不同版本的结果，并包含关键角色诊断差值。
- Experiment decision report 可以把采纳门控、关键差值、角色诊断和人工检查清单汇总成可归档产物。
- 成功评估后的 batch 会把报告、dashboard、batch run 和 normalized index 归档到 `artifacts/reports/<experiment_id>/<run_id>/`，避免被 latest 覆盖。
- `artifacts/report_index` 会汇总所有归档 run，输出 Markdown、JSON 和 CSV，并暴露关键角色诊断字段，方便选择 A/B 对比对象。
- 新 mainline 对局会记录 LLM 调用次数、token、延迟和可选成本估算；`--pricing` 可把 token telemetry 转为本地成本估算。
- Batch runner 可在实验前后快照 Agent 记忆，并可在正式 baseline 前清空历史记忆；归档会复制这些 snapshots。
- Normalized logs、report、Review Center 会显示基础行为/效率指标：发言长度、投票参与、狼人夜聊参与、单位 token 公开发言产出。
- Evaluation report 和 Review Center 会显示第一版关键角色诊断：预言家验人、女巫夜间动作、猎人开枪/死亡。
- Evaluation report 和 Review Center 会显示 readiness gate：单局是否可比较、复盘优先级、整份报告是否达到 `ready_for_comparison`。
- Review Center 会显示 mainline operator status：真实 provider、canary/baseline、latest report、strategy 和下一步动作。
- Review Center 会显示最新 experiment decision artifact 和历史索引：采纳门控状态、失败/警告、下一步动作、A/B 样本摘要、关键 delta 表和过往决策记录。
- `generate-project-status.sh` 会生成项目交接状态报告，汇总当前阶段、阻塞项、下一步动作、报告索引和决策历史。

后续应新增：

- 更多角色级策略配置：狼人、预言家、女巫、平民等的可替换版本。
- Memory 开关：无记忆、短期记忆、历史经验召回。
- 更细的角色级行为诊断：狼人刀口推进、预言家警徽流兑现、女巫用药收益、猎人枪口收益。

完成标准：

- 同模型不同策略能对比。
- 同策略不同模型能对比。
- 报告可显示 prompt_version / strategy_version。

### M4: 复盘与产品 UI

目标：让个人和小团队不必只看 JSON/Markdown。

状态：静态 dashboard、产品 UI 入口、关键时间线和本地人工批注已完成，批注历史和队伍共享待完成。

已具备：

- `tools/generate_review_dashboard.py` 生成 `artifacts/review_dashboard/index.html`。
- 可按 experiment、prompt、strategy、memory、winner、quality flag 过滤。
- 可查看玩家、事件和 private thought 摘要。
- dashboard JSON 和 `/review` 详情页包含 `key_moments`，用于快速定位夜间行动、发言、投票、击杀和放逐等关键节点。
- yizhang 前端新增 `/review`，通过只读 `/api/review` 读取 mainline 与 ONUW dashboard JSON。
- yizhang 后端新增本地批注存储，支持状态、风险、复盘人、标签和备注。

后续优先做：

- 更细粒度关键回合回放：死亡、查验、投票、放逐与原始事件联动跳转。
- 公开发言和私有思考更细的分层展示。
- 批注历史、多人冲突处理、红队/蓝队分工视图。

完成标准：

- 小团队可以开会直接看 UI 复盘。
- 一局问题能在 3 分钟内定位到关键回合。

### M5: Benchmark Adapter

目标：让主线能和 Avalon、ONUW、AIWolf 进行有限但有意义的比较。

状态：第一个 adapter 已完成。

已具备：

- `tools/normalize_onuw_logs.py` 可转换 KylJin ONUW JSON logs。
- `scripts/evaluate-onuw-benchmark.sh` 可生成 benchmark report/dashboard。
- 当前本地 ONUW baseline：120 局，village 70 / werewolf 46 / draw 4。

后续应做：

- 为 Avalon 和 AIWolf 写 adapter 到 normalized schema。
- 不强求规则完全等价，报告里必须标明 game family。
- 先比较通用指标：胜负、轮次、发言、投票、失败率、模型成本。

完成标准：

- ONUW 能生成 normalized logs、report、dashboard。已完成。
- report/dashboard 能按 source/game_family 分组。基础能力已完成。
- Avalon 或 AIWolf 至少再接入一个。待完成。

### M6: 框架 Adapter 小实验

目标：只接一个框架，验证收益。

建议顺序：

1. OpenAI Agents SDK adapter：如果需要 tracing、tools、guardrails。
2. LangGraph phase adapter：如果需要显式图编排。
3. AgentScope service adapter：如果需要多服务部署。

完成标准：

- adapter 可开关。
- 与 direct baseline 对比。
- 指标或可维护性有明确收益。

## 指标体系

第一阶段只做足够支持判断的指标，不做伪精确评分。

| 指标组 | 指标 |
| --- | --- |
| 对局结果 | 阵营胜率、完成率、平均轮次、异常中断 |
| 行为活跃度 | 发言次数、平均发言长度、投票次数、投票参与率、夜聊次数、夜聊参与率 |
| 角色表现 | 角色胜率、生存率、被票率、死亡方式 |
| 模型表现 | provider/model 胜率、发言长度、失败率 |
| 质量告警 | 无事件、无发言、无投票、缺 winner、缺 provider/model |
| 实验门控 | comparison_eligible、review_priority、readiness.status |
| 成本/效率指标 | token、latency、API cost（pricing 配置存在时）、每 1k token 公开发言字符 |
| 人工复盘 | 关键错误、欺骗成功、逻辑矛盾、信息泄露 |

不要一开始做“综合智能分”。狼人杀里胜负噪声很大，先保留可解释指标。

## 数据布局

建议保持本地文件优先：

| 路径 | 用途 |
| --- | --- |
| `repos/yizhang-werewolf-ai/backend/data/games` | 原始主线对局日志 |
| `artifacts/normalized_logs` | 统一日志 |
| `artifacts/evaluation_report` | 当前评测报告 |
| `artifacts/reports` | 每次实验的不可变报告归档，用于 A/B 对比 |
| `artifacts/report_index` | 跨 run 实验索引，用于查看历史和选择比较对象 |
| `artifacts/batch_runs` | 批量采样记录 |
| `configs/experiments` | 后续实验配置 |
| `configs/model_pricing.local.json` | 本地模型价格，用于成本估算，不使用示例值做决策 |
| `docs` | 路线、schema、复盘规则 |

小团队早期不建议直接上数据库。等出现这些信号再考虑 SQLite 或 Postgres：

- 单机文件检索明显慢。
- 多人需要同时写入实验记录。
- UI 需要复杂筛选和历史趋势。
- 报告需要跨数百局聚合。

## 决策门槛

以下事情必须有数据后再做：

| 决策 | 最低依据 |
| --- | --- |
| 更换默认模型 | 同模板 30+ 完成局，质量告警可控 |
| 合入新提示词 | 至少 10 局 smoke + 关键失败局复盘 |
| 采纳 A/B 结论 | baseline 通过 `scripts/check-real-baseline-result.sh`，两边 report 都达到 `ready_for_comparison`，`scripts/check-evaluation-readiness.sh` 和 `scripts/check-comparison-readiness.sh` 通过，且样本量接近 |
| 开启长期记忆 | 与无记忆 baseline 对比 |
| 接入 LangGraph | 证明现有阶段控制是瓶颈 |
| 接入 OpenAI Agents SDK | 证明 tracing/tools/guardrails 会解决具体问题 |
| 接入 AgentScope | 证明小团队需要服务化 agent |
| 大改 UI | 复盘流程已经稳定，知道要展示哪些判断 |

## 近期最合理的 10 个任务

1. 配真实 provider key 并运行 `run-real-preflight-cycle.sh`，让 provider test 和 baseline dry-run preflight 通过。
2. 跑 `run-real-canary-cycle.sh`，完成 `9p_hunter` 1 局 canary 并通过 canary gate。
3. 跑 `9p_hunter` 10 局 baseline。
4. 人工复盘 3 局质量最差或最异常对局。
5. 维护真实 `configs/model_pricing.local.json`，让成本报告可用于模型选择。
6. 重新运行 `prepare-real-mainline-run.sh`，确认 Candidate Plan 已就绪。
7. 用 `scaffold-strategy-experiment.sh` 生成第一个绑定同一 Provider/Model 的 `strategy_version` A/B。
8. 做两个模型或两个 prompt/strategy 的 A/B report。
9. 为 Avalon 或 AIWolf 写第二个 benchmark normalizer adapter。
10. 在 UI 增加报告入口和 flagged game 入口。
11. 补充多实验趋势报告。
12. 只选择一个框架做 adapter spike，不同时接多个。

## 明确不做

短期不做：

- 重写完整狼人杀规则引擎。
- 同时维护多个产品 UI。
- 把所有框架混进主运行时。
- 先做云端多人 SaaS。
- 在样本不足时做模型排行榜。
- 用单局回放证明某个策略“更强”。

## 最终完成定义

个人可用版本完成标准：

- 一条命令启动主线。
- 一条命令跑 baseline。
- 一条命令生成报告。
- 能定位失败局。
- 能比较两个策略或模型。

小团队可用版本完成标准：

- 实验配置可复现。
- 报告可共享。
- 关键回合可复盘。
- 改动有版本、有样本、有结论。
- 框架 adapter 可开关，不破坏主线。

长期目标不是“展示用了多少 agent 框架”，而是持续回答一个问题：

在信息不对称、协作和对抗共存的场景里，什么样的 Agent 设计真的让团队表现更好？
