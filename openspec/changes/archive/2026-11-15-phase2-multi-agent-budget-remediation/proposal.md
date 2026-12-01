# Proposal: Phase 2.1 多 Agent 协作预算缺陷修复与限额语义

## Why

Phase 1 的 `/code-review max` 专项审查顺带命中 Phase 2.1 多 Agent 协作的预算缺陷。核查后发现这不是单个 bug，而是**三层叠加**，导致"多 Agent 轮次受费用上限约束"这条已有要求从上线起就没有真正生效：

1. **配不了**：`assistant_budget` 的序列化器白名单只允许 `max_cost` / `max_iterations` / `max_tool_calls`，`max_collab_cost` 虽在默认预算与消费方中存在，但通过 API 提交会被拒（"未知字段"）。这是典型的开关未接线。
2. **默认无限制**：`max_collab_cost` 默认 `None`。协作可被**自动触发**（复杂度超阈值且两个开关均开时由 `runner` 直接进入），用户没有主动要求却在无上限地执行 3 候选 + 3 审稿 + 1 导演的调用序列。
3. **配了也不完全生效**：`Agent.run` 用「本角色增量」`task_cost - start_cost` 去比「整轮总额」`cap`，量纲错配，每个角色都以为自己有完整一份额度；`_over_cap()` 只在角色之间检查。单角色可越过上限一整份。

此外，`total_tokens` 的累加只写在 `runner._loop` 的循环体内，而协作路径在进入循环前就 `return` —— 协作轮的全部 token 用量被静默丢弃。

最后，`None` 在预算字段上同时承担三个含义：字段未配置、明确不限制、计算不出上限。三者不可区分，使"给协作配一个安全默认值"与"允许用户显式选择不限制"无法共存。

## What Changes

### A. 限额三态语义

预算字段的取值语义明确为三态，并据此区分"未配置"与"显式不限制"：

| 取值 | 语义 |
|---|---|
| 字段缺失 | 使用系统默认（`max_collab_cost` 默认 ¥1.00；`max_cost` 默认为不限制） |
| `null` | 显式不限制（覆盖默认值） |
| 正数 | 限制到该值 |

- `budget_of` 不再丢弃用户显式提交的 `null`，使"显式不限制"能够覆盖默认值。
- `max_iterations` / `max_tool_calls` SHALL NOT 接受 `null`（它们没有"不限制"的合理语义，且下游按整数消费），序列化器须拒绝。

### B. 协作费用上限的默认值与生效

- `max_collab_cost` 默认值设为 ¥1.00（复用既有确认阈值 `ALERT_THRESHOLD` 的概念），为**自动触发**的协作路径提供兜底。
- `max_cost` 保持默认不限制——会话级上限由用户/管理员显式配置，未配置即不限制是合理语义。

### C. 修复上限的实际生效

- `Agent.run` 的循环内检查改为与协调者同口径（比整轮累计而非角色增量），消除量纲错配。
- 序列化器白名单补 `max_collab_cost`。
- 响应回显实际生效的额度，使客户端可渲染"限制到 ¥X / 不限制"两种状态。

### D. token 记账

把 `total_tokens` 的累加从 `_loop` 循环体抽为共用函数，协作路径返回前调用。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `assistant/multi-agent`：协作费用上限须按整轮累计口径在角色内部生效；新增 `max_collab_cost` 的默认值与显式不限制语义。
- `assistant/session`：预算字段须区分"未配置"与"显式不限制"，默认值只在字段缺失时生效。
- `data-model/ai-config`：`assistant_budget` 白名单纳入 `max_collab_cost`；`null` 仅允许用于金额类字段。

## Impact

### 代码影响

- `apps/creation/assistant/runner.py`：`DEFAULT_BUDGET.max_collab_cost` 设为 1.00；`budget_of` 不再过滤显式 `null`；抽出 `_add_tokens`。
- `apps/creation/assistant/multi_agent.py`：`Agent.run` 的 cap 检查口径与 `_over_cap` 对齐；`_maybe_collaborate` 返回前累计 token。
- `apps/creation/serializers/agent.py`：白名单补 `max_collab_cost`；`null` 仅允许金额类字段；回显生效额度。
- `apps/creation/assistant/serializers.py`：会话详情回显生效的协作额度。

### 测试影响

新增回归：畸形上限配置被拒；字段缺失时使用默认值；显式 `null` 时不限制；单角色不越过整轮上限；协作轮 token 计入统计。既有 `test_multi_agent`（32 用例）须保持通过，其中 `budget = {"max_cost": None, "max_collab_cost": None}` 的构造语义由"无限制"变为"显式不限制"，行为不变。

### 契约与兼容性

- **行为变更**：`assistant_budget` 为空的现有配置，其协作轮次将从"无限制"变为"受 ¥1.00 约束"。这是本次唯一影响存量数据行为的改动，须在发布说明中明确。
- `assistant_budget` 新增可写字段 `max_collab_cost`，属向后兼容的扩展。
- 无数据库迁移（JSONField 结构不变），无新增依赖。
- 不影响 Phase 1 的修复内容，两者可独立实施与回滚。

## Non-goals

- 不重构多 Agent 的分工编排、竞争择优或角色注册表。
- 不改动 `assistant/evaluation` 的接受率口径（属 Phase 1.7，留在 `2026-11-15-phase1-max-review-remediation`）。
- 不为 `max_cost` 引入默认上限（会话级预算属产品策略，本次只保证协作这条自动路径有兜底）。
- 不改动协作轮次的降级策略（角色失败仍降级继续）。
- 不处理需要真实模型环境才能验证的协作质量与延迟指标。
