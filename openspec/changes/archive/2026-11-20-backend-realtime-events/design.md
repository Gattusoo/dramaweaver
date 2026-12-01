# Design: 实时事件通道与运行中指令

## Context

事件流现状（`events.py`）：三态后端——`AI_GATEWAY_STORE=redis` 时 Redis Stream（XADD/XREAD BLOCK），否则 `MemoryStreams`（进程内条件变量）。local 双进程（API + run_local_worker）下 worker 写 MemoryStreams，API 进程长轮询读不到跨进程事件——2026-11-19 核查确认的唯一真缺口（docs/API.md:484 已明示）。取消机制已存在：`POST /sessions/{id}/cancel/` 置 TaskRecord CANCELLED，`runner._cancelled` 迭代点轮询 DB。`POST messages` 在 `active_task` 存在时一律 409。ASGI 入口 `application/asgi.py` 已存在（纯 `get_asgi_application`），`ASGI_APPLICATION` 已配置但 INSTALLED_APPS 无 channels。

工作台 D2 决策先例：本地付费任务宁可持久化也不盲放。事件流同理——用 SQLite 表补跨进程可见性，不强制 Redis。

## Goals / Non-Goals

**Goals**

- local 双进程下事件可见（SQLite 表轮询后端，写入/读取语义与 Stream 一致：cursor 单调、MAXLEN 截断、24h TTL）。
- WS 实时推送：JWT 鉴权、归属校验、cursor 续订、断线重连可回放。
- 实时中断复用既有取消语义（不造第二套中断状态机）。
- 运行中指令有界注入（下一迭代生效，不中断当前模型调用）。
- 开关默认关闭；WSGI/长轮询行为零回归。

**Non-Goals**

- 不做 TrustLevel/渐进自主（企业期多用户）。
- 不做并发压测/降级自动化（企业期规模化项）。
- 不删除长轮询；不把 events.py 重写成 async（Celery worker 是同步进程，SQLite 后端由 worker 写、WS 由 API 进程读——读写两端都是同步代码，WS 侧在 channel 层用 `async_to_sync`/线程桥接）。
- 不引入 channel layer 群发（Redis channel layer 企业期再议；本地无 Redis 时 channel layer 本无 backend，本设计不依赖它——见 D3）。
- 不承诺 token 级流式输出（保持块级事件推送语义）。

## Decisions

### D1. SQLite 事件表第三后端（补 local 跨进程缺口）

`AssistantEvent`（`shortplay_assistant_event`）：`session FK`（索引）、`stream_id`（CharField，`"毫秒-序号"`，对齐 Redis Stream ID 形状）、`data` JSONField、`created_at`。写入即 `{ms}-{seq}` 单调 ID（同毫秒进位），读侧 `stream_id > cursor` 字典序游标（与 Stream ID 语义一致）。

- **后端选择**（`_build_backend` 扩展）：`AI_GATEWAY_STORE=redis` 且连接成功 → RedisStreams（不变）；否则 **local 模式（`DEPLOYMENT_MODE=local`）且 `ENABLE_REALTIME_EVENTS` 开 → SQLiteStreams**；再否则 MemoryStreams（eager 测试语义不变）。shared 生产无 Redis 时行为与现状一致（MemoryStreams），文档明示。
- **轮询而非阻塞**：SQLiteStreams.read 用 `block_ms` 分片 sleep 轮询（50ms 间隔），不做跨进程条件变量（SQLite 无通知原语；25s 长轮询在 API 进程内可接受——worker 写入后 50ms 内可见）。WS 推送走 D3 的进程内直推 + 兜底轮询，不依赖 50ms 实时性。
- 截断与 TTL：写入时删除 `session` 下超过 MAX_LEN（1000）的旧行；清理超过 TTL（24h）的行（每次写入顺带删该会话过期行，摊销 O(1) 索引删除，不建全局定时任务）。

**备选**：强制 local 装 Redis（违背免 Redis 验收）；文件锁 + mmap（自造轮子）；Postgres LISTEN/NOTIFY（local 是 SQLite）。均不采用。

### D2. 鉴权与归属（WS 握手）

- 连接 URL：`ws://…/api/assistant/sessions/{id}/ws/?token=<JWT>&cursor=<可选>`。
- `connect`：`JWTAuthentication().authenticate` 校验 token（Bearer 头不可用于浏览器 WS，走 query；token 校验失败 403 关闭）；`session.user == user` 才接受（对齐 `_own`——比"可写成员"更严，避免只读成员实时旁观他人会话）。
- cursor 校验复用 `_ID_RE`；非法或缺失从 `"0-0"` 起读（与长轮询一致）。接受连接后立即回放 backlog 再转实时。
- **单连接语义**：同会话同用户多连接允许（前端刷新场景），不做互斥；事件层无状态读取天然幂等。

### D3. 推送拓扑：进程内直推 + 跨进程兜底轮询，不用 channel layer

- **同进程（eager 测试/Celery 同进程）**：worker emit 后 MemoryStreams 的读者（WS 的 poll 循环）立即读到——WS 侧统一用 50ms 轮询读后端，天然兼容三态后端，**不引入 channels layer**（channels layer 无 Redis 时本无跨机器 backend，本地单人场景装它只为进程内转发不值）。
- WS 读循环：`async` 任务里 `asyncio.to_thread(events.read, session_id, cursor, wait=1)` 分片轮询（1 秒一批，50ms 内有事件时快速连读）；收到事件逐条 `send_json` 并推进 cursor；客户端 `interrupt` 消息经 `async_to_sync` 写取消标记（ORM 线程安全）。
- **延迟预算**：同进程 MemoryStreams 有条件变量但轮询读同样工作（1s 批 + 快速连读的实测延迟 ≤1s）；跨进程 SQLite 50ms 可见。100ms 级企业期指标不适用于本地单人，spec 不承诺。
- 停止条件：读到 `done`/`cancelled` 事件后**继续保持连接**（用户可能立即发下一轮），仅停止该轮的 backlog 推进；客户端断开即取消读循环。

### D4. 实时中断复用既有取消

WS `{type: "interrupt"}` → 与 `POST cancel` 同一处理函数（TaskRecord CANCELLED + PENDING 直接收尾 emit）；**不新增中断状态**。响应 `{type: "interrupt_ack", task_record_id, status}`；运行轮次在下一迭代点退出（既有 `_cancelled` 检查），无运行轮次 → `{type: "error", detail: 409 语义}`。模型调用进行中不抢占（付费调用已发出不可撤回，与工作台 D2"宁停不猜"一致）。

### D5. 运行中有界指令队列

- 轮次运行中 `POST messages`：`can_write_play` 通过 + 队列未满（默认 `TURN_QUEUE_MAX=3`）→ 落库 USER 消息（`AssistantMessage.metadata={"queued_on_record": <运行中 record id>}`，需要 metadata 字段则加轻量列 `queued_on` FK 置空更简——**采用 FK 列**）→ `202 {queued: true, task_record_id, seq}`，不派发新轮次。
- runner 每迭代开始（模型调用前）注入：取 `queued_on=record` 且未消费的 USER 消息按 seq 排序，追加到 `_history_for_llm` 尾部（作为连续 user 轮次内容——Claude 供应商要求角色交替的坑由相邻合并处理：把队列消息合并进当前 user 内容尾部，不产生连续 user 块）。注入后置 `queued_on=None`（消费标记），重复消费不可能。
- 队列满 → 409 `{detail, reason: "queue_full"}`；无写权限 → 403；开关关闭 → 保持现状 409。
- 取消/预算终止的轮次：未消费指令保留 `queued_on` 标记（审计可见），下一轮不自动注入（新轮次只看自己的 record），spec 写明。

### D6. ASGI 装配与兼容矩阵

- `INSTALLED_APPS += ["channels"]`（channels 只为 protocol router；不用其 layer）；`ASGI_APPLICATION = "application.asgi.application"`（ProtocolTypeRouter 包 get_asgi_application + URLRouter ws 路由）。channels 不在 INSTALLED_APPS 时 asgi.py 回退纯 HTTP（`channels` 是新依赖必装，但代码容错导入失败——残缺环境给出明确错误）。
- **兼容矩阵**：WSGI runserver/runserver + celery=现状（无 WS 路由，长轮询照旧）；ASGI daphne/uvicorn worker=WS 可用；local run_local_worker 与 API 同机双进程=SQLiteStreams 补齐跨进程；shared 无 Redis=MemoryStreams 现状。
- `ENABLE_REALTIME_EVENTS`（默认 False）门控：WS 路由挂载、指令队列、SQLiteStreams 后端选择三处。关闭时三处全关，WS 连接 404。

### D7. 测试策略

- **SQLiteStreams 单元**：ID 单调/同毫秒进位、cursor 续读、MAXLEN 截断、TTL 清理、跨"进程"模拟（两个 backend 实例同库读写）。
- **鉴权**：无 token/坏 token 403、跨用户 403、cursor 非法回 0-0。
- **Consumer 集成**（channels `Communicator` 测试工具）：连接→backlog 回放→实时事件（eager turn 内 emit）→interrupt ack→取消事件到达；断开重连 cursor 回放不丢不重。
- **指令队列**：运行中提交 202/queued、注入下一迭代（历史含队列文本）、消费标记置空、队列满 409、无写权限 403、开关关闭 409、相邻 user 合并无连续 user 块。
- **回归**：assistant 全套件（长轮询/取消/预算语义不变）；local worker 双进程事件可见性用现有 test_local_worker 手法模拟。
- 静态：`FeatureFlagWiringTests` 覆盖新开关定义。

## Risks / Trade-offs

- **channels 新依赖**：`channels>=4` 纯 Python、无编译，本地安装成本低；不用其 layer 与 worker，仅 router。
- **WS 轮询而非推送的延迟**：同进程 ≤1s、跨进程 ≤1.05s——本地单人可接受；企业期 100 并发指标另议。
- **JWT 走 query string**：会进服务器日志；spec 写明"生产部署须限制日志保留/关闭 access log 中 query"，且 JWT 短时效。备选（首连 HTTP 换 WS ticket）增加一轮握手复杂度，v1 不做。
- **`queued_on` FK 列**：AssistantMessage 新增可空 FK，迁移轻量；审计语义（哪条指令属于哪个轮次）比 JSON metadata 可查询。
