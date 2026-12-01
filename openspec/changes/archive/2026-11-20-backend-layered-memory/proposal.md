# Proposal: 分层记忆与项目记忆整合（Phase 3.4 轨道 2 第三项）

## Why

当前上下文体系是"扁平"的：压缩（compaction）按 tool_use/tool_result 组边界从后往前定量切割，不看消息重要性；跨会话持久层只有单份 `AssistantMemory`（全量注入，无检索、无分层）与 `SkillLibrary`（触发词打分检索）。主计划 3.4 的意图是按重要性而非纯位置决定保留什么，并把跨会话记忆组织为可分层检索的结构。双轨决议（2026-11-18）已定：3.4.1 智能压缩与 3.4.2 重要性评分并入 phase1 修复后的上下文体系优先做，3.4.3 L1-L4 分层检索与 3.4.5 跨会话记忆与项目记忆（1.1）整合实施；3.4.6/3.4.7 的指标型验证（100 轮完成率、查询延迟基准）留企业扩展期。

## What Changes

- **重要性评分 `score_importance(entry)`**：确定性启发式（不调 LLM、不引入向量依赖）——用户确认过的偏好/决策（assistant 记忆写回、提案 apply）、用户消息、plan 步骤、tool_use 首次调用等类型分层计分；分数 0-1，供压缩与检索共同消费。
- **压缩升级为重要性感知**：`Compactor.find_cutoff_point` 在组边界候选集上引入重要性保护——高分组（含关键决策/用户确认）跨越阈值时不作为切割点，同等条件下优先压缩低分区；单组超大且高分的兜底语义保持现状（保留整组、压其之前）。总量阈值 `keep_recent_tokens` 语义不变。
- **分层记忆 `MemoryRecord` 模型**：短剧级跨会话记忆条目（kind ∈ decision/preference/fact，content、importance、source_session、created_at，可停用）。agent 工具 `memory_record_save`/`memory_record_search` 替代"全部塞进单份 AssistantMemory"的隐式用法；`AssistantMemory` 保留为用户可编辑的主文档（现状不动），`MemoryRecord` 是结构化可检索层。
- **分层检索 `retrieve_context(session, query, complexity)`**：L1 当前轮次（现有 build_history）→ L2 会话压缩摘要（现有 compaction summary，query 无关仍全量）→ L3 本剧 MemoryRecord（importance 加权 + 关键词检索，注入有界）→ L4 全局 SkillLibrary（现有 search_skills）。runner 每轮构建上下文时统一走 `retrieve_context`，按复杂度调整 L3 注入条数（3.4.4 动态窗口的最小形态：只调 L3 条数，不动 L1/L2 既有阈值）。
- **跨会话沉淀**：轮次结束（提案被 apply、记忆保存成功、明确用户确认信号）时从对话中提取 decision/preference 类 MemoryRecord（复用 learning 的 LLM→启发式降级模式，计入轮次预算）；失败静默不打断收尾。
- **开关 `ENABLE_LAYERED_MEMORY` 默认关闭**：关闭时压缩回归纯位置语义、MemoryRecord 工具零暴露、retrieve_context 退化为现状拼接，行为与建设前逐项一致。

## 覆盖与延后（Phase 3.4 子项映射）

本变更实施：3.4.1（重要性感知压缩）、3.4.2（score_importance）、3.4.3（L1-L4 分层检索）、3.4.4（最小形态：L3 条数随复杂度动态）、3.4.5（跨会话 MemoryRecord 持久化与检索）。
延后至企业扩展期：3.4.6（100 轮完成率对比——需真实使用流量）、3.4.7（查询延迟 <50ms 基准——需规模化数据）。主计划 `agent-maturity-upgrade/tasks.md` 的 Phase 3 任务不因此勾选或删除。

## Capabilities

### New Capabilities

- `assistant/layered-memory`: 重要性评分、压缩重要性保护、MemoryRecord 实体与工具、L1-L4 分层检索与动态窗口、跨会话沉淀。

### Modified Capabilities

- `assistant/memory`（新增 Requirement：结构化记忆条目作为主文档之外的可检索层，注入边界同现有隔离要求）。

## Impact

- **代码**：`apps/creation/assistant/{models.py, compaction.py, memory_layers.py(新), tools.py, runner.py, learning.py(复用提取模式)}`、迁移 `0019_memoryrecord`、settings 开关与阈值。
- **API**：MemoryRecord 经助手工具消费（无独立 REST 端点，v1 不建管理 UI——与 AssistantMemory 一样由 agent/用户对话维护）。
- **依赖**：不新增（确定性启发式打分，不引入向量库/嵌入——对齐 phase0 决议"不引入向量检索"）。
- **预算**：跨会话提取的 LLM 调用计入轮次预算与 trace（复用 learning 的 task_record 归因模式）。
- **前端边界**：无前端消费项（纯后端上下文能力）；后续如需记忆管理 UI 归 `shortplayweb/openspec`。
