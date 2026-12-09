# Proposal: 短剧 Agent Harness MVP（真实成片效果验证与方向重评）

> 状态：2026-12-07 立项（轻量：proposal + tasks；R1 豁免授权见 D-033）。同日协议家族行为修改触发 R1 分支，已补 `design.md` 与 `specs/ai-gateway/adapters`、`specs/ai-gateway/rate-limit` delta，并做 fresh-eyes 审查。
> 归档顺序（SPEC-004）：本 change 与 `2026-12-03-backend-provider-model-capability` 同时修改 `ai-gateway/adapters`，但 ADDED 需求名不重叠（本 change：五类协议家族 / 协议元数据端点 / Agnes JSON 视频 / 路径覆盖状态不变量；capability：见其 delta）。capability 冻结待 MVP 结论，MVP 不归档代码性结论；先后顺序变化时先 diff 主 spec，防同名覆盖。
> 本变更不是功能建设，是一次**有截止日期的实验**：用真实模型跑通已交付管线，用证据裁决已立项的 271 项 harness 任务与已实现部分的去留。

## Why

仓库当前的矛盾：

- 端到端五步管线（`2026-12-01-creator-mvp-flow`）与完整 agent loop（工具循环/规划/反思/多角色/审批）**均已交付并归档**，但**从未用真实模型跑过一条成片**——台账里真实 LLM/图像/TTS 调用、local worker 独立进程、BGM 素材全部「未验证」。
- 与此同时，2026-11-29 立项了 6 个 harness 治理变更（plan-ir 83 / canvas-protocol 42 / canvas-web-runtime 36 / extension-hub 39 / learning-governance 36 / observability 35，共 271 任务，0 实施），**全部是 agent 治理机器，没有一个直接改善成片质量**。这是在证据出现之前建设治理。
- 属主为初次实践者，没有生产环境判断基准；「没见过真东西」之前，271 任务与已实现部分（含企业能力、提案审批流）的价值都无法裁决。

MVP 的角色：用几百到一千元、两到三周，补上「眼见为实」；产出的证据反过来裁决以上两项。

## 决策来源（2026-12-07 grilling 十轮共识）

完整共识问答记录见本 change 的 tasks.md 附录；要点：

| 维度 | 结论 |
|---|---|
| 目的 | 端到端效果验证（非架构验证、非生产就绪验证） |
| 验收人 | 属主自己 |
| 成功标准 | 主题材（悬疑反转）单集成片五维评分 ≥18/25 且无单项 ≤2；五维=剧本/角色一致性/画面观感/配音/节奏 |
| 结构 | 分层：creator_flow 管线为骨（API 直跑验证管线质量，归因单一）+ assistant 对话为面（创意打磨，产物喂回管线） |
| 形态 | 动态分镜为主（静态图+Ken Burns+TTS+字幕）；AI 视频做 2-3 个关键镜头对比实验（key 待补充，未到位则降级为台账登记） |
| 题材 | 主调优=悬疑反转；泛化单跑=都市情感 + 1 个其他题材（只跑 1-2 次不调优，纯记录） |
| 模型 | 不指定具体模型，能用即可、混合使用；每阶段记录实际用哪个模型（归因单位=阶段）；首跑在跑通段开始时按可用性定 |
| 预算 | 千元级，逐轮记账 |
| 时间盒 | 硬截止：12-21 主体完成（跑通+调优），12-28 结论落地；日期锁死，范围弹性（优先级：主题材调优 > 视频对比 > 泛化跑）；到期未跑通本身=复杂度失控信号 |
| 治理 | 全部其余 active change 冻结待重审（billing-settlement-wiring 标「shared 暴露前必修」）；捷径允许但登记「MVP 临时待拆」；测试关键路径即可；处置判据=成片贡献导向 |
| 模式 | local 模式（自己用，计费接线 bug 不触发） |
| 结论落地 | 三件套：decision-log 新决策（方向定论）+ 6 个冻结变更逐个 keep/重写/废弃处置 + 已实现部分处置清单；处置执行另立 change |
| R1 | 豁免（D-033）：本变更代码改动极小（配置+提示词）；产生行为性代码修改时按 R1 补 spec delta + fresh-eyes 审查（已触发并执行，见 design.md 审查记录） |

## What Changes

> 本节只列 MVP 期间**预期触碰**的范围；一切修改以「能跑通真实管线」为最小目标，非必要不改代码。

- **凭证配置**：为跑通真实模型而录入的供应商凭证（智谱/DeepSeek/通义/OpenRouter；视频 key 待补充）。
- **协议家族收敛（tasks 0A）**：用户指令 + D-034；`apps/ai_gateway` 的协议注册表、适配器分派、serializer、model_catalog、views/probe 与测试收敛五族；补 spec delta + fresh-eyes 审查。
- **并发限流原子性（tasks 0B）**：2026-12-07 验证暴露既有并发限流竞态（R8），`rate_limiter`/`redis_client` 改为原子 `acquire_slot`；属阻塞性修复，独立于协议目标。
- **提示词调优**：调优段对管线各阶段内联提示词模板（`tasks.py` 剧本/分镜、`AgentConfig.prompt_templates` 覆盖等）的迭代修改——每次修改对应一轮重跑与评分记录。
- **关键路径测试**：MVP 期间若有代码修改，只对触碰路径补测试；不追求全仓 1810 回归（R3 门禁归档时另议，MVP 不归档代码性结论）。
- **台账销账**：真实 LLM/图像/TTS 调用、local worker 独立进程、BGM 素材等实际跑到的项，跑后按三态更新 `docs/harness/verification-ledger.md`；跑不到的协议项（OpenAI Responses/Videos、Gemini）保持原样到期。

## Non-goals

- 不实施 6 个 harness 变更的任何任务（全部冻结待重审）。
- 不实施 creator-mvp-p1（六项调优 backlog）、billing-settlement-wiring（shared 前置）、其余 active change。
- 不做多供应商计费/权限/多租户验证（local 自用）。
- 不承诺视频链路跑通（key 未到位则该项降级为台账登记）。
- 不追求全仓回归绿；不修与本实验无关的既有问题（R8 验证中被判定阻塞的 flaky 除外，见 tasks 0B）。

## Impact

- 预期改动文件面：供应商凭证（库）、`apps/creation/tasks.py` 等提示词模板、`apps/ai_gateway` 协议/限流模块与测试（0A/0B）、可能的小配置。
- 预期产出文件：`docs/research/shortplay-agent-mvp-evidence.md`（评分表/尬点清单/模型记录/台账销账记录）。
- 预期决策产出：decision-log D-035+（方向定论）、6 变更处置、已实现部分处置清单。
- 对既有系统：除 tasks 0A（协议家族）与 0B（限流原子性）外**默认零行为变更**；其余调优需要改代码行为时，按 R1 补 spec delta（豁免仅限配置/提示词/实验脚本层面）。

## Acceptance

- 主题材单集成片产出，五维评分记录完整（≥1 轮跑通 + 调优轮若干）。
- 泛化题材至少 1 个完成单跑并记录（时间不够可砍，但须在结论中声明砍除原因）。
- 台账认领项全部按三态更新；视频项按 key 到位情况如实登记。
- 12-28 前：结论三件套落地（decision-log + 6 变更处置 + 已实现部分处置清单）。
- 若 12-21 主体未完成：不延期，按「砍范围出结论」执行，结论中写明未完成项与原因。
