# Proposal: P3 网页画布运行时（SSE / 恢复 / 多端附着）

> ❄️ **冻结待重审（2026-12-07）**：MVP 期间不实施本变更任何任务；待 `2026-12-07-backend-shortplay-agent-mvp` 结论落地后按「成片贡献导向」裁决 keep/重写/废弃。见 D-032。

> 父计划：Agent Harness 跨领域改造（P3-2）。依赖 P3-1 画布协议、P1-2 事件日志。

## Why

P3-1 解决“Agent 能读写画布”，但网页端还缺运行时：

- 浏览器不能持有生成进程；`CanvasNodeViewSet.generate` 目前是同步派发，长任务只能靠轮询。
- 刷新页面/断线/换设备后，画布运行进度丢失。
- 多标签页/多设备同时打开同一画布，没有附着语义与取消权限。
- 没有统一的运行时间线，前端无法展示“预检→派发→生成→回写”的完整状态。
- 不需要、也不应该复刻 herdr 的 PTY/终端复用器。

## What Changes

### 1. 画布运行会话

新增 `CanvasRun` 视图层（复用 P1-2 的 `AssistantRun`，`scope=canvas`）：

| 字段 | 说明 |
|------|------|
| `run_id` | 运行 id（`AssistantRun.pk`） |
| `canvas_id` | 画布 |
| `node_ids` | 本次运行的节点 |
| `mode` | `image / tts / character_ref / mixed` |
| `status` | 由 `TaskRecord.status` 派生 |
| `idempotency_key` | 重复提交去重 |
| `created_by` | 发起人 |
| `created_at / finished_at` | — |

- 运行由后端 worker 持有；浏览器只 attach。
- 运行状态以 P1-2 journal 为事实源，不新建第二套事件表。

### 2. API

| 方法 | 路径 | 语义 |
|------|------|------|
| POST | `/api/assistant/canvas-runs/` | 创建运行，202 返回 `run_id / events_url / stream_url` |
| GET | `/api/assistant/canvas-runs/{id}/` | 运行摘要（状态、节点、进度、错误） |
| GET | `/api/assistant/canvas-runs/{id}/events?after_seq=&limit=` | 增量事件 |
| GET | `/api/assistant/canvas-runs/{id}/stream?after_seq=` | SSE；支持 `Last-Event-ID` |
| POST | `/api/assistant/canvas-runs/{id}/cancel` | 幂等取消 |
| POST | `/api/assistant/canvas-runs/{id}/presence` | 心跳附着（可选，TTL 30s） |

兼容：P3-1 的同步 `canvas_run_nodes` 保留；新前端优先使用异步 run + SSE。

### 3. 事件类型

`run.queued / run.started / node.validated / node.dispatched / task.progress / task.completed / run.completed / run.failed / run.cancelled`

- 事件 payload 只含 `run_id / node_id / task_record_id / status / progress / error_code`，不返回二进制。
- 进度事件可合并：100ms 窗口或 50 条批量推送；SSE 心跳 15s。
- 断线重连按 `after_seq` / `Last-Event-ID` 补齐；服务端不依赖连接状态。

### 4. 恢复与多端

- 刷新/断线：从 journal 重放，前端用快照 + `after_seq` 重建。
- 多标签/多设备：同一 run 允许多个只读订阅；只有 `can_write_play` 且为发起人/属主可取消。
- 附着不持有锁；取消是唯一写操作，幂等。
- 运行结束后事件保留 30 天，之后只保留摘要。
- 不做 CRDT/离线编辑；并发编辑仍由 P3-1 的 `revision + 409` 处理。

### 5. 取消语义

- `cancel` 幂等：已结束返回当前状态。
- 取消运行会取消已派发且未开始的子任务；已进入生成的任务按既有任务取消语义处理。
- 取消后写 `run.cancelled`，不删除已产出资产。

### 6. 网页端契约

已迁移至 `shortplayweb` 仓库 `frontend-canvas-runtime-consumption`（2026-12-02）；本仓不再维护前端契约。

## Non-goals

- 不做 PTY/终端复用器/SSH。
- 不做桌面/手机远程控制（P3c 可选）。
- 不做 CRDT/多人实时协同编辑。
- 不做离线编辑与冲突自动合并。
- 不新建事件存储；复用 P1-2 journal。

## Capabilities

- ADDED `assistant/canvas-web-runtime`：画布运行会话、SSE、恢复、多端附着、取消。
- MODIFIED `assistant/event-journal`：增加 `scope=canvas` 与画布事件类型。
- MODIFIED `assistant/realtime-events`：SSE 作为 Web 端主通道。
- MODIFIED `production/canvas-board`：异步运行契约。

## Impact

- 新增 `apps/creation/assistant/canvas_runtime.py`。
- `apps/creation/assistant/views.py`、`urls.py`、`serializers.py`：运行 API。
- `apps/creation/assistant/runner.py`：`scope=canvas` 运行生命周期。
- `application/settings.py`：批量窗口、心跳、保留期、并发订阅上限。
- 测试：`test_canvas_web_runtime.py`（SSE、重连、多端、取消、权限）。
- `docs/API.md`：运行端点、事件类型、SSE 契约。
- 前端 OpenSpec：已迁移至 `shortplayweb` `frontend-canvas-runtime-consumption`（2026-12-02）。
- 无新迁移（复用 P1-2 表；presence 可用缓存/内存）。

## Acceptance

- [ ] 创建运行返回 202 与 `run_id`，浏览器可 attach。
- [ ] 刷新/断线后按 `after_seq` 恢复，不丢事件、不重复消费。
- [ ] 多标签/多设备可同时只读订阅；取消仅授权用户可执行。
- [ ] 取消幂等，已产出资产不删除。
- [ ] 运行进度不依赖轮询；SSE 断线自动重连。
- [ ] 同一 `idempotency_key` 重复提交返回同一 run。
- [ ] 全链路无 PTY/终端依赖。

## Risks

| 风险 | 缓解 |
|------|------|
| 代理缓冲 SSE | `X-Accel-Buffering: no` + 心跳 + 文档 |
| 事件量/进度刷屏 | 100ms/50 条合并；低优先级事件可丢 |
| 多端取消竞争 | 幂等取消 + 状态机校验 |
| 断线重放重复 | `after_seq` + 事件 id 去重 |
| 长运行占资源 | worker 租约 + 心跳 + 超时 |
| 前端状态漂移 | 以 journal 为事实源，前端只做投影 |

## Dependencies

- P3-1 画布协议（节点/提案/运行语义）。
- P1-2 事件日志（run/event/snapshot/恢复）。
- P2-3 可观测性（运行指标/审计，可后置）。
