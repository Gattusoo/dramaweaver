# Tasks

## 1. 修复

- [x] 1.1 `apps/creation/assistant/views.py` 的 `compact` action：在 `_own()` 后、`active_task()` 前加入 `can_write_play(request.user, session.play)` 校验，无权限抛 `PermissionDenied`（403）。
- [x] 1.2 确认权限判定先于 `instructions` 校验与 409：只读成员即使轮次运行中也返回 403，普通成员运行中返回 409。

## 2. 测试

- [x] 2.1 新增/扩展 `apps/creation/tests/` 用例：owner 创建会话并产生历史 → 成员角色降为 viewer → `POST /compact/` 返回 403，断言未生成 compaction 条目（会话树无 `compaction` entry）且未调用摘要模型。
- [x] 2.2 恢复 owner 后 compact 返回 200，摘要写入会话树。
- [x] 2.3 运行中（非终态 `running_task`）compact 返回 409，会话树不变。
- [x] 2.4 回归 `messages` / `tree_navigate` 的 403/409 用例保持通过。

## 3. 文档与验收

- [x] 3.1 `docs/API.md` 会话 compact 段落补「需短剧写权限；只读成员 403；运行中 409」。
- [ ] 3.2 后端 `openspec validate --all` 通过（✅ 2026-11-28：80/80）；实现后由前端 `tests/harness_backend_smoke.mjs` 复核 `compact-viewer-permission` 由 200 变为 403（前端 agent 职责，待跑）。

## Dependencies / Boundaries

- 主 spec `assistant/session`「会话与轮次」已要求手动压缩校验写权限；本变更只补实现与测试，不新增需求。
- 不在本变更中处理 compact 的限流/预算归因（如需另立变更）。
