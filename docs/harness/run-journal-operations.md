# 运行日志、租约与恢复运维手册（P1-2 第二阶段）

> 对应变更：`2026-11-29-backend-harness-event-journal` 第 1–9 节。
> 代码：`apps/creation/assistant/run_journal.py`；模型：`AssistantRunEvent` / `AssistantRunSnapshot`。

## 1. 数据与保留

| 表 | 内容 | 保留 |
|---|---|---|
| `shortplay_assistant_run` | 运行身份 + RunSpec + lease | 永久（随 TaskRecord 级联） |
| `shortplay_assistant_run_event` | 执行事件（seq 唯一） | 终态 run 默认 30 天（`ASSISTANT_RUN_EVENT_RETENTION_DAYS`） |
| `shortplay_assistant_run_snapshot` | 折叠状态（已完成工具、计划游标等） | 永久；清理事件后仍可读 |

清理任务：`shortplay.assistant.prune_run_events`（`apps/creation/assistant/tasks.py`）。
只删除**终态**（SUCCESS/FAILED/CANCELLED/RECOVERY_REQUIRED）run 的过期事件；
进行中的 run 不清理。local 模式无 beat 时可由运维手动执行：

```bash
uv run python -c "from apps.creation.assistant.run_journal import prune_events; print(prune_events())"
```

单事件 payload 上限 `ASSISTANT_RUN_EVENT_PAYLOAD_MAX_BYTES`（默认 65536）。
超限先丢弃 `result_text`，再退化为 `{truncated, original_bytes, digest, keys}` 摘要信封；
`truncated=true` 的事件不能用于结果复用（恢复时按未知结果处理）。

## 2. 租约与 fencing

- worker 领取轮次（`TaskRecord` PENDING→RUNNING）成功后调用 `acquire_lease`：
  `lease_epoch + 1`、`lease_owner = host:pid:token`、`lease_expires_at = now + 60s`。
- 后台心跳每 15 秒续租；续租条件带 `lease_epoch`，被接管后返回 False 并停止。
- 事件写入带 epoch：epoch 不匹配直接拒绝（返回 None），旧 worker 不再落任何事件。
- 轮次收尾 `release_lease` 清空 owner/expires，保留 epoch 历史。
- `TaskRecord` 抢占仍是唯一互斥主闸；租约只解决“崩溃后接管”和“旧 worker 迟到写入”。

配置：`ASSISTANT_RUN_LEASE_SECONDS`、`ASSISTANT_RUN_LEASE_HEARTBEAT_SECONDS`。

## 3. 恢复流程

入口：`POST /api/assistant/runs/{run_id}/resume/`（会话所有者或平台管理员）。

1. 无 RunSpec → `missing_run_spec`，`TaskRecord` 转 `RECOVERY_REQUIRED`。
2. 按当前配置重建 RunSpec（与 runner 同路径：prompt/工具面/技能库/记忆版本/模型路由/预算/profile/模式），
   与存储契约做**全量配置字段**比较；不兼容 → `incompatible + changes`，转 `RECOVERY_REQUIRED`。
3. 加载最新快照并重放其后事件；对“有 `tool_call` 无 `tool_result`”的未完成调用：
   - 只读工具（`ToolManifest.idempotent=true`）→ 允许重试，列入 `safe_retry_tools`；
   - 副作用工具或未知工具（含注册表动态工具）→ `unknown_tool_result`，转 `RECOVERY_REQUIRED`，不自动重试。
4. 通过校验：`TaskRecord` 重置 `PENDING`、清空 `completed_at/error_message`，重新派发
   `shortplay.assistant.run_assistant_turn`；`AssistantSession.running_task` 指向该记录。
5. 重跑时按 `(run, 工具名, 参数 hash)` 查已完成结果，命中直接复用，不重复执行副作用。

**不承诺**“用旧 prompt 重跑”：恢复只复用执行事实与快照，内容写入仍受提案 stale 校验保护。

## 4. 观察与排障

- `GET /api/assistant/runs/{id}`：`journal.last_seq`（事件水位）、`journal.snapshot_last_seq`；
  owner/admin 的 `diagnostics.snapshot.state` 含已完成工具与计划游标。
- `GET /api/assistant/runs/{id}/events/?after_seq=`：按 seq 重放，`has_more` 翻页。
- SSE：`GET /api/assistant/runs/{id}/stream/?after_seq=`，`id` 即 seq，`event: end` 表示本轮
  终态且已追平（重连传最后 seq 即可）。
- 常见 409 `reason`：`running`（租约未过期）、`not_resumable`（SUCCESS/CANCELLED）、
  `incompatible`（配置已变化）、`unknown_tool_result`（副作用结果未知）、`missing_run_spec`。
- 事件写入失败只记日志（`运行事件写入失败` / `运行事件实时推送失败`），不影响轮次；
  若持续出现，检查数据库写锁与迁移状态。
