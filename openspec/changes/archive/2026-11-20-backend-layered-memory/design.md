# Design: 分层记忆与项目记忆整合

## Context

phase1 修复（2026-11-18）后的上下文体系：`build_history` 合并相邻同角色消息、compaction 按 tool_use/tool_result 组边界从后往前按 `keep_recent_tokens` 定量切割、`AssistantMemory` 全量注入 system prompt、`SkillLibrary` 按触发词打分注入。缺的是"按重要性决定保留"与"跨会话结构化检索"。本变更在不破坏既有语义的前提下给压缩加重要性保护、给跨会话记忆加结构化分层。

## Goals / Non-Goals

- Goals：重要性评分（确定性）；压缩重要性保护；MemoryRecord 结构化跨会话层；L1-L4 统一检索入口；跨会话沉淀；开关可完全回退。
- Non-Goals：向量检索/嵌入（phase0 决议排除，关键词 + importance 加权足够单剧规模）；LLM 逐条评分（成本）；记忆管理 REST/前端（v1 用工具维护）；3.4.6/3.4.7 指标型验证；改 AssistantMemory 既有契约（用户可编辑主文档不动）。

## D1 重要性评分：确定性启发式，不调 LLM

`score_importance(entry: SessionEntry) -> float`（0-1）。分值表（从高到低）：

| 信号 | 分值 |
|---|---|
| tool_use 为 memory_save（记忆写回=用户确认偏好） | 1.0 |
| tool_result 对应提案 apply 类工具（用户确认的结构决策） | 0.9 |
| user 消息（含 queued 指令） | 0.8 |
| plan/reflection/tot 条目 | 0.7 |
| tool_use 首次调用某工具 | 0.5 |
| 其余 tool_result / assistant 普通消息 | 0.3 |
| compaction 条目本身 | 不参与（已由 anchor 语义管理） |

组级分数 = 组内条目最大值。设计依据：压缩保护只需要"这块历史含用户确认的决策/偏好时不可丢"这一个粗粒度信号，细粒度排序交给 LLM 摘要。不引入 LLM 评分（每次压缩 N 次调用的成本不合理），不缓存（纯函数、O(1) per entry）。

## D2 压缩重要性保护：不改变总量语义，只改切割点选择

`find_cutoff_point` 现状：从最后一组往前累计 token 到 `keep_recent_tokens`，下一个组边界即切割点。升级：沿同一路径推进时，若**下一组的重要性 ≥ 高分阈值**（`MEMORY_IMPORTANT_THRESHOLD`，默认 0.8）且累计已 ≥ 阈值的 50%，则跳过该组边界继续前推，把高分组划入保留区。约束：

- 仍只在组边界切割（孤儿 tool_result 防护不变）；
- 全部组累计 < `keep_recent_tokens` 返回 None（无需压缩）不变；
- 高分组连续溢出到池首（cutoff 推到 0 附近）时兜底：退回纯位置语义的切割点（保底可压缩，不让"全是大组"永久压不了——phase1 修复 1.3 的教训）；
- `tokens_before/first_kept_entry_id` 等压缩条目字段不变，新增 `protected_groups` 计数（可观测）。

开关关闭（或所有分组都低于阈值）时路径与现状逐字节一致。

## D3 MemoryRecord：短剧级结构化记忆，与 AssistantMemory 分工

`AssistantMemory` 是用户可编辑的**主文档**（Markdown 全文 + revision，现有契约零改动）；`MemoryRecord` 是 agent 维护的**结构化可检索层**：

- 字段：`play FK（索引）`、`kind ∈ decision|preference|fact`、`content (max 2000)`、`importance (0-1, default 0.5)`、`source_session FK (SET_NULL)`、`is_active (default True)`、`created_at/updated_at`。
- 唯一性：`(play, kind, content)` 内容哈希去重（同内容重复沉淀不产生新行，只刷新 updated_at）——用 `content_sha256` 字段 + 唯一约束，避免长文本索引。
- 工具面：`memory_record_save {kind, content, importance?}`（写本剧）、`memory_record_search {query, limit?}`（关键词 + importance 加权，返回 content/kind/importance）。工具描述写明与 memory_save 的分工：偏好事实走 memory_record_save（结构化可检索），需用户看全文的走 memory_save。
- v1 不建 REST 端点与管理 UI（对齐 AssistantMemory 初期形态；企业期再补）。

## D4 L1-L4 分层检索与动态窗口

`retrieve_context(session, query, complexity) -> dict {layers: {L1..L4 注入块}, meta}`：

| 层 | 来源 | 注入策略 |
|---|---|---|
| L1 | build_history（现状） | 不动 |
| L2 | compaction summary + branch_summary（现状注入路径） | 不动（query 无关，全量） |
| L3 | MemoryRecord 检索（关键词命中 + importance 排序） | 复杂度 <0.4 → 3 条；0.4-0.7 → 5 条；>0.7 → 8 条（`MEMORY_L3_TIERS = (3, 5, 8)`） |
| L4 | SkillLibrary search_skills（现状） | 不动 |

runner 每轮的 system prompt 组装改为调 `retrieve_context`（内部仍复用 `_memory_prompt_section`/`_learning_section` 等现有函数，只是 L3 换新来源）。复杂度复用 `estimate_task_complexity`（已有）。**3.4.4 的最小形态**：只让 L3 条数随复杂度变化，不动 L1 的 keep_recent_tokens 与 L2 的注入规则——多变量同改会让回归无法归因。

L3 注入块沿用 memory 的注入隔离要求（`assistant/memory` spec 既有 Requirement：定界符隔离、不可逃逸）。

## D5 跨会话沉淀：轮次收尾时提取，失败静默

`_learn_from_turn` 之后新增 `_settle_memory_records(session, record)`：

- 触发条件：轮次 outcome=done 且（本轮有提案被 apply 或 memory_save 成功或 user 消息含确认信号词）。
- 提取：LLM（复用 learning 的 gateway 注入与 task_record 归因模式，计入本轮预算）→ 失败降级启发式（正则抓"以后/以后都/记住/固定用"类偏好句与 apply 决策行）→ 再失败静默返回（记日志，不打断收尾）。
- 上限：每轮最多 `MEMORY_SETTLE_MAX_RECORDS`（默认 3）条，防刷库。
- 去重：D3 的 content_sha256 唯一约束兜底。

## D6 开关与回退

`ENABLE_LAYERED_MEMORY` 默认 False，门控四处：压缩重要性保护（D2）、MemoryRecord 工具注册（tool_specs 过滤）、retrieve_context 的 L3 层（关闭时 L3 为空、其余层现状）、跨会话沉淀（D5 不执行）。关闭时与建设前行为逐项一致——沿用 ToolRegistry/realtime-events 的零暴露标准。阈值进 settings + env.example.py：`MEMORY_IMPORTANT_THRESHOLD=0.8`、`MEMORY_L3_TIERS="3,5,8"`、`MEMORY_SETTLE_MAX_RECORDS=3`。

## D7 迁移与兼容

- 迁移 `0019_memoryrecord`：纯新增表，不动既有表。
- `AssistantMemory`、compaction 条目格式、build_history、skills/learning 注入零改动（L3 是新增层不是替换层）。
- 开关关闭路径不新增任何查询（MemoryRecord 表存在但不被读）。

## Risks / Trade-offs

- **R1 高分组保护导致保留区膨胀**（token 超阈值更多）——可接受：宁可多保留不可丢决策；`protected_groups` 计数可观测；兜底路径（D2）保证仍可压缩。
- **R2 MemoryRecord 与 AssistantMemory 双轨造成 agent 困惑**——工具描述明确分工 + system prompt 指引（memory_record_save 用于结构化偏好/事实，memory_save 用于用户要看全文的主文档）。
- **R3 关键词检索召回有限**——单剧记录量级 < 千条，关键词 + importance 足够；向量检索是企业期选项（需重新评估 phase0 排除决议的前提）。
- **R4 提取 LLM 成本**——只在满足触发条件的轮次跑一次、计入预算、失败降级，与 learning 提取同成本量级。

## Open Questions

（无——3.4.4 已裁剪为最小形态；向量检索留企业期并已记录于 R3。）
