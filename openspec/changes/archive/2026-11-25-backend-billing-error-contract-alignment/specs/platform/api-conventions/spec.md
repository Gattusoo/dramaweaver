# Spec Delta

## ADDED Requirements

### Requirement: 计费错误码与信封字段

系统 SHALL 将 HTTP 402 的默认业务码映射为 4001（积分不足）；当错误语义为每日渲染额度用完时，视图 SHALL 通过 `response.business_code = 4029` 显式覆盖默认映射。余额不足响应 SHALL 在信封**顶层**携带 `reason="insufficient_points"`、`needed`（需扣分，int）与 `balance`（当前余额，int 分），`data` SHALL 为 `null`；视图 SHALL NOT 把 `needed`/`balance` 放进 `data`——渲染器对含 `detail` 的错误强制 `data=null`，放进去会丢失。计费语义标记 SHALL 统一使用不与信封固定键冲突的键名（`reason`/`needed`/`balance`），后续计费业务码 SHALL 沿用 `response.business_code` 机制登记，SHALL NOT 为区分计费错误把 HTTP 状态包装成 200。

#### Scenario: 402 默认映射为 4001

- **WHEN** 视图返回 HTTP 402 且未显式设置 `business_code`
- **THEN** 信封 `code` 为 4001，`msg` 为可展示文案，`data` 为 null

#### Scenario: 每日渲染额度显式 4029

- **WHEN** 同步门禁因属主当日渲染时长超限拒绝
- **THEN** 信封 `code` 为 4029（覆盖 402 默认映射），顶层 `reason="daily_render_exhausted"`，`msg` 含当日用量/上限

#### Scenario: 余额不足金额字段在顶层

- **WHEN** 属主余额 100 分、预扣需要 500 分，同步门禁拒绝
- **THEN** 信封为 `{code:4001, msg, data:null, reason:"insufficient_points", needed:500, balance:100}`
- **AND** 客户端可直接读顶层 `needed`/`balance`，无需解析 msg 文本