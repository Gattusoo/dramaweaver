# Proposal

## Why

前端仓库 `shortplayweb/openspec/changes/frontend-play-assistant/tasks.md` 的备注里，记录了一份「前端比后端 design.md 多依赖的字段（需后端序列化器提供）」清单。按仓库边界规则（后端规划落到后端 openspec，不得留在前端 openspec），本变更承接这份后端接口/序列化契约需求。

2026-11-14 逐项核对后端现网代码，清单中的字段与行为**均已实现**，此前只散落在后端 design 文档、前端备注和实现代码中，未固化进主 spec：

- AssistantSession：`running_task_id`、`last_cursor`、`max_cost`
- AssistantProposal：`target_label`、`base_snapshot`、`impacted_summary`
- `POST messages`：返回 `{task_record_id, cursor, seq, message}`
- 提案 apply 冲突 409：错误体携带提案最新 `status`（如 `STALE`）
- AgentConfig：写侧 `assistant_model_id`，读侧 `assistant_model` 为嵌套 AIModel

本变更把这些已实现契约写入主 spec 并补契约回归，防止后续序列化器重构悄悄删字段。

## What Changes

- **assistant/session**：登记会话详情/列表与消息提交接口的序列化字段契约（`running_task_id` / `last_cursor` / `max_cost`；POST messages 202 响应形状）。
- **assistant/proposal**：登记提案序列化字段契约（`target_label` / `base_snapshot` / `impacted_summary`）与 apply 409 错误体携带最新 `status`（依赖 `platform/api-conventions` 的错误体附加字段透传能力，已在 2026-11-14-backend-error-envelope-extra 落地）。
- **data-model/ai-config**：登记 AgentConfig 助手模型字段的写读不对称契约（写 `assistant_model_id`、读嵌套 `assistant_model`；`assistant_failover` / `assistant_budget` 校验）。
- **assistant/planning**：移除主 spec 中「前端 SHALL 能据此实时展示执行到哪一步」的前端义务表述，后端 spec 只描述 `plan_progress` 事件契约。
- **不改生产代码**：上述行为均已实现；本变更为契约固化，并新增一条覆盖 `target_label` / `impacted_summary` / `base_snapshot` 序列化的回归测试（测试代码属后端实现，由后端落地）。

## Capabilities

### Modified Capabilities

- `assistant/session`：新增「会话与消息接口序列化契约」requirement
- `assistant/proposal`：新增「提案序列化与应用冲突契约」requirement
- `data-model/ai-config`：新增「AgentConfig 助手模型字段契约」requirement
- `assistant/planning`：「计划进度事件」移除前端义务表述，仅保留后端事件契约

## Impact

- **代码核对（无改动）**：`apps/creation/assistant/serializers.py`（`AssistantSessionSerializer`、`AssistantProposalSerializer`）、`apps/creation/assistant/views.py`（`messages`、`_handle`）、`apps/creation/serializers/agent.py`（`assistant_model` / `assistant_model_id` 等）
- **待后端补充**：`apps/creation/tests/test_assistant.py` 增加契约断言（`target_label` 各 kind 展示名、`impacted_summary` 按资产类型计数、提案列表含 `base_snapshot`）
- **兼容性**：契约与现网行为一致，无接口变更、无迁移、无前端改动
- **接口消费方**：`frontend-play-assistant`（前端仓库 openspec）；前端任务不在本仓库跟踪
