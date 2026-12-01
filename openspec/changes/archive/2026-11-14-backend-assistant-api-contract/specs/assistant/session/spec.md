# Spec Delta

## ADDED Requirements

### Requirement: 会话与消息接口序列化契约

会话详情与列表接口 SHALL 在标准字段之外返回以下服务端派生字段：`running_task_id`（当前运行中轮次的 TaskRecord id，无运行中轮次时为 `null`）、`last_cursor`（会话事件流最新 cursor，初始为 `"0-0"`）、`max_cost`（当前生效的会话费用上限，未配置为 `null`，配置时为字符串形式）。这三个字段 SHALL 只读，客户端写入 SHALL 被忽略。用户提交消息的接口 SHALL 返回 HTTP 202 与 `{task_record_id, cursor, seq, message}`：`task_record_id` 为本轮 ASSISTANT_TURN 任务 id，`cursor` 为提交时的最新事件 cursor，`message` 为已落库的用户消息序列化结果。

#### Scenario: 刷新后续接

- **WHEN** 客户端 GET /api/assistant/sessions/{id}/
- **THEN** 响应包含 `running_task_id`、`last_cursor`、`max_cost`
- **AND** 存在运行中轮次时 `running_task_id` 为该任务 id，否则为 `null`
- **AND** 未配置 `assistant_budget.max_cost` 时 `max_cost` 为 `null`

#### Scenario: 提交消息

- **WHEN** 用户向空闲会话 POST /api/assistant/sessions/{id}/messages/
- **THEN** 返回 HTTP 202
- **AND** 响应体包含 `task_record_id`、`cursor`、`seq` 与 `message`，其中 `message.role` 为 `user`
