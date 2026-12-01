# Proposal: 手动压缩接口缺少写权限校验

> 由前端会话在 `frontend-assistant-harness-consumption` 5.1 真实后端验收中发现并按「后端改动落后端 openspec，由后端实现」惯例立项：只写规划文档，不改 .py / 迁移。前端对应变更：`shortplayweb/openspec/changes/frontend-assistant-harness-consumption`。

## Why

真实后端验收（隔离 Django + 临时 sqlite，2026-11-25）复现：

1. owner 创建助手会话并产生历史；
2. 将 owner 的 `PlayMember.role` 降为 `viewer`（权限被收回，会话归属不变）；
3. `POST /api/assistant/sessions/{id}/tree/navigate/` → **403**（符合预期）；
4. `POST /api/assistant/sessions/{id}/compact/` → **200**，并真实执行了 LLM 摘要、改写会话树。

根因在 `apps/creation/assistant/views.py` 的 `compact` action（约 374-397 行）：只调用 `_own()` 校验会话归属与 `active_task(session)` 校验运行中，**没有** `can_write_play(request.user, session.play)`。同文件 `tree_navigate`（phase1 修复 7.1）已补该守卫，`messages` 也在事务内校验；`compact` 是唯一漏网的会话写操作。

主 spec `assistant/session`「会话与轮次」已明确要求：「会话的写操作（提交消息、触发协作、**手动压缩**、会话树导航）SHALL 校验当前用户对该短剧仍有写权限……权限在会话创建后被收回时，上述操作 SHALL 返回 403」。因此这是实现与既有 spec 的偏差，不是新增需求。

影响：被降级为只读的前成员仍可通过手动压缩改写会话树、触发付费摘要模型调用（虽只影响自己的会话，但违反权限收回语义，且可被脚本反复调用消耗预算）。前端 UI 已按 `canWrite` 禁用压缩按钮，无法在正常情况下触发；该缺陷仅 API 层可绕过。

## What Changes

- `AssistantSessionViewSet.compact` 在 `_own()` 之后、`active_task()` 之前校验 `can_write_play(request.user, session.play)`；无写权限抛 `PermissionDenied`（403）。
  - 权限判定先于运行中判定：权限被收回且轮次运行中时返回 403 而非 409，与 `tree_navigate` 现有顺序一致。
- 补 API 回归：owner 降为 viewer 后调用 compact → 403，且不产生 CompactionEntry、不写会话树、不调用摘要模型；恢复 owner 后 compact → 200。
- 补 409 回归：存在运行中轮次时 compact → 409（现有行为，防回归）。
- `docs/API.md` 会话 compact 段落补「需该短剧写权限；只读成员 403；运行中 409」。

## Non-goals

- 不改压缩算法、切割点、摘要提示词或 `assistant_compaction` 配置。
- 不改变「会话仅创建者可读写」的归属模型，不引入管理员跨会话操作。
- 不调整 navigate 已有校验顺序或错误文案。
- 不新增迁移。

## Capabilities

- `assistant/session`（MODIFIED：会话与轮次——补「手动压缩」的 403/409 场景断言）

## Impact

- `apps/creation/assistant/views.py`：`compact` action 增加写权限守卫。
- 测试：`apps/creation/tests/` 助手会话/压缩用例新增 viewer 403、运行中 409。
- 无 API 形状变化；前端无需改动（压缩入口已按 `canWrite` 禁用，修复后仅补齐服务端强制）。
