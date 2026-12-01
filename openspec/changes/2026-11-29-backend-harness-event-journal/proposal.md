# Proposal: Harness 运行摘要、持久事件日志与恢复

> 父计划：Agent Harness 跨领域改造（P1-2）。本变更吸收原 P0-2 RunSpec（先交付用户可读运行摘要）；依赖 P1-1 审批状态。

## Why

当前实时事件（`apps/creation/assistant/events.py`）明确是“仅实时推送”：

- TTL 24 小时、最多 1000 条，进程重启即丢。
- 没有 per-run 顺序号，断线只能从“最后游标”猜。
- 没有快照，恢复时必须重放全部事件。
- 没有 lease/幂等，worker 崩溃后可能重复执行有副作用的工具。
- `AssistantEvent` 与 `AssistantMessage` 两套数据，无法回答“这一轮到底发生了什么”。

用户可感知的问题是：刷新/断线后不知道轮次还在不在，失败时只看到“出错了”，
也无法知道本轮用了哪个模型、哪些技能和工具。原 P0-2 只做后台 RunSpec，
用户看不见；本变更把**用户可读运行摘要**作为第一阶段交付，事件日志与恢复作为第二阶段。

## What Changes

### 0. 第一阶段：运行摘要与 RunSpec（原 P0-2）

`apps/creation/assistant/run_spec.py` 新增纯契约 `RunSpec`，身份、配置、上下文分层：

| 层 | 字段 | 说明 |
|---|---|---|
| 身份 | `task_record_id / session_id / play_id` | 只用于定位，不参与 hash |
| 配置 | `schema_version / mode / prompt_template_hash / memory_revision / skill_registry_hash / tool_profile / policy_profile / tool_names / tool_manifest_hash / tool_surface_hash / model_route / deployment_mode / budget` | `spec_hash` 只对这些字段计算 |
| 上下文 | `prompt_hash / selected_skills / play_state` | 记录但不进 `spec_hash` |

- `prompt_hash` 对**实际 system prompt** 计算；已知随机围栏（`MEM-*`、`MEMREC-*`）归一化后再 hash，保证同一状态两次构建稳定。
- 工具面记录实际发给模型的工具名、P0-1 `manifest_hash` 与实际 schema hash；注册表动态工具按未知工具标记，不猜元数据。
- `model_route` 只记配置的路由与本轮选中的档位/模型；实际调用的模型仍以 trace 为准，不假装持有降级链。
- `play_state` 只记录可用的内容 revision/digest；**不把 `Play.updated_at` 当作内容版本**，缺失时写 `None`，不参与兼容判断。
- 技能只存名称/来源/正文 hash 等元数据，不存技能正文；RunSpec 序列化上限 8 KB，超限丢弃明细并标记 `truncated=true`。
- RunSpec 写入 `AssistantRun.run_spec / run_spec_hash`，**不写 `TaskRecord.input_summary`**；重派/恢复克隆不会复制。
- 构建/落库失败只记日志，**不阻断模型轮次**；失败时摘要标记 `run_spec_missing`，恢复不自动继续。
- 单 Agent 在 `_maybe_collaborate` 返回 None 后、进入工具循环前构建；协作轮单独记最小 `mode/roles` 摘要，不冒充单 Agent 契约。
- `compatible(stored, current)` 比较**全部配置字段**，返回变化项列表；上下文从 snapshot/事件恢复，不重新推导。不做“只比 prompt/工具/技能”的部分兼容。
- 用户可读摘要：`GET /api/assistant/runs/{run_id}` 返回模型显示名、工具/技能名称、耗时、费用、状态/失败原因、恢复状态；原始 hash 与完整 RunSpec 只放在 owner/admin 可见的 `diagnostics`。

摘要示例（字段名以序列化器为准）：

```json
{
  "status": "failed",
  "model": "Claude Sonnet",
  "mode": "single",
  "skills": ["剧本结构"],
  "tools": {"count": 12, "names": ["get_play_overview", "propose_shot_edit"]},
  "duration_ms": 15400,
  "cost": "0.42",
  "failure": {"message": "模型调用超时", "recoverable": true},
  "recovery": {"state": "unavailable"},
  "diagnostics": {"run_spec_hash": "...", "run_spec": {}}
}
```

`diagnostics` 仅会话所有者/管理员可见；普通参与者只拿到前面的可读字段。

第一阶段先交付上述摘要；第二阶段再交付事件日志、SSE 补齐、lease、恢复与幂等。

### 1. 运行身份 `AssistantRun`

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | PK | 运行 id |
| `task_id` | FK TaskRecord unique | 一轮 `ASSISTANT_TURN` |
| `session_id` | FK AssistantSession | 会话 |
| `play_id` | FK Play | 短剧 |
| `run_spec` | JSON | 本变更 RunSpec（配置指纹 + 上下文审计；不含消息正文） |
| `run_spec_hash` | str | 配置字段 hash |
| `last_seq` | int | 已分配的最大事件序号 |
| `lease_owner` | str \| null | 当前 worker |
| `lease_expires_at` | datetime \| null | 租约到期 |
| `lease_epoch` | int | fencing token，每次接管 +1 |
| `idempotency_key` | str | 客户端/任务幂等键 |
| `created_at / updated_at` | datetime | — |

状态仍以 `TaskRecord.status` 为准（含 P1-1 的 `WAITING_APPROVAL`），避免双状态源。

### 2. 事件日志 `AssistantRunEvent`

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | PK | — |
| `run_id` | FK AssistantRun | — |
| `seq` | int | 从 1 递增，run 内唯一 |
| `type` | str | 见事件类型 |
| `payload` | JSON | 脱敏后载荷 |
| `schema_version` | int | 默认 1 |
| `created_at` | datetime | — |

约束：`unique(run_id, seq)`；索引 `(run_id, seq)`。

事件类型：

`run_started / model_delta / tool_call / tool_result / approval_required / approval_decided / plan_updated / compaction / run_finished / run_failed / run_cancelled / recovery_required`

### 3. 快照 `AssistantRunSnapshot`

| 字段 | 类型 | 说明 |
|------|------|------|
| `run_id` | one-to-one | — |
| `last_seq` | int | 快照覆盖到的事件序号 |
| `state` | JSON | 已完成工具调用、待审批、计划游标、预算消耗 |
| `context_digest` | str | 上下文 hash |
| `plan_digest` | str | 计划 hash |
| `created_at` | datetime | — |

### 4. 写入顺序

**Journal 是事实源，实时流是加速器**：

1. 同一事务内：追加 `AssistantRunEvent` + 更新 `AssistantRun.last_seq`。
2. 事务提交后：`emit` 到现有 Redis/SQLite/Memory 实时流。
3. 实时流失败只记日志；客户端用 `after_seq` 从 journal 补齐。

这样进程在“提交后、推送前”崩溃也不会丢事件。

### 5. 恢复

`resume_run(run_id)`：

1. 获取 lease（`lease_epoch + 1`，旧 worker 写入被 fencing 拒绝）。
2. 读取 `run_spec`，用本变更 `compatible` 全量比较配置字段（模板/工具/技能库/模型/预算/部署 profile）。
   - 不兼容 → 写 `recovery_required` 事件，任务转 `RECOVERY_REQUIRED`，等待人工确认。
3. 读取最新 snapshot，再重放 `seq > snapshot.last_seq` 的事件。
4. 重建：已完成工具调用、待审批、计划游标、剩余预算。
5. 从下一个未完成步骤继续；**已完成的副作用工具不重跑**。
6. 若某副作用工具结果未知（崩溃在“已执行、未记录结果”之间）→ `recovery_required`，不自动重试。

### 6. 幂等

- 工具调用键：`hash(run_id, tool_call_id, args_hash)`。
- 执行前查 `tool_result` 事件；命中直接复用，不重复执行。
- `idempotent=false` 且结果未知 → 人工恢复。
- 客户端重试同一 `idempotency_key` 返回已有 run，不新建。

### 7. 读取 API

- `GET /api/assistant/runs/{run_id}/events?after_seq=&limit=200`
- `GET /api/assistant/runs/{run_id}/stream?after_seq=`（SSE，断线重连用）
- `GET /api/assistant/runs/{run_id}`：运行摘要 + 最新快照

### 8. 保留与压缩

- 默认保留 30 天（可配置）；`AssistantRunSnapshot` 每 50 个事件或每 5 分钟写一次。
- 清理任务只删过期 run 的 events，不删 snapshot 与 run 摘要。
- 单事件 payload 上限 64 KB；超出截断并标记 `truncated=true`。

## Non-goals

- 不独立实施原 P0-2；其内容已并入本变更第一阶段。
- 不做回放 UI（P2-3）。
- 不做跨机器分布式执行/消息队列。
- 不替代 `AssistantMessage` 会话正文；journal 只记执行事实。
- 不存 prompt/模型输出正文（只存摘要与 hash）。
- RunSpec 不是完整回放快照：恢复使用 snapshot 中记录的上下文，不重新推导，也不承诺“用旧 prompt 重跑”；内容写入仍受既有提案 stale 校验保护。

## Capabilities

- ADDED `assistant/run-spec`：运行契约、配置指纹、用户可读运行摘要、兼容性比较。
- ADDED `assistant/event-journal`：run 身份、事件日志、快照、恢复、幂等。
- MODIFIED `assistant/realtime-events`：实时流降级为 journal 的加速器。
- MODIFIED `assistant/session`：会话可关联 run 历史。
- MODIFIED `assistant/trace`：trace 关联 `run_id`。

## Impact

- `apps/creation/assistant/run_spec.py`：`RunSpec` 构建、hash、兼容性、用户摘要投影。
- `apps/creation/assistant/models.py`：`AssistantRun`、`AssistantRunEvent`、`AssistantRunSnapshot`。
- 新迁移（三张表 + 索引）。
- `apps/creation/assistant/events.py`：journal 写入、`after_seq` 读取。
- `apps/creation/assistant/runner.py`：run 生命周期、RunSpec 构建、lease、恢复入口。
- `apps/creation/assistant/views.py`、`urls.py`、`serializers.py`：事件/流/摘要 API。
- `docs/API.md`：运行摘要字段、事件类型、游标、SSE、错误码。
- 不迁移既有 `AssistantEvent`；双写期后评估下线。

## Acceptance

- [x] 第一阶段：用户可在运行摘要中看到模型、工具/技能、耗时、费用、状态与失败原因；原始 hash 仅 owner/admin 诊断可见。
- [x] RunSpec 写入 `AssistantRun`，`TaskRecord.input_summary` 不新增键；重派/恢复不复制快照。
- [x] 同一状态两次构建的实际 prompt hash 稳定（随机围栏已归一化）。
- [x] worker 在工具执行中被 kill，重启后可从最后一个已完成步骤继续。
- [x] 已完成副作用工具不重复执行；未知结果进入 `RECOVERY_REQUIRED`。
- [x] 同一 run 的事件 `seq` 连续、唯一、可按 `after_seq` 重放。
- [x] 断线重连 SSE 不丢事件、不重复消费。
- [x] RunSpec 任一配置字段变化时拒绝自动恢复并列出变化项。
- [x] 过期 run 清理后 snapshot 仍可读。
- [x] 客户端重复提交同一 `idempotency_key` 返回同一 run。

> 崩溃/接管为 journal 级模拟（未做真实进程 kill 的集成验收）；真实 worker 长跑与 kill/重启验收留用户环境，与 Redis/Edge TTS 同类。

## Risks

| 风险 | 缓解 |
|------|------|
| 事件量增长 | 30 天保留 + 快照 + 索引；按 run 查询 |
| SQLite 写竞争 | 单 worker/local 模式串行写；shared 用 Postgres |
| seq 分配竞态 | 事务内 `last_seq = last_seq + 1` + 唯一约束重试 |
| 恢复重放副作用 | 幂等键 + 未知结果转人工 |
| PII 泄漏 | 只存摘要/hash，payload 白名单 |
| 双写不一致 | journal 先提交，实时流失败可补齐 |
| 运行摘要泄露内部配置 | 摘要只展示模型/工具/技能等可读字段；完整 RunSpec 仅 owner/admin diagnostics |
| 配置变化误判可恢复 | `compatible` 全量比较配置字段并返回变化项，不做部分兼容 |

## Dependencies

- P0-1 工具清单（`manifest_hash`、实际工具面）。
- P1-1 审批状态（`WAITING_APPROVAL`、`approval_id`）。
- P1-3 计划游标（snapshot 中 `plan_digest` 可先为空）。
