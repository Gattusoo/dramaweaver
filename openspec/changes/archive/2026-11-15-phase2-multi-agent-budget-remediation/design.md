# Design: 多 Agent 协作预算修复与限额三态

## Context

见 `proposal.md` — Why。技术约束如下。

**上限检查的量纲错配**：

```python
# CoordinatorAgent.__init__ 算一次；此时本轮 cost=0，故 cap ≈ 本轮可用总额
self.cap = _cost_cap(session, self.budget)

def _over_cap(self):                                    # 角色之间检查
    return task_cost(self.record) >= self.cap           # 整轮累计 vs 整轮总额 ✓

def run(self, task, *, cap=None, ...):                  # 角色内部检查
    start_cost = task_cost(self.record)
    if cap is not None and task_cost(self.record) - start_cost >= cap:
        #                    角色增量          vs   整轮总额  ✗ 量纲错配
```

因为量纲错配，每个角色都从 0 起算，各自拥有完整一份 `cap`。

**三态被压成两态**：

```python
# runner.budget_of
out = dict(DEFAULT_BUDGET)
out.update({k: v for k, v in cfg.items() if k in DEFAULT_BUDGET and v is not None})
#                                                            ^^^^^^^^^^^^^^^^
# 用户显式提交的 null 在这里被丢弃 → 无法表达"我就是要不限制"
```

`DEFAULT_BUDGET["max_collab_cost"] = None` 又让"未配置"与"不限制"同值。两者叠加的结果是：一旦给 `max_collab_cost` 设默认值，用户将无法关闭它。

**token 记账**：`total_tokens` 的更新只写在 `runner._loop` 的循环体内（`runner.py:516`），协作路径在进入循环前 `return collaborated`（`runner.py:463`）。

**配置层**：`serializers/agent.py:64` 的白名单是 `("max_cost", "max_iterations", "max_tool_calls")`，缺 `max_collab_cost`，API 提交会被判"未知字段"。

## Goals / Non-Goals

**Goals**

- 协作上限在角色内部真实生效（口径统一）。
- 用户可在"限制到 ¥X"与"不限制"之间显式选择，且默认安全。
- 协作轮的 token 进入会话统计。

**Non-Goals**

- 不改协作编排流程与角色数量。
- 不引入按角色分配固定配额（早执行的角色会挤占后续额度，反而降低产出）。
- 不给 `max_cost` 加默认值。

## Decisions

### D1. 上限检查统一为整轮累计口径（只改基准，不改额度计算）

**决定**：`Agent.run` 的循环条件改为 `task_cost(self.record) >= cap`，与 `_over_cap` 同口径。`start_cost` 保留，仅用于计算 `AgentResult.cost`（表达"本角色花了多少"）。

**理由**：`cap` 是"整轮可用总额"，`task_cost(record)` 是"整轮累计已用"，两者直接可比。原实现拿"角色增量"去比"整轮总额"，是量纲错误而非额度计算错误——所以**不需要**每次重算剩余额度（我最初的设计方案过度了），改一个比较基准即可。

**备选方案**：每次下发前把 `cap` 重算为"上限 − 已消耗"。被否决——改对了但复杂了：`cap` 会随角色变化，`AgentResult.cost` 与截断判断的语义要重新解释；而基准对齐后 `cap` 保持"本轮总额"的稳定语义。

### D2. 三态语义：字段缺失 / null / 正数

**决定**：`budget_of` 改为区分"键存在且为 `null`"与"键缺失"：

```python
out = dict(DEFAULT_BUDGET)
for k, v in cfg.items():
    if k in DEFAULT_BUDGET:      # 不过滤 None
        out[k] = v
```

`DEFAULT_BUDGET["max_collab_cost"] = Decimal("1.00")`；`max_cost` 仍为 `None`（不限制）。

**理由**：三态是配置系统的正常需求，"显式关闭默认值"必须有表达方式。当前 `if v is not None` 的过滤让 `null` 退化为"未配置"，与 `DEFAULT_BUDGET` 里的 `None` 撞车。

**风险**：`max_iterations` / `max_tool_calls` 若被提交为 `null`，下游 `int(budget["max_iterations"])` 会 `TypeError`。缓解：序列化器拒绝这两个字段的 `null`（见 D4），并在 `budget_of` 对非金额字段做 `None` 兜底（回退默认值）。

### D3. `max_collab_cost` 默认 ¥1.00，`max_cost` 保持不限制

**决定**：只有协作额度有默认值。

**理由**：协作会被**自动触发**（复杂度超阈值 + 双开关），用户没有主动要求却在消耗 7 次模型调用；这条路径必须有兜底。而 `max_cost` 是会话级预算，由用户/管理员显式配置，"没配就是不限制"是合理的产品语义，加默认值反而会意外中断正常会话。

数值取 ¥1.00 的理由：复用 `ALERT_THRESHOLD`（`cost_estimator.py:21`）的概念一致性；按兜底单价 ¥0.01/1k tokens 估算，一次完整协作（3 候选 + 3 审稿 + 1 导演，约 14k tokens）≈ ¥0.14，¥1.00 可支撑 6~7 轮，不会误伤正常使用。

**风险**：这是本变更唯一影响存量数据行为的改动——`assistant_budget = {}` 的现有配置（库中 2 条）将从"无限制"变为"受 ¥1.00 约束"。缓解：按上述估算不会误伤；在发布说明中明确；用户可显式设 `null` 恢复不限制。

### D4. 序列化器：白名单补齐 + `null` 仅限金额字段

**决定**：
- 白名单加 `max_collab_cost`。
- `max_cost` / `max_collab_cost` 接受 `null`；`max_iterations` / `max_tool_calls` 拒绝 `null`。
- 响应回显生效额度（含默认值生效后的实际值），使前端能区分"限制到 ¥X"与"不限制"。

**理由**：`max_collab_cost` 当前"消费方读、序列化器拒"是典型的接线错配，正是 Phase 0 审查建的那类静态一致性检查要防的问题。`null` 的语义按字段区分，是因为"不限制迭代次数"在 `for _ in range(max_iterations)` 里没有合理实现。

### D5. token 累加抽成 `_add_tokens` 共用

**决定**：新增 `_add_tokens(session, usage)`，`_loop` 循环体内与 `_maybe_collaborate` 返回前都调用。

**理由**：现状是内联的 `F("total_tokens") + ...`，复制一份到协作路径会产生两份可能漂移的实现。抽函数后两条路径共享同一口径，将来加缓存 token 之类字段只改一处。

## Risks / Trade-offs

- **[默认值 ¥1.00 是行为变更]** → 已量化：按兜底单价一次完整协作 ≈ ¥0.14，¥1.00 可跑 6~7 轮；用户可显式 `null` 关闭。发布说明须标注。
- **[`budget_of` 不再过滤 `None` 后，畸形配置可能漏到下游]** → 序列化器做类型校验（D4），`budget_of` 对非金额字段保留 `None`→默认值兜底，双层防护。
- **[上限口径收紧后协作可能更早结束]** → 这是修正而非退化：现状是"看起来受约束、实际不约束"。
- **[回显"生效额度"改变了响应形状]** → 属新增只读字段，向后兼容；前端可选择性消费。
- **[`Decimal("1.00")` 与 JSON 数字比较]** → `_cost_cap` 已用 `Decimal(str(...))` 归一，保持该写法。

## Migration Plan

无数据库迁移（`assistant_budget` 是 JSONField，结构不变）。

部署后行为变化：现有 `assistant_budget = {}` 的 2 条配置，协作轮次从无限制变为受 ¥1.00 约束。回滚：还原 `DEFAULT_BUDGET["max_collab_cost"] = None` 与 `budget_of` 的过滤逻辑即可，无持久化副作用。

## Open Questions

无。
