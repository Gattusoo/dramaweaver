# ai-gateway/rate-limit Specification

## Purpose
定义供应商限流的租约语义：RPM 固定窗口与并发槽位的 ZSET 租约（崩溃泄漏回收、精确释放、可配租约时长），store 双实现行为一致。

## Requirements

### Requirement: 并发限流租约

供应商并发限流 SHALL 以租约（ZSET 成员）实现：acquire 时先清理过期成员（ZREMRANGEBYSCORE），成员数达上限则拒绝；每次 acquire 写入唯一成员（score = 过期时间戳），release 按成员精确删除（幂等）。租约时长 SHALL 可配置（`RATE_LIMIT_LEASE_SECONDS`，默认 600 秒）。进程崩溃后泄漏的租约 SHALL 在过期后被后续 acquire 自动回收，不依赖请求流量维持 TTL。RPM 限流 SHALL 保持固定窗口语义不变。store（Redis/Memory）双实现行为 SHALL 一致。

#### Scenario: 崩溃泄漏回收

- **WHEN** 持有租约的进程崩溃（未 release），租约过期后新请求 acquire
- **THEN** 过期成员被清理，新请求正常获得槽位

#### Scenario: 租约换代后精确释放

- **WHEN** 旧租约过期被回收、新请求持有新租约后，旧进程的 release 到达
- **THEN** 旧 release 为 no-op，不误减新持有者的计数

#### Scenario: release 幂等

- **WHEN** 同一租约成员被重复 release
- **THEN** 第二次及以后为 no-op，计数不变

#### Scenario: 持续流量下泄漏仍回收

- **WHEN** 并发计数有泄漏成员且持续有新请求
- **THEN** 泄漏成员到期即被清理（TTL 不因新请求顺延）

#### Scenario: RPM 窗口不变

- **WHEN** 供应商配置 max_rpm
- **THEN** 计数按 60s 固定窗口重置，行为与租约化之前一致
