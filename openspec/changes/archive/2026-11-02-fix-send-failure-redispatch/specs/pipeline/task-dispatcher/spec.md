# Spec Delta

## ADDED Requirements

### Requirement: 消息发送失败可重派

系统 SHALL 在 Celery 消息发送失败（broker 不可用，`send_task` 返回 None）时，将该 TaskRecord 标记为 FAILED 并记录原因；FAILED 记录不得被当作进行中任务而阻塞后续派发，broker 恢复后系统 SHALL 可重新派发。

#### Scenario: 发送失败标记为失败

- **WHEN** broker 不可用，`send_task` 返回 None
- **THEN** 对应 TaskRecord status 变为 FAILED，error_message 记录发送失败原因

#### Scenario: 失败记录不阻塞重派

- **WHEN** 某集存在 FAILED 的消息发送失败记录，broker 已恢复
- **THEN** 后续触发可重新派发该任务，创建新的 PENDING TaskRecord
