# Tasks

## 1. 契约核对（2026-11-14 已逐项核对现网代码）

- [x] 1.1 `AssistantSessionSerializer` 输出 `running_task_id` / `last_cursor` / `max_cost`：`apps/creation/assistant/serializers.py:13-37`（`active_task`、`events.last_cursor`、`budget_of(...)["max_cost"]`）；验证：`test_create_and_list`、`test_message_dispatches_once_and_conflicts` 已断言
- [x] 1.2 `POST /api/assistant/sessions/{id}/messages/` 返回 202 `{task_record_id, cursor, seq, message}`：`apps/creation/assistant/views.py:96-129`；验证：`test_message_dispatches_once_and_conflicts` 已断言
- [x] 1.3 `AssistantProposalSerializer` 输出 `target_label` / `base_snapshot` / `impacted_summary`：`apps/creation/assistant/serializers.py:43-92`（`get_target_label`、`get_impacted_summary`；`base_snapshot` 为模型字段随序列化返回）；验证：`target_label` 与 `impacted_summary` 序列化尚无显式断言（见 2.2）
- [x] 1.4 提案 apply 冲突 409 响应体携带最新 `status`：`apps/creation/assistant/views.py:328-336`（`_handle` 的 `{detail, status}`）；渲染器透传见 `2026-11-14-backend-error-envelope-extra`；验证：`test_stale_version_conflict` 已断言 `(409, "STALE")`
- [x] 1.5 AgentConfig 写 `assistant_model_id`、读嵌套 `assistant_model`，且校验 `supports_tools` / `assistant_failover` / `assistant_budget`：`apps/creation/serializers/agent.py:43-84`；验证：`test_agent_config_validates_tool_support` 已断言

## 2. 契约固化与回归

- [x] 2.1 将上述契约写入主 spec delta：`specs/assistant/session/spec.md`、`specs/assistant/proposal/spec.md`、`specs/data-model/ai-config/spec.md`（本变更文件）
- [x] 2.2 补契约回归测试（`apps/creation/tests/test_assistant.py`）：① 提案列表序列化含 `target_label` / `base_snapshot` / `impacted_summary`；② `target_label` 至少覆盖 EPISODE_SCRIPT / SHOT / CHARACTER_EDIT 三类展示名；③ `impacted_summary` 按 `asset_type` 计数、无影响资产为 `{}`（新增 `ProposalSerializationContractTests` 2 个用例）
- [x] 2.3 运行 `apps/creation/tests/test_assistant.py` 与 `apps/creation/tests/test_preview.py`，确认新增断言与既有用例全绿（66 tests OK）

## 3. 后端 spec 边界清理

- [x] 3.1 `specs/assistant/planning/spec.md` MODIFIED delta：移除「前端 SHALL 能据此实时展示执行到哪一步」的前端义务表述，后端 spec 只保留 `plan_progress` 事件契约（归档时生效）
