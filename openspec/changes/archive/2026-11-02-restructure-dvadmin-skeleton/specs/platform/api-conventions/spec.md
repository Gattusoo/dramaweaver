# Spec Delta

## Purpose

统一后端所有 JSON 接口的响应结构、分页参数、业务错误码与异常处理，让前端能按固定结构解析结果、按错误码区分错误，并保证服务端异常细节不泄露给客户端。

## ADDED Requirements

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

系统 SHALL 为错误响应返回 `{code, msg, data}`，其中 `msg` 为可展示的错误说明，`code` 为固定的业务错误码：4000 通用参数错误、4010 未认证或认证失效、4030 无权限、4040 资源不存在、4050 方法不允许、4090 状态冲突、4290 请求过于频繁、5000 服务器内部错误。字段校验失败时 `code` 为 4000，`data.errors` SHALL 按字段列出错误信息。后续功能新增的业务错误码 SHALL 在接口文档的错误码表登记，且同一含义不得复用不同的码。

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
