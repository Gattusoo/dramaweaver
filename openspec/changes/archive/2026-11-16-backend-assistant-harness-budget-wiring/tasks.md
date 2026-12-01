# Tasks

## 1. 序列化器白名单

- [x] 1.1 `validate_assistant_budget` 白名单补 `max_tool_attempts` / `max_total_tool_attempts` / `tool_retry_backoff_ms`；整数字段拒绝 `bool` 与 `null`
  - 验证：PATCH `{"max_tool_attempts": 5}` 成功回显；`{"max_tool_attempts": null}` 400；`{"max_tool_attempts": true}` 400 —— `HarnessBudgetWiringTests.test_resilience_fields_writable_and_echoed` / `test_resilience_fields_reject_null` / `test_resilience_fields_reject_bool` 全绿
- [x] 1.2 `max_total_tool_attempts` 接受 `0`（显式"按 max_tool_calls*2 推导"）；`tool_retry_backoff_ms` 为正整数毫秒
  - 验证：PATCH `{"max_total_tool_attempts": 0}` 成功；`{"tool_retry_backoff_ms": 500}` 成功；`{"max_total_tool_attempts": -1}` 400 —— `test_max_total_attempts_accepts_zero` / `test_negative_and_float_rejected` 全绿（BUDGET_NON_NEG_INT / BUDGET_POSITIVE_INT 分组校验）
- [x] 1.3 `budget_of()` 与 runner 韧性行为零改动（只开写侧入口）
  - 验证：`test_assistant_harness` 既有套件全绿；新增 `test_budget_of_defaults_untouched`——字段缺失时 `budget_of` 对三字段取默认值（3 / 0-推导 / 250），配置 5/40/500 后返回配置值

## 2. 回归与协调

- [x] 2.1 既有预算用例与 agent-config 序列化测试保持通过
  - 验证：`test_assistant` 56（含 phase2 契约 5 + 本变更 6）/ `test_multi_agent` 41 / `test_assistant_harness` 34 全绿，`assistant_budget` 相关用例无回归
- [x] 2.2 与 `2026-11-15-phase2-multi-agent-budget-remediation` 的同函数改动协调（不同字段区域；归档顺序见 design D1）
  - 验证：phase2 已实施（同函数 `max_collab_cost` 区），本变更在其基础上追加韧性字段区，两套用例同批运行通过；`validate --all` 55/55（两 delta 均在 changes 目录下校验通过）
- [x] 2.3 `openspec validate 2026-11-16-backend-assistant-harness-budget-wiring --strict` 与 `validate --all`
  - 验证：均通过
- [x] 2.4 更新 `2026-11-11-agent-maturity-upgrade/tasks.md` 审查历史表：登记本变更（harness 预算字段的序列化错配，phase1 max 审查未覆盖序列化层）
  - 验证：审查历史表该行补记实施状态，"本会话未实现"清单同步勾选
