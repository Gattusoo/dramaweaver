# Proposal: 后端多 Agent 协作（Phase 2.1 / P1）

## Why

P0 阶段助手是单 Agent 循环：一个系统提示 + 一套工具完成读剧本、写提案。面对"重写整集并兼顾节奏/反转/角色一致性"这类复杂创作任务时，单 Agent 缺少角色分工与交叉评审，输出质量不稳定，也无法比较多个方案。Phase 2.1 需要引入编剧/审稿/导演/协调者四个角色，让复杂任务自动进入协作模式，并支持多候选竞争择优。

## What Changes

- 新增 `AgentRole` 模型：名称、描述、系统提示、可用工具白名单、模型配置；预置 writer / critic / director / coordinator 四个角色（数据迁移）。
- 新增 `AgentCommunication` 模型：持久化 Agent 间 TASK / RESULT / FEEDBACK / COORDINATION 四类通信，并推送 `agent_communication` 事件。
- 新增 `multi_agent.py`：`Agent`（角色 + 工具白名单 + 有界工具循环）、`CoordinatorAgent`（分解 → 分配 → 审稿 → 整合）、竞争模式（多候选 → 审稿打分 → 择优）。
- 新增 `POST /api/assistant/sessions/{id}/collaborate/`：异步创建轮次，复用现有 TaskRecord / 事件流 / 预算体系。
- 现有循环集成：显式协作请求直接走多 Agent；自动模式下按 `estimate_task_complexity` 阈值启用（`ENABLE_MULTI_AGENT` + `ENABLE_AGENT_COLLABORATION` 双开关）。
- 成本控制：多 Agent 轮次受会话 `max_cost` 与新增 `max_collab_cost` 双重约束，超限提前终止并返回部分结果；每次 Agent 调用仍经 gateway 计费。

## Impact

- 能力：`assistant/multi-agent`（ADDED）
- 代码：`apps/creation/assistant/{models.py,multi_agent.py,runner.py,views.py}`、`apps/creation/migrations/`、`application/settings.py`（新增 `ENABLE_MULTI_AGENT_COMPETITION`/阈值常量）
- 数据：两张新表 + 四个角色种子
- 兼容：开关默认关闭；关闭时行为与现状完全一致
- 前端：协作事件消费归 `shortplayweb/openspec`（frontend-assistant-p1-p2-consumption），本变更只保证事件与接口就绪
