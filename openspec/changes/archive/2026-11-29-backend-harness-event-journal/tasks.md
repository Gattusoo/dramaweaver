# Tasks

> 实施顺序：先完成第 0 节（用户可读运行摘要，原 P0-2），再进入第 1-9 节（事件日志与恢复）。

## 0. 第一阶段：RunSpec 与用户可读摘要（原 P0-2）

- [x] 0.1 先落地 `AssistantRun` 与迁移（字段见 1.1；事件/快照表第二阶段补）
- [x] 0.2 新增 `apps/creation/assistant/run_spec.py`：冻结 `RunSpec`，身份/配置/上下文分层（含 `policy_profile`）
- [x] 0.3 配置字段与 `spec_hash`：稳定 JSON + SHA-256；身份/上下文不参与；8 KB 上限与 `truncated`
- [x] 0.4 实际 prompt hash：归一化 `MEM-*` / `MEMREC-*` 随机围栏；同状态两次稳定
- [x] 0.5 工具面：P0-1 `manifest_hash` + 实际 schema hash；动态工具按未知标记；技能只存元数据/hash
- [x] 0.6 runner：单 Agent 在协作决策后、工具循环前构建并写 `AssistantRun`；协作轮最小摘要；不写 `input_summary`；失败仅日志
- [x] 0.7 `GET /api/assistant/runs/{run_id}` 用户摘要：模型、工具/技能、耗时、费用、状态/失败原因；`diagnostics` 仅 owner/admin
- [x] 0.8 单测：hash 稳定、重派不复制、协作轮、合成记录、摘要字段/权限、失败不阻断、超限截断
- [x] 0.9 `docs/API.md`；回归：assistant 测试全绿

## 1. 模型与迁移

- [x] 1.1 `AssistantRun`：task/session/play、run_spec、last_seq、lease 字段、idempotency_key（0.1 已建，第二阶段复核）
- [x] 1.2 `AssistantRunEvent`：run、seq、type、payload、schema_version
- [x] 1.3 `AssistantRunSnapshot`：run one-to-one、last_seq、state、digests
- [x] 1.4 唯一约束 `(run_id, seq)` 与查询索引
- [x] 1.5 迁移：事件/快照表 + 索引（Run 表已在 0.1，可回滚）

## 2. Journal 写入

- [x] 2.1 `append_event(run, type, payload)`：事务内分配 seq 并更新 `last_seq`
- [x] 2.2 唯一冲突重试（最多 3 次）
- [x] 2.3 payload 白名单与 64 KB 截断
- [x] 2.4 事务提交后再 `emit` 实时流；失败仅日志
- [x] 2.5 单测：seq 连续、并发写不重复、截断标记

## 3. 读取

- [x] 3.1 `read_events(run_id, after_seq, limit)`
- [x] 3.2 `GET /api/assistant/runs/{run_id}/events`
- [x] 3.3 `GET /api/assistant/runs/{run_id}/stream`（SSE，支持 `after_seq`）
- [x] 3.4 `GET /api/assistant/runs/{run_id}` 摘要 + 快照
- [x] 3.5 权限：会话所有者 / 管理员

## 4. Run 生命周期

- [x] 4.1 `run_assistant_turn` 创建/复用 `AssistantRun`
- [x] 4.2 RunSpec 由 `run_spec.py` 构建并写入 `AssistantRun`；不读取/写入 `input_summary`
- [x] 4.3 结束/失败/取消写对应事件
- [x] 4.4 trace 关联 `run_id`

## 5. Lease 与恢复

- [x] 5.1 获取 lease：`lease_epoch + 1`、`lease_expires_at`
- [x] 5.2 心跳续租（15s）
- [x] 5.3 旧 epoch 写入被拒绝（fencing）
- [x] 5.4 `resume_run`：RunSpec 配置字段全量兼容校验，返回变化项
- [x] 5.5 加载 snapshot + 重放事件，重建工具/审批/计划/预算（审批与计划字段为 P1-1/P1-3 占位）
- [x] 5.6 不兼容 → `RECOVERY_REQUIRED`
- [x] 5.7 单测：kill 后恢复、旧 worker 写入被拒（journal 级模拟）

## 6. 幂等

- [x] 6.1 `idempotency_key` 生成与唯一索引
- [x] 6.2 工具执行前查 `tool_result` 事件
- [x] 6.3 命中复用，不重复执行
- [x] 6.4 非幂等且结果未知 → 人工恢复
- [x] 6.5 客户端重复提交返回同一 run

## 7. 快照与保留

- [x] 7.1 每 50 事件或 5 分钟写 snapshot
- [x] 7.2 清理任务：30 天过期 events
- [x] 7.3 清理后 snapshot 仍可读
- [x] 7.4 配置项：保留天数、快照间隔、payload 上限

## 8. 测试

- [x] 8.1 断线重连不丢/不重
- [x] 8.2 事件顺序与游标
- [x] 8.3 恢复不重复副作用
- [x] 8.4 不兼容拒绝恢复
- [x] 8.5 回归：assistant/任务状态机全绿
- [x] 8.6 运行摘要字段、owner/admin `diagnostics` 权限
- [x] 8.7 RunSpec 配置字段全覆盖：模型/预算/profile/模式任一变化均判不兼容

## 9. 文档

- [x] 9.1 `docs/API.md`：运行摘要字段、事件类型、游标、SSE、错误码
- [x] 9.2 `openspec/specs/assistant/run-spec/spec.md`、`openspec/specs/assistant/event-journal/spec.md`
- [x] 9.3 运维文档：lease、恢复、保留策略（`docs/harness/run-journal-operations.md`）
