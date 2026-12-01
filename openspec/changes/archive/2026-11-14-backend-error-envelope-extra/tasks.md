# Tasks

## 1. 渲染器：错误分支透传附加字段

- [x] 1.1 `dvadmin/utils/renderers.py` `CustomJSONRenderer._wrap` 错误分支（含 `detail` 的 dict）：在 `{code, msg, data}` 之外，把响应体中除 `detail` / `code` / `msg` / `data` / `request_id` 之外的顶层键原样并入信封顶层；验证：`{"detail": "提案已过期", "status": "STALE"}` → `{"code": 4090, "msg": "提案已过期", "data": null, "status": "STALE"}`
- [x] 1.2 冲突键跳过确认：响应体若带 `code`/`msg`/`data` 键（与信封三键同名），这三个键不透传、信封值优先；验证：`{"detail": "x", "code": "budget_exceeded"}` → 信封 `code` 仍为数字业务码，`"budget_exceeded"` 不出现
- [x] 1.3 既有输出回归确认：仅 `{detail}` 的错误输出不变（`{"code", "msg", "data": null}`）；5xx 的 `request_id` 分支不变；无 `detail` 的字段校验分支（`data.errors`）不变
- [x] 1.4 渲染器单测覆盖上述四个场景（仅 detail / detail+附加字段 / detail+冲突键 / 无 detail）

## 2. 助手三处 409 接口带上语义字段

- [x] 2.1 `apps/creation/assistant/views.py` `messages`：预算超限的 409 响应在 `detail` 之外带语义标记——**键名不能用 `code`（与信封冲突会被 D1.2 跳过）**，改用 `reason: "budget_exceeded"`（或后端统一选定的不冲突键名）；"上一轮进行中"的 409 仍只带 `detail`；验证：预算耗尽发消息 → 响应体 `{code: 4090, msg, data: null, reason: "budget_exceeded"}` 且经渲染器后 `reason` 存活
- [x] 2.2 `AssistantProposalViewSet._handle` 的 409（`Response({"detail": str(exc), "status": proposal.status}, status=exc.status_code)`）：确认经新渲染器后 `status` 透传（该视图代码无需改动，回归确认即可）；验证：对过期提案 apply → 响应体含 `status: "STALE"`
- [x] 2.3 长期记忆保存 409：确认最新 `{content, revision}` 透传（若当前实现是返回完整记忆对象，确认字段在顶层而非嵌套；嵌套则调整为顶层或前端按嵌套读取——以后端实现为准，在任务完成时注明实际形状）。**实际形状**：`load_memory` 返回 `{content, revision, updated_at, updated_by}` 全部顶层，409 经 `{"detail", **load_memory(play)}` 合并后 content/revision/updated_at/updated_by 四字段均在响应体顶层，经渲染器后原样透传
- [x] 2.4 三处接口真实环境冒烟（隔离进程，参照 shortplayweb 前端 tests/ 的联调手法：stub Celery、不碰真实 DB）。已做：DiscoverRunner 测试库隔离进程冒烟四场景全过——① budget 409 `reason: "budget_exceeded"` 存活且信封 code=4090；② STALE 提案 apply 409 `status: "STALE"` 透传；③ 记忆冲突 409 `content`/`revision` 顶层透传；④ 仅 detail 409 输出逐字节不变

## 3. 前端跟进（已迁至前端 openspec）

> 前端任务不得留在后端仓库。原 3.1–3.3 已迁至 `shortplayweb/openspec/changes/frontend-error-envelope-consumption`，由前端跟踪实现。
