# Spec Delta

## MODIFIED Requirements

### Requirement: 自动启用与成本上限

现有助手循环 SHALL 在收到显式协作请求，或在 `ENABLE_MULTI_AGENT` 与 `ENABLE_AGENT_COLLABORATION` 均开启且任务复杂度超过阈值时进入多 Agent 流程；否则保持单 Agent 行为。多 Agent 轮次 SHALL 受会话费用上限与会话配置的 `max_collab_cost` 约束，达到上限时提前终止并保留已产出的部分结果。

`max_collab_cost` SHALL 具有系统默认值 ¥1.00，使**自动触发**的协作路径在用户未配置预算时仍受约束。用户 SHALL 能显式选择不限制（将该字段置为 `null`），此时协作轮次不受该字段约束，但仍受会话 `max_cost` 约束（若已配置）。

费用上限 SHALL 按整轮累计口径在角色内部持续生效：系统 SHALL 以轮次累计费用与上限比较来判断是否终止，SHALL NOT 以单个角色的增量费用与整轮上限比较，否则每个角色都会认为自己拥有完整的一份额度，使单角色可越过上限。上限检查 SHALL 在角色执行过程中的每次模型调用之前进行，SHALL NOT 只在角色之间进行。

多 Agent 轮次消耗的 token SHALL 计入会话的 token 统计，与单 Agent 轮次口径一致；协作路径提前结束 SHALL NOT 成为 token 统计的豁免。

#### Scenario: 开关关闭保持单 Agent

- **WHEN** `ENABLE_MULTI_AGENT=False`
- **THEN** 普通消息轮次不会触发协作
- **AND** 显式协作接口返回 400 提示未启用

#### Scenario: 未配置预算时使用默认上限

- **WHEN** 会话所属配方未配置 `max_collab_cost`，一轮协作被自动触发
- **THEN** 该轮协作受 ¥1.00 上限约束
- **AND** 达到上限时提前终止并保留已产出的部分结果

#### Scenario: 显式选择不限制

- **WHEN** 用户把 `max_collab_cost` 显式配置为 `null`
- **THEN** 协作轮次不受该字段约束（仍受已配置的会话 `max_cost` 约束）

#### Scenario: 自定义上限生效

- **WHEN** 用户把 `max_collab_cost` 配置为 ¥0.50
- **THEN** 协作轮次在累计费用达到 ¥0.50 时终止

#### Scenario: 成本上限提前终止

- **WHEN** 多 Agent 轮次累计费用达到上限
- **THEN** 不再发起新的 Agent 调用
- **AND** 轮次以 `budget_exceeded` 结束并保留已记录的部分通信与结果文本

#### Scenario: 单个角色不得越过轮次上限

- **WHEN** 轮次已消耗部分费用，某角色开始执行
- **THEN** 该角色执行结束后的轮次总费用不超过上限
- **AND** 该角色不拥有独立于轮次的完整额度

#### Scenario: 多角色连续执行不累计越界

- **WHEN** 一轮协作依次执行三个角色，每个角色都在接近上限时结束
- **THEN** 三个角色执行完毕后的轮次总费用不超过上限

#### Scenario: 协作轮次累计 token

- **WHEN** 一轮协作正常完成
- **THEN** 会话的 token 统计包含该轮全部角色的输入与输出 token
- **AND** 统计口径与单 Agent 轮次一致
