# assistant/trace Specification Delta

## MODIFIED Requirements

### Requirement: 工具调用的韧性画像

每个 tool_call span SHALL 记录 tool、args_summary、is_error、attempts、retries、repaired、error_class，反映该调用的重试与修复过程。

存在 active plan 且处于 `execute` 模式时，tool_call span SHALL 额外记录 `plan_id`、`revision_no`、`step_id`；无计划或未绑定步骤时这些字段 SHALL 为空或省略。计划步骤归因 SHALL 使用显式 `plan_step_id`，SHALL NOT 按工具名推断。`plan` 模式与 advisory 模式的启发式推进 SHALL NOT 写入 `step_id` 归因。

#### Scenario: 经重试成功的工具

- **WHEN** 某 TRANSIENT 工具调用重试 1 次后成功
- **THEN** 该 tool_call span 的 attempts 为 2、retries 为 1、status 为 ok

#### Scenario: 计划步骤归因

- **WHEN** `execute` 模式下副作用工具带 `plan_step_id` 并完成步骤
- **THEN** 该 tool_call span 记录 plan_id、revision_no、step_id
- **AND** 可按 step_id 聚合该步骤的模型/工具成本

#### Scenario: advisory 模式不伪造步骤归因

- **WHEN** 未进入 `execute` 模式，仅启用 advisory 规划
- **THEN** tool_call span 不写入 step_id 归因，只保留现有工具字段
