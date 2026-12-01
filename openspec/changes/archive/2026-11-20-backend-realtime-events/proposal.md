# Proposal: 实时事件通道与运行中指令（Phase 3.2 轨道 2 第二项）

## Why

助手事件流目前只有 HTTP 25 秒长轮询（`GET /events/?cursor=&wait=`），且 local 双进程（runserver + run_local_worker）下 worker 进程的 `MemoryStreams` 事件在 API 进程读不到——这是 2026-11-19 Redis 核查确认的唯一真缺口。用户无法在轮次运行中实时看到进展，也无法中断或追加指令（`POST messages` 在轮次运行中直接 409）。按 Phase 3 双轨决议，ASGI + AssistantConsumer + 实时中断 + 指令队列在工作台 Stage D 验收后**提前启动**（本地单人体验直接受益）；100 并发压测、长轮询降级等规模化项与 TrustLevel 渐进自主留企业扩展期。

## What Changes

- **跨进程事件后端补缺**：local 双进程下事件不可见——新增 SQLite 事件表 `AssistantEvent` 作为第三后端（与任务队列 D2 决策同构：宁用持久化补齐，不强制 Redis），local 模式默认启用；Redis 可用时仍用 Redis Stream；进程内实现保留给 eager 测试。
- **ASGI + Channels WebSocket**：新增 `channels` 依赖与 `AssistantConsumer`——JWT 鉴权（query token，一次性握手校验）、会话归属校验（仅会话用户 + 可写成员）、从 cursor 续订（对齐长轮询语义）、断线重连不丢事件（Stream cursor 可回溯）。事件推送失败不影响 agent 循环（与现状一致）。
- **实时中断**：WS 消息 `{type: "interrupt"}` 立即复用既有取消语义（TaskRecord 置 CANCELLED，循环迭代点检查退出）；PENDING 未执行直接收尾（与既有 cancel 端点行为一致）。
- **运行中指令**：轮次运行中 `POST messages` 不再一律 409——写权限用户可提交指令文本，落库 `AssistantMessage`（USER 角色，带 `queued_on_record`）并在下一迭代开始注入模型上下文；每轮指令队列有界（默认 3 条，超出 409）。
- **HTTP 降级路径保留**：长轮询端点不删除不降级（规模化降级项属企业期）；WS 仅在 ASGI 服务器下生效，WSGI 部署无 channels 路由时行为与现状一致。
- 开关 `ENABLE_REALTIME_EVENTS` 默认关闭：关闭时 ASGI 不挂 channels 路由、指令队列不启用（409 行为保持）、事件后端仍按现有规则选择（事件表随本迁移就位但不读不写）。

## 覆盖与延后（Phase 3.2 子项映射）

本变更实施：3.2.1（ASGI+Channels）、3.2.2（AssistantConsumer）、3.2.3（interrupt）、3.2.4（指令队列）。
延后至企业扩展期（双轨决议）：3.2.5–3.2.8 TrustLevel 渐进自主（多用户场景）、3.2.10 100 并发压测、3.2.11 并发稳定、3.2.12 长轮询降级方案。主计划 Phase 3 任务不因此勾选或删除；前端实时 UI 归 `shortplayweb/openspec`。

## Capabilities

### New Capabilities

- `assistant/realtime-events`: SQLite 事件表后端、WebSocket 事件推送（鉴权/续订/重连）、实时中断、运行中有界指令队列。

### Modified Capabilities

- `assistant/session`: 事件流后端选择扩展（memory/redis/sqlite 三态）；轮次运行中提交消息的语义从"一律拒绝"扩展为"有界指令队列"（budget/cancel 语义不变）。

## Impact

- **代码**：`apps/creation/assistant/{events.py, models.py, consumers.py(新), views.py, runner.py}`、`application/{asgi.py, settings.py}`、迁移 `0018_assistantevent`、`pyproject.toml`（+channels）。
- **依赖**：新增 `channels>=4`（含 daphne 由部署选择，不强制 ASGI 服务器）。
- **兼容**：WSGI 部署行为不变；开关默认关闭；长轮询端点原样保留；Redis Stream 语义不变（shared 生产路径无回归）。
- **前端边界**：WS 连接协议与指令 UI 归前端仓库；本仓库登记协议契约（消息格式、事件游标、中断与指令的响应语义）。
