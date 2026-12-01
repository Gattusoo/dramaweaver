# ai-gateway/provider-health Specification

## Purpose
定义 AI 供应商健康状态 API——提供实时 provider 状态、24h 统计、降级事件日志，供前端数据看板展示。

## Requirements

### Requirement: Provider 健康状态端点

系统 SHALL 提供 GET /api/ai-gateway/status/ 端点，返回所有 active provider 的实时状态：id、name、type、熔断器状态（CLOSED/OPEN/HALF_OPEN）、healthy 布尔值、24h 统计（total_calls、success_rate、avg_latency_ms、total_cost）、当前限流状态（current_rpm / max_rpm / current_concurrent / max_concurrent）。

#### Scenario: 查看全部 provider 状态

- **WHEN** admin 用户请求 GET /api/ai-gateway/status/
- **THEN** 返回所有 active provider 的健康状态和统计

#### Scenario: 熔断中的 provider

- **WHEN** SD provider 处于 OPEN 状态
- **THEN** 响应中 SD 的 state="OPEN", healthy=false

### Requirement: 降级事件日志

系统 SHALL 在 GET /api/ai-gateway/status/ 响应中包含 failover_events_24h 数组，列出过去 24 小时内的降级事件：时间、从哪个 provider 降级到哪个、原因（circuit_breaker_open / rate_limit_exceeded / timeout / error）。

#### Scenario: 查看降级事件

- **WHEN** 过去 24h 内 SD 熔断后降级到 Flux
- **THEN** 响应 failover_events_24h 包含 {time, from: "SD", to: "Flux", reason: "circuit_breaker_open"}

### Requirement: 连接测试端点

系统 SHALL 提供 POST /api/ai-gateway/providers/{id}/test/ 端点，向指定 provider 发送一个测试请求验证连通性，返回 {success, latency_ms, error}。

#### Scenario: 测试 provider 连通性

- **WHEN** admin 用户对 DeepSeek provider 调用 test 端点
- **THEN** 系统发送一个简单 LLM 请求，返回 {success: true, latency_ms: 350, error: null}
