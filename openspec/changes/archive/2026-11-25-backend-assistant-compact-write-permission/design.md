# Design

## 现状与根因

`compact` 与 `messages` / `tree_navigate` 同属会话写操作，但只有前者漏了同类的写权限校验：

| Action | `_own()` | `can_write_play` | `active_task` 409 | 限流 |
| --- | --- | --- | --- | --- |
| `messages` | ✅ | ✅（事务内） | ✅ | ✅ |
| `tree_navigate` | ✅ | ✅（phase1 7.1） | ✅ | ✅ |
| `compact` | ✅ | ❌ | ✅ | ❌ |
| `collaborate` | ✅ | ✅ | ✅ | ✅ |

`_own()` 只保证「会话属于当前用户」；短剧成员被降级/移除后，会话归属仍在，写权限已失。手动压缩会调用摘要模型并修改会话树活动分支，属于实质性写操作，必须与导航一致。

## 方案

在 `compact` 的 `_own()` 之后、参数与运行态判断之前插入：

```python
if not can_write_play(request.user, session.play):
    raise PermissionDenied("对该短剧只有只读权限，不能压缩会话上下文")
```

顺序选择：

1. `_own()`：不泄露他人会话是否存在（仍是 404）；
2. 写权限：403；
3. `instructions` 校验、`active_task` 409、执行压缩。

权限优先于 409 的原因：与 `tree_navigate` 保持一致；被收回权限的用户不应因「恰好有任务在跑」而得到不同的可重试语义。参数校验放在权限之后可避免未授权用户探测参数规则（与 navigate 现状一致）。

## 测试策略

- 单元/集成（`apps/creation/tests/`）：
  - owner 创建会话并产生消息 → `PlayMember.role = viewer` → 调用 compact，断言 403；`CompactionEntry.compacted` 未被调用（可通过会话树无 compaction 条目、或 mock summarizer 未调用断言）。
  - 恢复 owner → compact 返回 200 且摘要写入树。
  - 运行中（session.running_task 指向非终态 TaskRecord）→ compact 409。
- 回归：`messages` / `tree_navigate` 的 403/409 用例保持通过。
- 真实后端验收由前端 `tests/smoke_harness.py` + `tests/harness_backend_smoke.mjs` 复核；修复后该脚本的 `compact-viewer-permission` 预期由 200 变为 403。

## 兼容性 / 风险

- 仅收紧权限，不改变成功路径的响应形状。
- 现有前端已按 `canWrite` 禁用压缩入口，正常用户无感。
- 若存在依赖「只读成员也能压缩自己旧会话」的内部脚本，将收到 403；按主 spec 这属于预期行为，未发现此类调用方。
- 不改 `_summary_attribution_record` 等压缩内部实现。

## 待确认

- 是否同时给 compact 补 `_throttle`（navigate 已有限流；compact 是付费 LLM 调用）。本变更不做，避免扩大范围；如需，可单独立项按「压缩的预算与限流」处理。
