# ai-gateway/routing-failover Specification

## Purpose
定义 AI Gateway 的路由决策、A+B 混合降级链、熔断器和限流机制，保障 AI 调用链路在多 provider 环境下稳定运行。

## Requirements

### Requirement: 三层路由决策

系统 SHALL 对每次 AI 调用执行三层路由决策：(1) 从 AgentConfig 读取主模型 FK -> 确定 AIModel -> 确定 AIProvider；(2) 检查该 provider 的熔断器状态，OPEN 则跳过；(3) 检查该 provider 的限流状态，超 RPM 或并发数则等待或降级。三层均通过后才调用适配器。

助手聊天调用 SHALL 额外支持按任务复杂度的多级模型选择：配置了多档模型时，低复杂度任务用小档位、高复杂度任务用大档位；对应档位未配置 SHALL 回退默认助手模型（行为与单档配置一致）。摘要类辅助调用 SHALL 优先使用小档位模型。

#### Scenario: 正常路由

- **WHEN** 收到 IMAGE_GEN 调用请求，AgentConfig.image_model 指向 SD-XL
- **THEN** 路由层读 AIModel -> AIProvider(SD本地, priority=1)，熔断器 CLOSED，限流未超限，调用 SDImageAdapter

#### Scenario: 熔断跳过

- **WHEN** 主 provider 熔断器状态为 OPEN
- **THEN** 路由层跳过该 provider，进入降级链查找下一个可用 provider

#### Scenario: 简单任务用小模型

- **WHEN** 助手轮次复杂度低于下阈值且配置了小档位模型
- **THEN** 该轮次使用小档位模型发起调用

#### Scenario: 未配置档位回退

- **WHEN** 对应复杂度档位未配置模型
- **THEN** 回退默认助手模型，调用行为与单档配置一致

### Requirement: A+B 混合降级链

系统 SHALL 先检查 AgentConfig 的配方级 failover 字段（方案 A），有值时按数组顺序尝试备用模型。failover 字段为 null 或空时 fallback 到全局 AIProvider.priority 排序（方案 B）。降级时 SHALL 跳过已尝试的 provider 和熔断状态为 OPEN 的 provider。

#### Scenario: 配方级降级生效

- **WHEN** AgentConfig.llm_failover=[GPT-4o_id, Qwen-Max_id]，主模型 deepseek-v3 重试耗尽后失败
- **THEN** 系统按 llm_failover 顺序尝试 GPT-4o（检查熔断+限流），成功则返回

#### Scenario: 空 failover fallback 全局

- **WHEN** AgentConfig.llm_failover=null，主模型失败
- **THEN** 系统查询同 provider_type=LLM 的所有 active provider 按 priority 排序，跳过已尝试和熔断中的，选下一个

### Requirement: 熔断器三态状态机

系统 SHALL 为每个 AIProvider 维护熔断器状态（CLOSED / OPEN / HALF_OPEN），存储在 Redis 中供多 Celery worker 共享。CLOSED 状态下连续错误数达到阈值（默认 5）时转为 OPEN。OPEN 状态下不发送请求，冷却时间（默认 30s）后转为 HALF_OPEN。HALF_OPEN 放行 1 个探测请求，成功则 CLOSED，失败则 OPEN（冷却时间翻倍）。

#### Scenario: 连续失败触发熔断

- **WHEN** SD provider 连续失败 5 次
- **THEN** 熔断器转为 OPEN，后续请求跳过 SD，降级到 Flux

#### Scenario: 冷却后探测恢复

- **WHEN** SD provider OPEN 状态冷却 30s 后
- **THEN** 转为 HALF_OPEN，放行 1 个探测请求，成功则 CLOSED 恢复正常

### Requirement: Redis 限流

系统 SHALL 通过 Redis 实现两种限流：(1) RPM（每分钟请求数）：INCR provider:{id}:rpm + EXPIRE 60s，超 max_rpm 则拒绝/排队；(2) 并发数：INCR provider:{id}:conc，请求完成后 DECR，超 max_concurrent 则排队。排队等待 5s 后仍超限则降级到下一个 provider。

#### Scenario: RPM 超限降级

- **WHEN** DeepSeek 当前 RPM=60（达到 max_rpm），新请求到来
- **THEN** 系统等待 5s，RPM 仍超限，降级到 OpenAI

#### Scenario: 并发数控制

- **WHEN** SD 当前并发=5（达到 max_concurrent），新请求到来
- **THEN** 系统等待 5s，并发仍满，降级到 Flux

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

### Requirement: 熔断打开的原子性

`record_failure` SHALL 以原子语义判定 CLOSED→OPEN 的跃迁：基于 `INCR` 的返回值（即该次失败的原子序号）判定是否到达阈值，仅到达阈值的那次调用 SHALL 执行 `_open`。并发失败 SHALL NOT 导致 `_open` 被调用多次或 `cooldown_until` 被重复后推。

#### Scenario: 并发失败不重复打开

- **WHEN** CLOSED 状态下两个 worker 并发失败，使错误计数从阈值-1 跨过阈值
- **THEN** `_open` 仅被执行一次，`cooldown_until` 不被后推额外周期
