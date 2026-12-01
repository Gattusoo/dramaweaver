# Spec Delta

## ADDED Requirements

### Requirement: AgentConfig 助手模型字段契约

AgentConfig 序列化 SHALL 对创作助手相关字段采用写读不对称契约：写侧接受 `assistant_model_id`（AIModel 主键，可空）、`assistant_failover`（AIModel id 数组）与 `assistant_budget`（对象，仅允许 `max_cost` / `max_iterations` / `max_tool_calls`，值为正数或 `null`）；读侧 SHALL 返回完整嵌套的 `assistant_model` 对象，SHALL NOT 回显 `assistant_model_id`。`assistant_model_id` 指向的模型与 `assistant_failover` 中的每个模型 SHALL 支持工具调用（`capabilities.supports_tools=true`），否则 SHALL 返回 HTTP 400。

#### Scenario: 读取配方

- **WHEN** 客户端 GET /api/agent-configs/{id}/
- **THEN** `assistant_model` 为嵌套 AIModel 对象
- **AND** 响应中不含 `assistant_model_id`

#### Scenario: 写入不支持工具调用的模型

- **WHEN** PATCH `assistant_model_id` 指向 `capabilities.supports_tools=false` 的模型
- **THEN** 返回 HTTP 400，说明助手模型须支持工具调用

#### Scenario: 预算字段白名单

- **WHEN** PATCH `assistant_budget` 含未知键或非正数值
- **THEN** 返回 HTTP 400
