# Spec Delta

## MODIFIED Requirements

### Requirement: 计划进度事件

系统 SHALL 在计划进度发生变化时，通过事件流向会话推送 `plan_progress` 事件，事件数据 SHALL 包含 `plan_id`、当前 `steps`（含各步骤状态）与 `progress`。

#### Scenario: 推进步骤后推送进度事件

- **WHEN** 某步骤状态由 `PENDING` 变为 `IN_PROGRESS`
- **THEN** 会话事件流中出现一条 `plan_progress` 事件，含最新 steps 与 progress
