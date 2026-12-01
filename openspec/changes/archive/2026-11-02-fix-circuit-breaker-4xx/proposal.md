# Proposal

## Why

熔断器按失败计数触发，但 `_try_provider` 对**所有** `_invoke` 异常一律 `record_failure`：HTTP 4xx（请求/权限/业务错误、429 限流）也被计为服务故障并参与重试。4xx 说明服务**可达但拒绝**，不是服务不可用——持续 4xx 不应打开熔断（熔断会阻断所有请求），且非限流 4xx 重试同样失败浪费配额。

## What Changes

- `_try_provider`（gateway.py）except 块区分异常：`exc.response.status_code` 为 4xx 时**不计入熔断**（`record_success` 使熔断视为健康）——
  - 429（限流）：退避重试（`retry_count+1` 次），不熔断
  - 其他 4xx：不重试（同样错误会再失败），直接降级到下一候选
  - 5xx / 网络错误：继续按原逻辑 `record_failure` + 重试
- 新增回归测试：4xx 连续达阈值不打开熔断、429 重试不熔断、5xx 仍打开熔断（对照）

## Non-goals

- 不改熔断器状态机（CLOSED/OPEN/HALF_OPEN 与冷却/探测逻辑不变）
- 不区分 401/403 等鉴权类错误的特殊处理（统一按 4xx 不熔断）

## Capabilities

### Modified Capabilities

- `ai-gateway/routing-failover`：新增"客户端错误不触发熔断"需求
