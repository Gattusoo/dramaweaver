# platform/api-conventions Specification

## Purpose
统一后端所有 JSON 接口的响应结构、分页参数、业务错误码与异常处理，让前端能按固定结构解析结果、按错误码区分错误，并保证服务端异常细节不泄露给客户端。

## Requirements

### Requirement: 统一响应结构

系统 SHALL 以 `{code, msg, data}` 结构返回所有 JSON 接口的响应体。成功时 `code` 为 2000，`msg` 为简短说明，`data` 为业务数据（对象、数组或 null）。HTTP 状态码 SHALL 保持真实语义（200、201、204 之外的成功码按原样返回），不得把错误包装成 HTTP 200。

#### Scenario: 获取单个对象

- **WHEN** 已认证用户请求 GET /api/plays/{id}/ 且有权访问
- **THEN** 返回 HTTP 200，响应体为 `{code: 2000, msg: "ok", data: {id, title, ...}}`

#### Scenario: 创建对象

- **WHEN** producer 提交 POST /api/plays/ 创建成功
- **THEN** 返回 HTTP 201，响应体 `code` 为 2000，`data` 为新建对象

#### Scenario: 删除成功无内容

- **WHEN** 用户删除一个有权删除的对象
- **THEN** 返回 HTTP 204，响应体为空

### Requirement: 统一分页

系统 SHALL 用 `page`（从 1 开始）与 `limit`（默认 20，最大 200）两个查询参数分页，分页列表响应为 `{code: 2000, msg, page, limit, total, data}`，其中 `data` 为当前页记录数组、`total` 为总记录数。请求页码超过末页时 SHALL 返回空数组而不是 404。

#### Scenario: 指定页大小

- **WHEN** 用户请求 GET /api/episodes/?page=2&limit=10，共有 25 条可见分集
- **THEN** 返回 `{code: 2000, page: 2, limit: 10, total: 25, data: [10 条]}`

#### Scenario: 页码越界

- **WHEN** 用户请求 GET /api/episodes/?page=99&limit=10，共有 25 条
- **THEN** 返回 HTTP 200，`total` 为 25，`data` 为空数组

#### Scenario: 页大小超上限

- **WHEN** 用户请求 limit=1000
- **THEN** 按最大值 200 返回

### Requirement: 业务错误码

系统 SHALL 为错误响应返回 `{code, msg, data}`，其中 `msg` 为可展示的错误说明，`code` 为固定的业务错误码：4000 通用参数错误、4010 未认证或认证失效、4030 无权限、4040 资源不存在、4050 方法不允许、4090 状态冲突、4290 请求过于频繁、5000 服务器内部错误；计费族业务码：4001 积分不足（HTTP 402）、4003 短剧冻结（随成员体系变更登记）、4029 渲染额度用完（HTTP 402）。字段校验失败时 `code` 为 4000，`data.errors` SHALL 按字段列出错误信息。后续功能新增的业务错误码 SHALL 在接口文档的错误码表登记，且同一含义不得复用不同的码。

当错误响应体（视图返回的原始 dict）在 `detail` 之外还携带**附加业务字段**（如提案最新 `status`、长期记忆最新 `content`/`revision`、预算超限语义标记、计费语义标记 `reason`/`needed`/`balance`）时，渲染器 SHALL 将这些附加字段**原样保留在信封顶层**，即错误响应为 `{code, msg, data: null, ...附加业务字段}`。`data` 在含 `detail` 的错误中 SHALL 保持 `null`。渲染器 SHALL NOT 透传与信封固定键（`code`/`msg`/`data`）同名的附加字段——信封三键优先，冲突键直接丢弃；视图需要携带语义标记时 SHALL 选用不与信封键冲突的键名（计费语义统一用 `reason`）。仅返回 `detail` 的既有错误接口输出 SHALL 保持不变。

#### Scenario: 字段校验失败

- **WHEN** 用户 POST /api/plays/ 时缺少必填字段 title
- **THEN** 返回 HTTP 400，`code` 为 4000，`data.errors.title` 为该字段的错误信息列表

#### Scenario: 无权限

- **WHEN** viewer 尝试 PATCH 被授权短剧的分集
- **THEN** 返回 HTTP 403，`code` 为 4030，`msg` 为拒绝原因

#### Scenario: 状态冲突

- **WHEN** 用户对不在审核暂停态的短剧调用 approve
- **THEN** 返回 HTTP 409，`code` 为 4090

#### Scenario: 未认证

- **WHEN** 未携带 token 请求 GET /api/plays/
- **THEN** 返回 HTTP 401，`code` 为 4010

#### Scenario: 积分不足

- **WHEN** 属主余额不足，任务派发预扣失败
- **THEN** 返回 HTTP 402，`code` 为 4001，信封含 `reason: "insufficient_points"` 与 `needed`/`balance`（int 分）

#### Scenario: 渲染额度用完

- **WHEN** 属主当日渲染时长达上限
- **THEN** 返回 HTTP 402，`code` 为 4029，`msg` 附当日额度说明

#### Scenario: 错误体携带附加业务字段

- **WHEN** 视图对过期提案的 apply 返回 HTTP 409，响应体为 `{detail: "提案已过期：目标文本已被更新，请重新生成", status: "STALE"}`
- **THEN** 客户端收到的信封为 `{code: 4090, msg: "提案已过期：目标文本已被更新，请重新生成", data: null, status: "STALE"}`
- **AND** 前端可直接据 `status === "STALE"` 切换提案卡片状态，无需再回查提案详情

#### Scenario: 附加字段与信封键冲突时被丢弃

- **WHEN** 视图返回错误体 `{detail: "会话费用已达上限", code: "budget_exceeded"}`
- **THEN** 信封 `code` 仍为数字业务码（如 4090），字符串 `"budget_exceeded"` 不透传
- **AND** 视图应改用不冲突的键名（如 `reason: "budget_exceeded"`）携带该标记

#### Scenario: 仅 detail 的错误输出不变

- **WHEN** 视图返回 `{detail: "上一轮对话尚未结束"}`（HTTP 409，无附加字段）
- **THEN** 信封输出为 `{code: 4090, msg: "上一轮对话尚未结束", data: null}`，与既有行为完全一致

### Requirement: 服务端异常不外泄

系统 SHALL 在未预期异常时返回 HTTP 500 与 `{code: 5000, msg: "服务器内部错误", data: {request_id}}`，不得在响应中包含异常类型、异常信息或堆栈。`request_id` SHALL 同时写入服务端日志，便于按 ID 排查。

#### Scenario: 视图内部抛出未预期异常

- **WHEN** 某接口处理过程中发生数据库错误
- **THEN** 响应体只含通用提示与 request_id，日志中记录完整堆栈与同一 request_id

### Requirement: 不包装的响应

系统 SHALL 对文件下载（字幕导出、成片下载等）与 SSE 事件流保持原始响应内容，不套用统一响应结构。

#### Scenario: 导出字幕

- **WHEN** 用户请求 GET /api/subtitle-tracks/{id}/export/srt/
- **THEN** 返回 SRT 文本附件，内容不被 JSON 包装

#### Scenario: 助手事件流

- **WHEN** 用户订阅创作助手会话的 SSE 事件流
- **THEN** 事件按 SSE 格式逐条推送，不被 JSON 包装

### Requirement: 计费错误码与信封字段

系统 SHALL 将 HTTP 402 的默认业务码映射为 4001（积分不足）；当错误语义为每日渲染额度用完时，视图 SHALL 通过 `response.business_code = 4029` 显式覆盖默认映射。余额不足响应 SHALL 在信封**顶层**携带 `reason="insufficient_points"`、`needed`（需扣分，int）与 `balance`（当前余额，int 分），`data` SHALL 为 `null`；视图 SHALL NOT 把 `needed`/`balance` 放进 `data`——渲染器对含 `detail` 的错误强制 `data=null`，放进去会丢失。计费语义标记 SHALL 统一使用不与信封固定键冲突的键名（`reason`/`needed`/`balance`），后续计费业务码 SHALL 沿用 `response.business_code` 机制登记，SHALL NOT 为区分计费错误把 HTTP 状态包装成 200。

#### Scenario: 402 默认映射为 4001

- **WHEN** 视图返回 HTTP 402 且未显式设置 `business_code`
- **THEN** 信封 `code` 为 4001，`msg` 为可展示文案，`data` 为 null

#### Scenario: 每日渲染额度显式 4029

- **WHEN** 同步门禁因属主当日渲染时长超限拒绝
- **THEN** 信封 `code` 为 4029（覆盖 402 默认映射），顶层 `reason="daily_render_exhausted"`，`msg` 含当日用量/上限

#### Scenario: 余额不足金额字段在顶层

- **WHEN** 属主余额 100 分、预扣需要 500 分，同步门禁拒绝
- **THEN** 信封为 `{code:4001, msg, data:null, reason:"insufficient_points", needed:500, balance:100}`
- **AND** 客户端可直接读顶层 `needed`/`balance`，无需解析 msg 文本
