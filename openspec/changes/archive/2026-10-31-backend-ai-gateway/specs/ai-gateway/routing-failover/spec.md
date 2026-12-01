# Spec Delta

## Purpose

定义 AI Gateway 的路由决策、A+B 混合降级链、熔断器和限流机制，保障 AI 调用链路在多 provider 环境下稳定运行。

## ADDED Requirements

### Requirement: 三层路由决策

系统 SHALL 对每次 AI 调用执行三层路由决策：(1) 从 AgentConfig 读取主模型 FK -> 确定 AIModel -> 确定 AIProvider；(2) 检查该 provider 的熔断器状态，OPEN 则跳过；(3) 检查该 provider 的限流状态，超 RPM 或并发数则等待或降级。三层均通过后才调用适配器。

#### Scenario: 正常路由

- **WHEN** 收到 IMAGE_GEN 调用请求，AgentConfig.image_model 指向 SD-XL
- **THEN** 路由层读 AIModel -> AIProvider(SD本地, priority=1)，熔断器 CLOSED，限流未超限，调用 SDImageAdapter

#### Scenario: 熔断跳过

- **WHEN** 主 provider 熔断器状态为 OPEN
- **THEN** 路由层跳过该 provider，进入降级链查找下一个可用 provider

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

系统 SHALL 对每个 provider 的调用失败执行指数退避重试，退避序列为 [1s, 2s, 4s]，重试次数取自 AIProvider.retry_count（默认 3）。重试耗尽后才触发降级。

#### Scenario: 重试后成功

- **WHEN** DeepSeek 第 1 次调用超时，等待 1s 后重试
- **THEN** 第 2 次调用成功，记录 retry_count=1，返回结果

#### Scenario: 重试耗尽后降级

- **WHEN** DeepSeek 重试 3 次全部失败
- **THEN** 触发降级，切换到 failover 链中的下一个 provider
