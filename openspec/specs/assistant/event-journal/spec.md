# assistant/event-journal Specification

## Purpose

运行事件持久日志（journal）与恢复：`AssistantRunEvent` 为事实源，per-run 单调 seq，先提交 journal 再推送实时流（实时流只是加速器，TTL/掉线不丢事实）；`AssistantRunSnapshot` 保存恢复所需上下文（上下文、计划游标、待审批）；恢复幂等按 (run, 工具名, 参数 hash) 复用已完成结果；副作用工具崩溃后转 RECOVERY_REQUIRED，不自动重试。

## Requirements

### Requirement: 持久事件日志

系统 SHALL 提供 `AssistantRun`、`AssistantRunEvent` 与 `AssistantRunSnapshot`。事件 SHALL 在 run 内以从 1 递增的 `seq` 唯一排序，并满足 `unique(run_id, seq)`。写入 SHALL 在同一事务内追加事件并更新 `last_seq`，事务提交后再推送实时流；实时流失败 SHALL 只记日志，客户端 SHALL 能通过 `after_seq` 从日志补齐。

#### Scenario: 事件顺序唯一

- **WHEN** 同一 run 连续写入多个事件
- **THEN** `seq` 连续、唯一且可按 `after_seq` 读取

#### Scenario: 实时流失败不丢事件

- **WHEN** 事务提交后实时推送失败
- **THEN** 事件仍在日志中，客户端重连后可补齐

#### Scenario: payload 上限

- **WHEN** 单事件 payload 超过 64 KB
- **THEN** 截断并标记 `truncated=true`

### Requirement: 恢复与幂等

系统 SHALL 通过租约与 `lease_epoch` fencing 保证同一 run 只有一个 worker 写入。恢复 SHALL 先校验 RunSpec 兼容性，再加载最新快照并重放后续事件；不兼容或副作用结果未知时 SHALL 转 `RECOVERY_REQUIRED`，SHALL NOT 自动重试。同一 `idempotency_key` 的重复提交 SHALL 返回已有 run。

#### Scenario: 崩溃后恢复

- **WHEN** worker 在工具执行中被终止后重新获取租约
- **THEN** 从最后一个已完成步骤继续

#### Scenario: 旧 worker 写入被拒

- **WHEN** 租约已被新 worker 接管后旧 worker 尝试写入
- **THEN** 写入因 epoch 不匹配被拒绝

#### Scenario: 契约不兼容

- **WHEN** 当前模板、记忆版本、工具面、模型、预算、profile 或模式任一配置字段与 RunSpec 不兼容
- **THEN** 写 `recovery_required` 事件并等待人工处理

#### Scenario: 重复提交

- **WHEN** 客户端以相同 `idempotency_key` 再次提交
- **THEN** 返回已有 run，不创建新运行

### Requirement: 事件读取

系统 SHALL 提供按 run 读取事件、SSE 订阅与运行摘要接口，支持 `after_seq` 与分页上限。读取 SHALL 受会话所有者或管理员权限约束。

#### Scenario: 断线重连

- **WHEN** 客户端带最后收到的 `after_seq` 重连
- **THEN** 只收到之后的事件，不丢不重
