# Design

## Context

runner 侧韧性预算已交付（`DEFAULT_BUDGET` 三字段 + `budget_of` 合并），序列化器白名单未跟上。与 phase2 的 `max_collab_cost` 同构，但独立可实施。

## Decisions

### D1: delta 正文包含 phase2 扩展后的完整白名单

`2026-11-15-phase2-multi-agent-budget-remediation`（未归档）同样 MODIFIED `AgentConfig 助手模型字段契约`（补 `max_collab_cost` + null 三态）。本变更的 delta 正文直接写成**两个变更的并集**（`max_cost` / `max_collab_cost` / `max_iterations` / `max_tool_calls` + 韧性三字段），保证：

- phase2 先归档 → 本变更在其结果上追加，内容不丢；
- 本变更先归档 → phase2 归档时整段替换为并集文本，`max_collab_cost` 仍在。

归档顺序不影响最终 spec 内容。`max_collab_cost` 的 `null` 三态语义以 phase2 的 delta 为准（本 delta 引用同一段文字）。

### D2: 整数字段不接受 null / bool

- `null`：`budget_of` 把 `None` 当"用默认值"，若序列化器放行 `null`，用户无法区分"未配置"与"显式提交 null"——语义塌缩且无收益。
- `bool`：Python `isinstance(True, int)` 为真，须显式排除（phase2 变更的 2.2 同口径）。
- `max_total_tool_attempts=0` 是合法显式值（"按推导"），不能被"正数"校验误杀。

### D3: 只开写侧，不动 budget_of

`budget_of()` 的合并语义（`cfg.items()` 里 `v is not None` 才覆盖默认）是运行时行为，有既有测试。本变更改动仅限序列化器白名单 + 校验，最小 diff、零迁移、可独立回滚。

## Risks / Trade-offs

- [两未归档 delta 同 header] → D1 并集文本化解；若后端归档工具校验"MODIFIED 须与主 spec 现文一致"，后归档者 rebase 一次即可（低风险）。
- [前端提前接表单] → 前端任务 5.3 明确以本变更为前置，未落地前不交付控件（已在 tasks 标注）。

## Migration Plan

无迁移。合并即生效；回滚 = revert 序列化器改动。

## Open Questions

无——字段语义全部来自已归档的 harness-resilience spec（session「硬终止条件」max_tool_attempts / max_total_tool_attempts）与 runner 默认值。
