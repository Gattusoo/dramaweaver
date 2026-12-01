# Proposal

## Why

`CustomJSONRenderer`（`dvadmin/utils/renderers.py`）对错误响应的包装规则是：**响应体含 `detail` 键时，只保留 `{code, msg: detail, data: null}`，丢弃其余全部字段**。这条规则对普通的 DRF 错误（`ValidationError` / `PermissionDenied` / `NotFound`）没问题，但把三类**靠错误体携带业务语义**的接口打断：

1. **助手提案应用 409**（`apps/creation/assistant/views.py` `_handle`）：后端特意返回 `{detail, status: <最新提案状态>}`，让前端把卡片从 PENDING 切到 STALE；渲染器剥掉 `status` 后前端永远收不到，每次重试都 409、过期说明与「基于最新版本重新生成」按钮永远不出现。
2. **长期记忆保存 409**（`apps/creation/assistant/views.py`）：返回 `{detail, content, revision}`（最新内容 + 版本号）供前端合并；被剥掉后冲突恢复只剩一句"记忆已被修改"，用户草稿与最新内容无法对照合并。
3. **助手消息 409（budget_exceeded）**（`apps/creation/assistant/views.py` `messages`）：返回 `{detail, code: "budget_exceeded"}`；被剥掉后前端只能按 HTTP 状态码一律当"上一轮还在进行"，预算耗尽的用户反复停止/重试也看不到真实原因（需调高预算）。

前端当前已做兜底（409 时回查资源最新状态），但回查是一次额外请求且存在窗口期竞态；错误体本来就把答案带着，只是被渲染器丢了。**恢复"错误体可携带少量附加字段"是数据契约问题，应该由后端修。**（2026-11-14 前端全量 code review 的 #6/#7/#8 三条确认项的根因。）

## What Changes

- **渲染器错误分支透传附加字段**：`CustomJSONRenderer._wrap` 的错误分支，当响应体为 dict 且含 `detail` 时，在 `{code, msg: detail, data}` 之外**原样保留其余顶层标量/对象字段**（如 `status`、`content`、`revision`、`code`）。`data` 保持 `null`（既有 `getErrorMessage` / 401 处理不受影响）。
- **关键字段防冲突**：透传字段若与 `code` / `msg` / `data` 键名冲突则**跳过该字段**（不覆盖信封固定三键）；`detail` 键本身不再重复透传（已进 `msg`）。
- **不做的**：不改成功响应与分页响应的包装；不改 401/403 的全局语义；不改前端 `client.ts` 的信封识别（`isEnvelope` 仍按 `code:number + msg:string` 判定，附加字段不影响）；错误分支其余子分支（无 `detail` 的字段校验错误、5xx request_id）行为不变。

## Capabilities

### Modified Capabilities

- `platform/api-conventions`: 「统一响应结构」不变；「业务错误码」的**错误体结构**从"仅 `{code, msg, data}`"扩展为"`{code, msg, data: null, ...附加业务字段}`"——接口可按需在错误体携带少量语义字段（提案最新 status、记忆最新内容/版本、budget_exceeded 标记），渲染器原样透传且不与信封键冲突。

## Impact

- **代码**: `dvadmin/utils/renderers.py` `CustomJSONRenderer._wrap` 错误分支（含 `detail` 的 dict：保留附加字段）——单一函数，约 5–10 行改动
- **行为兼容**: 既有只返回 `{detail}` 的错误接口响应体不变（无附加字段可透传，输出与现在完全一致）；带 `detail + 其他字段` 的三处助手接口从"只剩 detail"变为"完整返回"
- **前端跟进**（已迁至前端 openspec `frontend-error-envelope-consumption`）: 前端任务不在本仓库跟踪
- **测试**: 渲染器单测——①仅 detail：输出不变；②detail+status：status 透传；③detail+与信封冲突的键（code/msg/data）：被跳过不覆盖；④无 detail 字典：仍走 data.errors 分支
- **非目标**: 不改 SSE/文件下载（本就不包装）；不改 `dvadmin` 其它渲染逻辑；不在本变更里要求全部 409 接口都带附加字段（按需，调用方想带就带）
