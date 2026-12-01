# Proposal: 助手韧性预算字段序列化接线

> 由前端会话按「后端改动落后端 openspec，由后端实现」惯例立项：只写规划文档，不改 .py / 迁移。前端对应消费变更为 `shortplayweb/openspec/changes/frontend-assistant-harness-consumption`（任务 5.3）。

## Why

后端 `2026-11-11-backend-assistant-harness-resilience`（已归档）在 runner 侧交付了韧性预算：`DEFAULT_BUDGET` 含 `max_tool_attempts=3`、`max_total_tool_attempts=0`（按 `max_tool_calls*2` 推导）、`tool_retry_backoff_ms=250`（`apps/creation/assistant/runner.py:23-31`），`budget_of()` 合并 `DEFAULT_BUDGET` 内已知键（`runner.py:54-56`）。

但 `AgentConfigSerializer.validate_assistant_budget` 白名单只有 `max_cost` / `max_iterations` / `max_tool_calls`（`apps/creation/serializers/agent.py:66`），通过 API 提交任一韧性字段都被 400 拒绝（"未知字段"）。结果：

- 三个字段**不可配置**，只能吃 runner 默认值；
- `agent-maturity-upgrade` 验收标准里"每个预算字段实际生效"不成立；
- 前端 harness 消费变更的预算表单任务无法交付——加了控件就是"保存必失败"。

与 `2026-11-15-phase2-multi-agent-budget-remediation` 发现的 `max_collab_cost` 缺口同构：**消费方读取、序列化器拒绝**的错配。

## What Changes

- `validate_assistant_budget` 白名单补三个韧性字段：
  - `max_tool_attempts`：正整数（单工具尝试上限，含重试/修复/降级）
  - `max_total_tool_attempts`：正整数或 `0`（`0` = 按 `max_tool_calls*2` 推导；整轮全局上限）
  - `tool_retry_backoff_ms`：正整数（TRANSIENT 退避基数，毫秒）
- 整数字段拒绝 `bool` 与 `null`（`budget_of` 对 `None` 的语义是"用默认值"，无"显式不限制"场景——它们不是金额类，没有关闭语义）。
- 响应回显 `assistant_budget` 原样提交值（含新字段）。
- **不改 `budget_of()`**：运行时合并语义（字段缺失/`None` → 默认值）保持不变；本变更只打开写侧入口。

## Non-goals

- 不改 runner 韧性循环 / ToolExecutor / resilience.py（行为已交付且有 `test_assistant_harness` 覆盖）。
- 不动 `max_collab_cost`（已由 phase2 变更覆盖；本变更 delta 的 requirement 正文已包含 phase2 的白名单扩展，两变更任意顺序归档均不丢内容，见 design D1）。
- 不加迁移（`assistant_budget` 是 JSONField）。

## Capabilities

### Modified Capabilities

- `data-model/ai-config`：`AgentConfig 助手模型字段契约` 的 `assistant_budget` 白名单纳入韧性三字段（requirement 正文含 phase2 扩展后的完整白名单 + 新增 scenario）。

## Impact

- **代码**：`apps/creation/serializers/agent.py`（约 +6 行）。
- **测试**：新增——三字段各 PATCH 正数成功并回显；`null` 各 400；`bool` 400；`max_total_tool_attempts: 0` 成功；未知键仍 400；既有预算用例保持绿。
- **兼容性**：纯放宽白名单，存量配置不受影响；与 phase2 变更改同一函数但不同字段区域，先后实施均可。
- **前端联动**：解封 `frontend-assistant-harness-consumption` 任务 5.3（AgentConfig 预算表单）的后端前置。
