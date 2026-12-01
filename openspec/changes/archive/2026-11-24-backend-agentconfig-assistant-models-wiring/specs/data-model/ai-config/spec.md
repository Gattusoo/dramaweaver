# Spec Delta

## MODIFIED Requirements

### Requirement: AgentConfig 助手模型字段契约

AgentConfig 序列化 SHALL 对创作助手相关字段采用写读不对称契约：写侧接受 `assistant_model_id`（AIModel 主键，可空）、`assistant_failover`（AIModel id 数组）、`assistant_budget`（对象，仅允许 `max_cost` / `max_collab_cost` / `max_iterations` / `max_tool_calls` / `max_tool_attempts` / `max_total_tool_attempts` / `tool_retry_backoff_ms`）与 `assistant_models`（多级助手模型三档字典）；读侧 SHALL 返回完整嵌套的 `assistant_model` 对象，SHALL NOT 回显 `assistant_model_id`，SHALL 原样回显 `assistant_models`（未配置时为空对象 `{}`）。`assistant_model_id` 指向的模型与 `assistant_failover` 中的每个模型 SHALL 支持工具调用（`capabilities.supports_tools=true`），否则 SHALL 返回 HTTP 400。白名单内每个字段 SHALL 被下游实际消费，SHALL NOT 出现"序列化器接受但消费方不读取"或"消费方读取但序列化器拒绝"的错配。

`null` 仅 SHALL 被金额类字段（`max_cost`、`max_collab_cost`）接受，语义为"显式不限制"；`max_iterations` 与 `max_tool_calls` SHALL 只接受正整数。韧性三字段（`max_tool_attempts` 单工具尝试上限、`max_total_tool_attempts` 整轮全局尝试上限、`tool_retry_backoff_ms` TRANSIENT 退避基数毫秒）SHALL 被序列化器接受，对应 `runner.budget_of` 已消费的 `DEFAULT_BUDGET` 键；三者 SHALL 只接受正整数（`max_total_tool_attempts` 额外接受 `0`，语义为按 `max_tool_calls * 2` 推导），SHALL NOT 接受 `null`。

`assistant_models` SHALL 仅接受对象，键白名单为 `small` / `medium` / `large`（未知键 SHALL 返回 HTTP 400，SHALL NOT 静默剔除——拼错档位名必须被拒绝而非误认为已生效）；每档值为 AIModel 主键或 `null`（`null` = 清空该档）；指向的模型 SHALL 满足 `model_type=LLM`、`is_active=true` 且所属供应商启用；`medium` / `large` 还 SHALL 满足 `capabilities.supports_tools=true`，`small` 允许无工具模型（运行期压缩/摘要以 `supports_tool_calls=False` 消费），否则 SHALL 返回 HTTP 400 带字段级错误。PATCH SHALL 按档合并（未提交档位保持不变，`null` 删除该档，显式 `{}` 清空全部）；PUT SHALL 整体替换。空对象或未配置 SHALL 保持单档回退语义（运行时 `select_model_for_task` 缺档回退 `assistant_model`，行为不变）。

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

#### Scenario: 协作费用上限可写入

- **WHEN** PATCH `assistant_budget` 为 `{"max_collab_cost": 2.5}`
- **THEN** 保存成功，生效值为 ¥2.50

#### Scenario: 协作费用上限显式不限制

- **WHEN** PATCH `assistant_budget` 为 `{"max_collab_cost": null}`
- **THEN** 保存成功，生效值为不限制

#### Scenario: 迭代次数拒绝 null

- **WHEN** PATCH `assistant_budget` 为 `{"max_iterations": null}`
- **THEN** 返回 HTTP 400

#### Scenario: 韧性重试上限可写入

- **WHEN** PATCH `assistant_budget` 为 `{"max_tool_attempts": 5, "tool_retry_backoff_ms": 500}`
- **THEN** 保存成功并回显，运行时韧性循环按新上限生效

#### Scenario: 全局尝试上限的推导值

- **WHEN** PATCH `assistant_budget` 为 `{"max_total_tool_attempts": 0}`
- **THEN** 保存成功，运行时按 `max_tool_calls * 2` 推导全局上限

#### Scenario: 韧性字段拒绝 null

- **WHEN** PATCH `assistant_budget` 为 `{"max_tool_attempts": null}`
- **THEN** 返回 HTTP 400

#### Scenario: 三档模型配置可写入

- **WHEN** PATCH `assistant_models` 为 `{"small": 1, "medium": 2, "large": 3}`（三个均为支持工具调用的启用 LLM）
- **THEN** 保存成功并原样回显，运行时按复杂度 <0.4 / 0.4-0.7 / >0.7 选档

#### Scenario: 未知档位键被拒绝

- **WHEN** PATCH `assistant_models` 为 `{"mid": 2}`
- **THEN** 返回 HTTP 400，说明仅接受 small/medium/large

#### Scenario: 清空单档

- **WHEN** PATCH `assistant_models` 为 `{"small": null}`
- **THEN** 保存成功，该档回退 `assistant_model` 单档语义

#### Scenario: 档位指向非 LLM 模型被拒绝

- **WHEN** PATCH `assistant_models` 为 `{"small": <某 IMAGE 模型 pk>}`
- **THEN** 返回 HTTP 400，说明档位模型须为 LLM（medium/large 还须支持工具调用）

#### Scenario: small 档允许无工具模型

- **WHEN** PATCH `assistant_models` 为 `{"small": <supports_tools=false 的启用 LLM pk>}`
- **THEN** 保存成功（该档供压缩/摘要以 `supports_tool_calls=False` 消费）

#### Scenario: PATCH 单档 null 不影响其他档

- **WHEN** 现有配置为 `{"small": 1, "medium": 2}`，PATCH 为 `{"small": null}`
- **THEN** 保存为 `{"medium": 2}`，`small` 回退 `assistant_model` 单档语义

#### Scenario: 未配置时读侧回显空对象

- **WHEN** GET 未配置 `assistant_models` 的配方
- **THEN** `assistant_models` 为 `{}`
