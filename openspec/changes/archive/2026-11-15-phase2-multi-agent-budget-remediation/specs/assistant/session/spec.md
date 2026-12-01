# Spec Delta

## MODIFIED Requirements

### Requirement: 预算与取消

每轮 SHALL 受 assistant_budget 的 max_iterations、max_tool_calls 约束，会话累计费用 SHALL 受 max_cost 约束；超出时 SHALL 终止本轮并发出 budget_exceeded。用户 SHALL 能取消运行中的轮次，循环在下一次迭代前检查并退出。所有模型调用 SHALL 写入 CostRecord，并关联 ASSISTANT_TURN TaskRecord。

预算字段 SHALL 区分"未配置"与"显式不限制"两种状态：字段缺失 SHALL 使用系统默认值；字段显式为 `null` SHALL 表示不限制并覆盖默认值；正数 SHALL 表示限制到该值。系统 SHALL NOT 把用户显式提交的 `null` 当作未配置而回退到默认值，否则用户将无法关闭一项默认开启的限制。

`null` 仅 SHALL 被金额类字段（`max_cost`、`max_collab_cost`）接受。"不限制"对迭代次数与工具调用次数没有合理语义，且这些字段由下游按整数消费，因此 `max_iterations` 与 `max_tool_calls` SHALL 拒绝 `null`。

#### Scenario: 超出预算

- **WHEN** 会话累计费用达到 max_cost
- **THEN** 本轮停止，事件流收到 budget_exceeded，后续消息仍可提交，但会立即被拒绝，直到管理员调高预算

#### Scenario: 字段缺失使用默认值

- **WHEN** assistant_budget 未包含 `max_collab_cost`
- **THEN** 生效值为系统默认值 ¥1.00

#### Scenario: 显式不限制覆盖默认值

- **WHEN** assistant_budget 显式包含 `max_collab_cost: null`
- **THEN** 生效值为不限制，不回落默认值

#### Scenario: 迭代次数不接受不限制

- **WHEN** 客户端提交 `max_iterations: null` 或 `max_tool_calls: null`
- **THEN** 返回 400，说明该字段须为正整数
