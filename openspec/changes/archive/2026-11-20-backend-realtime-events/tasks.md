# Tasks

> Phase 3.2 轨道 2 第二项（范围见 proposal 映射：实施 3.2.1–3.2.4；TrustLevel 3.2.5–3.2.8 与规模化 3.2.10–3.2.12 留企业扩展期）。主计划 Phase 3 任务不因本变更勾选或删除。前端 WS 协议消费与实时 UI 归 `shortplayweb/openspec`。

## 1. SQLite 事件表后端

- [x] 1.1 新增 `AssistantEvent` 模型（session FK 索引、stream_id 单调"毫秒-序号"、data JSON、created_at）+ 迁移 `0018_assistantevent`；`AssistantMessage` 加可空 `queued_on` FK；验证：迁移前滚/回滚、`makemigrations --check` 干净。
- [x] 1.2 实现 `SQLiteStreams`（append/read/last_id 对齐 Stream 语义：ID 同毫秒进位、cursor 字典序续读、MAXLEN 截断、TTL 顺带清理、block_ms 分片 50ms 轮询）；验证：ID 单调、续读、截断、TTL、跨实例同库读写用例。
- [x] 1.3 `_build_backend` 三态扩展：redis → local+开关 → memory（降级记日志不断轮次）；验证：三态选择用例 + Redis 失败降级用例 + 开关关闭走 memory。

## 2. ASGI 与 AssistantConsumer

- [x] 2.1 加 `channels>=4` 依赖并安装；`application/asgi.py` 改 ProtocolTypeRouter（HTTP 原样 + ws 路由），channels 导入失败给明确错误；`INSTALLED_APPS` 注册 channels；验证：`manage.py check` 通过、WSGI 启动路径不变。
- [x] 2.2 实现 `AssistantConsumer`：connect 鉴权（JWT query + 归属校验 403）、cursor 校验（非法回 0-0）、backlog 回放 + 50ms/1s 分片轮询读循环、逐条 send_json 推进 cursor、断开清理；验证：Communicator 集成用例（连接/鉴权/回放/实时/断开）。
- [x] 2.3 实现 `interrupt` 消息处理（复用 cancel 语义：PENDING 直接收尾 emit；RUNNING 置 CANCELLED 下迭代退出；空闲错误响应）；验证：运行中中断 ack + cancelled 事件、空闲错误、PENDING 直接收尾三组用例。

## 3. 运行中指令队列

- [x] 3.1 `POST messages` 运行中分支：写权限 + 队列未满（`TURN_QUEUE_MAX` 默认 3）→ 落库 USER 消息带 `queued_on` → 202 `{queued: true, task_record_id, seq}`；满 409、只读 403、开关关 409；验证：四分支用例 + 队列计数只数未消费。
- [x] 3.2 runner 迭代前注入：按 seq 取 `queued_on=record` 未消费指令合并进当前用户内容（不产生连续 user 块），注入后置 `queued_on=None`；验证：注入内容进模型历史、消费标记置空、取消轮次指令不进新轮次、多次注入幂等。
- [x] 3.3 settings/env 模板：`ENABLE_REALTIME_EVENTS`（默认 False）+ `TURN_QUEUE_MAX=3` + SQLite 轮询间隔常量；验证：`FeatureFlagWiringTests` 两项静态测试通过。

## 4. 兼容、文档与回归

- [x] 4.1 零回归验证：开关关闭下 WSGI 路径（长轮询/取消/消息 409）行为与现状逐项一致；shared 无 Redis 走 memory；验证：既有 assistant 套件全绿 + 显式兼容用例。
- [x] 4.2 local 双进程事件可见性：模拟 API/worker 两进程（两连接同库）事件互通；验证：worker 写 API 读、cursor 续接、MAXLEN 不串会话。
- [x] 4.3 docs/API.md：WS 协议契约（URL/token/cursor/消息格式/interrupt ack/queued 响应）、SQLite 后端语义与延迟预期、JWT query 日志暴露面提示、WSGI 降级说明、前端消费清单；验证：文档与实现一致。
- [x] 4.4 回归与验收：新增套件全绿 + assistant 相关既有套件分批全绿（沿用分批策略）+ `python manage.py check` + `makemigrations --check` + `openspec validate --strict` 通过。
