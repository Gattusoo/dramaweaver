# assistant/multi-agent Specification

## Purpose

为创作助手提供角色化多 Agent 协作能力：以编剧 / 审稿 / 导演 / 协调者四个角色分工完成复杂创作任务，通过结构化通信记录与事件流暴露协作过程，并在多候选竞争模式下择优；所有调用受会话费用上限约束，任一角色不可用时降级而不使整轮失败。

## Requirements

### Requirement: Agent 角色注册表

系统 SHALL 提供 `AgentRole` 角色注册表，字段包括唯一名称、展示名、描述、系统提示、可用工具白名单与模型配置。系统 SHALL 预置四个启用角色：`writer`（编剧）、`critic`（审稿）、`director`（导演）、`coordinator`（协调者）。角色可停用；停用角色 SHALL 不参与协作。

#### Scenario: 预置角色可用

- **WHEN** 数据库迁移完成
- **THEN** `AgentRole` 中存在 writer / critic / director / coordinator 四条 `is_active=True` 记录
- **AND** 每条记录都有非空 `system_prompt` 与 `tools` 白名单

#### Scenario: 停用角色被跳过

- **WHEN** `critic` 角色被置为 `is_active=False` 后发起协作
- **THEN** 协作流程不调用审稿角色，并由协调者降级为无审稿的整合流程

### Requirement: Agent 间通信协议

系统 SHALL 记录 Agent 间通信到 `AgentCommunication`，类型限定为 `TASK`、`RESULT`、`FEEDBACK`、`COORDINATION`。每条通信 SHALL 包含发送方、接收方、内容与关联会话/轮次，并 SHALL 通过事件流推送 `agent_communication` 事件。

#### Scenario: 任务分配与结果返回落库

- **WHEN** 协调者把任务分配给编剧
- **THEN** 新增一条 `kind=TASK`、sender=coordinator、recipient=writer 的记录
- **AND** 编剧完成后新增一条 `kind=RESULT`、sender=writer、recipient=coordinator 的记录
- **AND** 事件流中可读到对应的 `agent_communication` 事件

### Requirement: 协作编排

协调者 SHALL 对复杂目标执行"分解 → 分配 → 审稿 → 整合"流程：编剧产出初稿，审稿角色按剧情逻辑/对白质量/节奏/吸引力打分并给出改进建议（分数与建议以 FEEDBACK 记录），导演角色整合为最终交付文本。任一角色不可用或 LLM 调用失败时，流程 SHALL 降级继续而非整轮失败。

竞争择优时系统 SHALL 生成结构化决策解释（选中候选索引/风格/总分/各候选对比/择优依据文案），SHALL 随协作结果与协调者事件披露，并 SHALL 指示整合角色在交付中说明方案选择理由。决策解释 SHALL 从既有打分数据确定性生成，SHALL NOT 额外调用模型；全部候选无有效打分时 SHALL 以兜底文案说明。非竞争模式 SHALL NOT 生成决策解释。

#### Scenario: 三角色协作完成

- **WHEN** 用户 POST /api/assistant/sessions/{id}/collaborate/ 提交创作目标
- **THEN** 返回 202 与 `task_record_id`
- **AND** 轮次完成后产生 TASK/RESULT/FEEDBACK/COORDINATION 四类通信记录
- **AND** 会话中新增一条 assistant 消息，内容为导演整合后的最终文本

#### Scenario: 审稿失败降级

- **WHEN** 审稿角色的 LLM 调用抛错
- **THEN** 协作继续使用编剧初稿交给导演整合
- **AND** 轮次最终状态为 SUCCESS

#### Scenario: 择优决策解释

- **WHEN** 竞争模式完成择优且候选有有效打分
- **THEN** 协作结果携带结构化决策解释（选中索引/风格/分数/候选对比/依据文案），整合角色的任务包含说明选择理由的指令

#### Scenario: 无打分的兜底

- **WHEN** 竞争模式审稿未产出任何有效分数
- **THEN** 决策解释以兜底文案说明取首个有产出的候选，不抛错

#### Scenario: 非竞争无解释

- **WHEN** 协作以非竞争模式执行
- **THEN** 协作结果的决策解释字段为空

### Requirement: 多候选竞争择优

当请求 `competitive=true` 时，系统 SHALL 以多个风格候选并行产出方案，审稿角色对每个候选打分，选择最高分候选进入导演整合；所有候选及分数 SHALL 记录到 `AgentCommunication`，不得只保留胜出方案。

#### Scenario: 竞争模式择优

- **WHEN** 用户以 `competitive=true` 和 3 个风格发起协作
- **THEN** 生成 3 份候选并将每份以 RESULT 记录落库
- **AND** 审稿以 FEEDBACK 记录各候选分数
- **AND** 最终 assistant 消息基于最高分候选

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

### Requirement: 角色工具调用配对完整性

角色的单次模型响应可能包含多个 `tool_use` 块，而单轮实际执行数受上限约束。系统 SHALL 让每一个 `tool_use` 都获得恰好一个 `tool_result`：超出上限或角色无权限的调用 SHALL 以 `is_error=true` 的错误结果应答，而不是静默丢弃。该约束 SHALL 与主 Agent 循环一致，避免下一次模型调用因协议配对缺失被供应商拒绝。

#### Scenario: 超限工具补错误结果

- **WHEN** 角色一次返回 8 个 `tool_use` 且单轮上限为 6
- **THEN** 前 6 个正常执行，后 2 个得到 `is_error=true` 的 `tool_result`
- **AND** 下一次模型调用中的 `tool_result` 数量与上一条 assistant 消息的 `tool_use` 数量相等

#### Scenario: 越权工具补错误结果

- **WHEN** 角色调用了不在其工具白名单内的工具
- **THEN** 该 `tool_use` 得到 `is_error=true` 的 `tool_result`
- **AND** 错误文本说明无权调用
