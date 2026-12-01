# assistant/realtime-events Specification

## Purpose
补齐 local 双进程下助手事件的跨进程可见性（SQLite 事件表后端），提供 WebSocket 实时订阅（JWT 鉴权、cursor 续订、断线可回放）、运行中实时中断与有界的运行中指令队列；WSGI 与长轮询路径保持零回归。

## Requirements

### Requirement: 事件流第三后端（SQLite 事件表）

事件后端 SHALL 支持三态选择：Redis 可用时使用 Redis Stream；local 部署模式且实时开关开启时使用 SQLite 事件表；其余场景保持进程内实现。SQLite 后端 SHALL 与既有 Stream 语义一致：事件 ID 为"毫秒-序号"形状且单调，支持 cursor 之后续读、按会话截断保留上限（1000 条）与 TTL（24 小时）清理，写入 SHALL 在跨进程读取端及时可见。后端选择失败时 SHALL 降级为进程内实现并记录日志，SHALL NOT 使轮次失败。

#### Scenario: local 双进程事件可见

- **WHEN** local 模式下 worker 进程 emit 事件，API 进程按 cursor 读取
- **THEN** API 进程在短延迟内读到该事件及其 ID，cursor 可续接

#### Scenario: 后端截断与过期清理

- **WHEN** 同一会话事件超过保留上限或超过 TTL
- **THEN** 旧事件被清理，最新事件仍可按 cursor 读取

#### Scenario: 开关关闭时保持进程内实现

- **WHEN** 实时开关关闭且无 Redis
- **THEN** 事件走进程内实现，行为与本能力建设前一致

### Requirement: WebSocket 实时订阅

系统 SHALL 提供 `/api/assistant/sessions/{id}/ws/` WebSocket 端点：连接 SHALL 经 JWT 鉴权（query 参数），SHALL 校验会话归属（仅会话创建者），鉴权失败 SHALL 拒绝连接。连接 SHALL 支持初始 cursor 续订（非法或缺失从起点读取），先回放既有事件再实时推送后续事件；断线重连以最后 cursor 续订 SHALL 不丢不重。事件推送失败 SHALL NOT 影响 agent 循环。开关关闭时该端点 SHALL 不可用。生产部署 SHALL 提示 query 鉴权 token 的日志暴露面（短时效 token 与访问日志控制）。

#### Scenario: 订阅并收到实时事件

- **WHEN** 会话用户以合法 token 建立连接并传入 cursor
- **THEN** 先收到 cursor 之后的积压事件，轮次继续产生的事件实时到达

#### Scenario: 跨用户订阅被拒

- **WHEN** 非会话创建者尝试连接该会话的 WebSocket
- **THEN** 连接被拒绝关闭，不泄露事件

#### Scenario: 断线重连不丢不重

- **WHEN** 客户端断开后以最后收到的事件 ID 重连
- **THEN** 收到的正是断线期间与之后的事件，无重复无遗漏

### Requirement: 实时中断

系统 SHALL 支持 WebSocket 消息 `{type: "interrupt"}` 中断运行中的轮次：SHALL 复用既有取消语义（置 TaskRecord 为 CANCELLED，循环在下一次迭代点退出；PENDING 未执行的轮次直接收尾并发出 cancelled 与 done）。中断 SHALL NOT 抢占进行中的模型调用（已发出的付费调用不可撤回）。中断 SHALL 响应确认（含 task_record_id 与状态）；无运行中轮次时响应错误。

#### Scenario: 运行中轮次被中断

- **WHEN** 用户在轮次运行中发送 interrupt
- **THEN** 收到中断确认，轮次在下一迭代点退出并发出 cancelled 事件

#### Scenario: 无运行轮次时中断

- **WHEN** 会话空闲时发送 interrupt
- **THEN** 收到错误响应，状态不变化

### Requirement: 运行中有界指令队列

轮次运行中，具有短剧写权限的用户 SHALL 能通过消息接口提交指令文本：SHALL 落库为 USER 消息并标记归属轮次，SHALL NOT 触发新轮次；runner SHALL 在下一次迭代开始前将未消费的队列指令注入模型上下文（合并进当前用户内容，不产生连续 user 块），并标记已消费。每轮队列 SHALL 有上限（默认 3 条），超出 SHALL 返回冲突并提示队列已满；无写权限 SHALL 拒绝。被取消或因预算终止的轮次，其未消费指令 SHALL 保留归属标记供审计，SHALL NOT 在后续轮次自动注入。开关关闭时提交 SHALL 保持"上一轮尚未结束"的既有冲突行为。

#### Scenario: 运行中提交指令

- **WHEN** 用户在轮次运行中提交消息文本
- **THEN** 收到确认（含 queued 标记与所属轮次），该文本在下一迭代注入模型上下文

#### Scenario: 队列已满

- **WHEN** 已有 3 条未消费指令时再次提交
- **THEN** 返回冲突，说明队列已满

#### Scenario: 指令只注入所属轮次

- **WHEN** 轮次被取消且指令未被消费
- **THEN** 后续新轮次的模型上下文不含该指令，消息记录保留归属标记

#### Scenario: 开关关闭保持现状

- **WHEN** 实时开关关闭且轮次运行中提交消息
- **THEN** 返回"上一轮对话尚未结束"冲突，行为与本能力建设前一致

### Requirement: 兼容与开关

WSGI 部署 SHALL 保持与本能力建设前完全一致的行为（无 WebSocket 路由、长轮询照旧、运行中消息提交冲突）；长轮询端点 SHALL 保留且语义不变。`ENABLE_REALTIME_EVENTS` 默认 SHALL 关闭，开启所需的开关与阈值 SHALL 在 settings 与配置模板中声明。WebSocket 端点 SHALL 仅在 ASGI 服务器下可达。

#### Scenario: WSGI 部署零回归

- **WHEN** 以 WSGI 方式部署且开关关闭
- **THEN** 既有长轮询、取消与消息接口行为与建设前一致

#### Scenario: 开关在配置层有定义

- **WHEN** 静态一致性测试扫描代码读取的 ENABLE_ 开关
- **THEN** ENABLE_REALTIME_EVENTS 存在于 settings 且出现在配置模板中

### Requirement: 降级判据查询

系统 SHALL 提供实时通道降级判据端点：返回通道启用状态与推荐连接模式。客户端 SHALL 据此选择连接策略（启用时先尝试长连接、失败回退长轮询）。该端点 SHALL 对所有认证用户可用且不受实时通道开关限制。

#### Scenario: 通道启用

- **WHEN** 实时通道开关开启时查询降级判据
- **THEN** 返回启用状态与长连接模式

#### Scenario: 通道关闭

- **WHEN** 实时通道开关关闭时查询降级判据
- **THEN** 返回关闭状态与长轮询模式
