# Spec Delta

## ADDED Requirements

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

#### Scenario: 三角色协作完成

- **WHEN** 用户 POST /api/assistant/sessions/{id}/collaborate/ 提交创作目标
- **THEN** 返回 202 与 `task_record_id`
- **AND** 轮次完成后产生 TASK/RESULT/FEEDBACK/COORDINATION 四类通信记录
- **AND** 会话中新增一条 assistant 消息，内容为导演整合后的最终文本

#### Scenario: 审稿失败降级

- **WHEN** 审稿角色的 LLM 调用抛错
- **THEN** 协作继续使用编剧初稿交给导演整合
- **AND** 轮次最终状态为 SUCCESS

### Requirement: 多候选竞争择优

当请求 `competitive=true` 时，系统 SHALL 以多个风格候选并行产出方案，审稿角色对每个候选打分，选择最高分候选进入导演整合；所有候选及分数 SHALL 记录到 `AgentCommunication`，不得只保留胜出方案。

#### Scenario: 竞争模式择优

- **WHEN** 用户以 `competitive=true` 和 3 个风格发起协作
- **THEN** 生成 3 份候选并将每份以 RESULT 记录落库
- **AND** 审稿以 FEEDBACK 记录各候选分数
- **AND** 最终 assistant 消息基于最高分候选

### Requirement: 自动启用与成本上限

现有助手循环 SHALL 在收到显式协作请求，或在 `ENABLE_MULTI_AGENT` 与 `ENABLE_AGENT_COLLABORATION` 均开启且任务复杂度超过阈值时进入多 Agent 流程；否则保持单 Agent 行为。多 Agent 轮次 SHALL 受会话费用上限与会话配置的 `max_collab_cost` 约束，达到上限时提前终止并保留已产出的部分结果。

#### Scenario: 开关关闭保持单 Agent

- **WHEN** `ENABLE_MULTI_AGENT=False`
- **THEN** 普通消息轮次不会触发协作
- **AND** 显式协作接口返回 400 提示未启用

#### Scenario: 成本上限提前终止

- **WHEN** 多 Agent 轮次累计费用达到上限
- **THEN** 不再发起新的 Agent 调用
- **AND** 轮次以 `budget_exceeded` 结束并保留已记录的部分通信与结果文本
