# ai-gateway/rate-limit 补充规格：并发租约申请原子性

> 来源：2026-12-07 全量验证发现既有并发测试失败（R8 flaky 即缺陷）；D-033 行为性修改补 delta。

## ADDED Requirements

### Requirement: 并发租约申请原子化

并发限流 acquire 的「清理过期成员 → 计数 → 写入新租约」SHALL 对同一供应商
原子执行，SHALL NOT 允许并发请求同时通过上限检查。Redis 实现 SHALL 使用
乐观事务（WATCH/MULTI）冲突重试；内存实现 SHALL 使用进程内锁（acquire、
release 等 ZSET 变更共用同一锁）。存储异常时 SHALL 降级到同一 store 实例的
进程内内存实现，并在该实例内保持原子语义；该降级为 fail-open，跨进程状态
不再共享。RPM 固定窗口语义不变。

#### Scenario: 并发申请不超限

- **WHEN** 20 个线程同时 `try_acquire(max_rpm=100, max_concurrent=3)`
- **THEN** 恰好 3 个成功，`current_concurrent` / `current_rpm` 均为 3
- **AND** MemoryStore 与 RedisStore（fakeredis）行为一致

#### Scenario: 并发 acquire/release 交错

- **WHEN** 12 个线程循环 acquire 并 release 同一供应商的并发槽位
- **THEN** 不抛异常（含字典迭代期间变更）
- **AND** 结束后 `current_concurrent` 回到 0，任何时刻不超过上限

#### Scenario: Redis 异常降级

- **WHEN** `RedisStore` 的 `pipeline`/`execute` 抛 `redis.ConnectionError`
- **THEN** 本次 acquire 降级到该实例的内存存储
- **AND** 20 个并发请求仍恰好放行 3 个（实例内原子语义保持），并记录告警
