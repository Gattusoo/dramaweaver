# Spec Delta

## MODIFIED Requirements

### Requirement: 指数退避重试

系统 SHALL 对每个 provider 的调用失败执行指数退避重试，退避序列为 [1s, 2s, 4s]，重试次数取自 AIProvider.retry_count（默认 3）。重试耗尽后才触发降级。系统 SHALL 对幂等的 `LLM` 调用保持该重试。对于**非幂等**的生成类调用（`IMAGE`/`VIDEO`/`TTS`，服务端受理即计费），系统 SHALL NOT 在 5xx/超时后整段重跑生成；SHALL 仅记录失败并降级到下一 provider，避免对已受理+已计费的请求重复生成与重复计费。可选地 SHALL 记录孤儿 task 供后续回收。

#### Scenario: 重试后成功

- **WHEN** DeepSeek 第 1 次调用超时，等待 1s 后重试
- **THEN** 第 2 次调用成功，记录 retry_count=1，返回结果

#### Scenario: 重试耗尽后降级

- **WHEN** DeepSeek 重试 3 次全部失败
- **THEN** 触发降级，切换到 failover 链中的下一个 provider

#### Scenario: LLM 5xx 仍重试

- **WHEN** `LLM` 调用返回 5xx
- **THEN** 按指数退避重试，符合现有行为

#### Scenario: IMAGE 超时不重复生成

- **WHEN** `IMAGE` 生成在 provider 已受理后超时
- **THEN** 不发起第二次生成调用，记录失败并降级

## ADDED Requirements

### Requirement: 熔断打开的原子性

`record_failure` SHALL 以原子语义判定 CLOSED→OPEN 的跃迁：基于 `INCR` 的返回值（即该次失败的原子序号）判定是否到达阈值，仅到达阈值的那次调用 SHALL 执行 `_open`。并发失败 SHALL NOT 导致 `_open` 被调用多次或 `cooldown_until` 被重复后推。

#### Scenario: 并发失败不重复打开

- **WHEN** CLOSED 状态下两个 worker 并发失败，使错误计数从阈值-1 跨过阈值
- **THEN** `_open` 仅被执行一次，`cooldown_until` 不被后推额外周期
