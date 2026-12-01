# Spec Delta

## ADDED Requirements

### Requirement: 客户端错误不触发熔断

系统 SHALL 在适配器调用返回 HTTP 4xx（请求/权限/业务错误、429 限流）时不将其计入熔断失败计数（服务可达但拒绝，非服务故障）；429 限流时系统 SHALL 退避重试，其他 4xx 时系统 SHALL NOT 重试并降级到下一候选。5xx 与网络错误 SHALL 继续按原逻辑计入熔断并重试。

#### Scenario: 连续 4xx 不打开熔断

- **WHEN** provider 连续返回 HTTP 4xx 达熔断阈值
- **THEN** 熔断器保持 CLOSED，不因 4xx 打开

#### Scenario: 429 限流退避重试

- **WHEN** provider 返回 HTTP 429
- **THEN** 系统退避后重试（共 retry_count+1 次），不计入熔断

#### Scenario: 5xx 仍打开熔断

- **WHEN** provider 连续返回 HTTP 5xx 达熔断阈值
- **THEN** 熔断器转为 OPEN（对照：服务端故障仍按原逻辑熔断）
