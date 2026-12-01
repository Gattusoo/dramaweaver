# Spec Delta

## ADDED Requirements

### Requirement: 会话与轮次

系统 SHALL 支持用户针对某个短剧创建助手会话。每条用户消息 SHALL 创建一条 ASSISTANT_TURN 类型的 TaskRecord，并由 Celery 异步执行 agent 循环。同一会话同一时刻 SHALL 只允许一个运行中的轮次，并发提交 SHALL 返回 409。会话 SHALL 只对创建者可读写，管理员可读。

#### Scenario: 并发提交

- **WHEN** 上一轮尚未结束时用户又发了一条消息
- **THEN** 返回 409，不创建新的 TaskRecord

### Requirement: 事件流

agent 循环 SHALL 将 message、tool_call、tool_result、proposal、error、budget_exceeded、cancelled、done 事件写入会话对应的 Redis Stream。系统 SHALL 提供基于 cursor 的长轮询接口，单次最长阻塞 25 秒。持久化数据以数据库中的 AssistantMessage 为准，Stream 只用于实时推送。

#### Scenario: 刷新后续接

- **WHEN** 用户在一轮对话执行中刷新页面
- **THEN** 前端拉取会话详情获得已落库的消息，再用最后的 cursor 继续订阅，看到后续事件和 done

### Requirement: 预算与取消

每轮 SHALL 受 assistant_budget 的 max_iterations、max_tool_calls 约束，会话累计费用 SHALL 受 max_cost 约束；超出时 SHALL 终止本轮并发出 budget_exceeded。用户 SHALL 能取消运行中的轮次，循环在下一次迭代前检查并退出。所有模型调用 SHALL 写入 CostRecord，并关联 ASSISTANT_TURN TaskRecord。

#### Scenario: 超出预算

- **WHEN** 会话累计费用达到 max_cost
- **THEN** 本轮停止，事件流收到 budget_exceeded，后续消息仍可提交，但会立即被拒绝，直到管理员调高预算

### Requirement: 工具隔离

工具 SHALL 只能访问会话所属短剧的数据，SHALL 忽略模型传入的 play 标识。工具入参 SHALL 经过 JSON schema 校验。资产文本 SHALL 只出现在 tool_result 中，不拼入 system prompt。

#### Scenario: 跨剧访问

- **WHEN** 模型调用 get_scene，传入的是另一部短剧的 scene_id
- **THEN** 工具返回"未找到"错误，不泄露数据
