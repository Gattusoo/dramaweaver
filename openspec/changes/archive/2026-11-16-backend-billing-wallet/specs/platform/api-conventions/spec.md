# Spec Delta

## MODIFIED Requirements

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
