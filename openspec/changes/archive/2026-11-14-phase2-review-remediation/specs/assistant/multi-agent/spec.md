# Spec Delta

## ADDED Requirements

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
