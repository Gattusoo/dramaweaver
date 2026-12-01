# Tasks

## 1. 限额三态语义与默认值

- [x] 1.1 `runner.budget_of` 不再过滤显式 `null`：键存在即采用其值（含 `null`），键缺失才用 `DEFAULT_BUDGET`；已实现（budget_of 保留键存在且为 null 的值，非金额字段 null 兜底回默认值）
  - 验证：新增用例——`{"max_collab_cost": null}` 的生效值为 `None`（不限制）而非默认值；`{}` 的生效值为默认值 ¥1.00
- [x] 1.2 `DEFAULT_BUDGET["max_collab_cost"]` 设为 `Decimal("1.00")`，`max_cost` 保持 `None`；已实现（DEFAULT_BUDGET.max_collab_cost=Decimal("1.00")，max_cost 保持 None）
  - 验证：新增用例——空 `assistant_budget` 下 `budget_of()["max_collab_cost"]` 为 `Decimal("1.00")`
- [x] 1.3 `budget_of` 对非金额字段（`max_iterations` / `max_tool_calls`）的 `null` 做兜底：回退默认值而非把 `None` 漏到下游
  - 验证：新增用例——畸形配置 `{"max_iterations": null}` 经 `budget_of` 后为整数默认值，`int()` 不抛异常

## 2. 序列化器接线

- [x] 2.1 `AgentConfigSerializer.validate_assistant_budget` 白名单补 `max_collab_cost`；已实现（白名单补 max_collab_cost）
  - 验证：新增用例——PATCH `{"max_collab_cost": 2.5}` 保存成功，读回生效值 ¥2.50
- [x] 2.2 `null` 仅被金额类字段接受：`max_iterations` / `max_tool_calls` 提交 `null` 返回 400；已实现（BUDGET_NULLABLE 仅 max_cost/max_collab_cost）
  - 验证：新增用例——两个字段各自提交 `null` 均 400；`max_cost` / `max_collab_cost` 提交 `null` 均成功
- [x] 2.3 响应回显生效额度（默认值生效后的实际值），使客户端可区分"限制到 ¥X"与"不限制"；已实现（AgentConfigSerializer 新增只读 assistant_budget_effective，金额 Decimal 以字符串回显）
  - 验证：新增用例——未配置时响应中协作额度为 ¥1.00；显式 `null` 时为 `null`；配置 ¥0.50 时为 ¥0.50

## 3. 上限在角色内部生效

- [x] 3.1 `Agent.run` 的循环条件改为 `task_cost(self.record) >= cap`（与 `_over_cap` 同口径），`start_cost` 仅用于计算 `AgentResult.cost`；已实现（Agent.run 循环条件改 task_cost(self.record) >= cap，start_cost 仅计 AgentResult.cost）
  - 验证：新增用例——轮次已消耗部分费用后，单角色执行结束的总费用不超过上限；`AgentResult.cost` 仍表达本角色花费
- [x] 3.2 多角色连续执行不累计越界
  - 验证：新增用例——三个角色依次执行至接近上限，全部结束后总费用不超过上限
- [x] 3.3 既有 `test_cost_cap_stops_before_more_agents` 与 `test_multi_agent` 全套（32 用例）保持通过；其中 `budget = {"max_cost": None, "max_collab_cost": None}` 的语义由"无限制"变为"显式不限制"，行为不变
  - 验证：套件全绿，记录用例数

## 4. 协作轮次 token 计入统计

- [x] 4.1 从 `runner._loop` 抽出 `_add_tokens(session, usage)`，循环体内的内联更新改为调用该函数；已实现（runner._add_tokens 抽出，循环体改调用）
  - 验证：`test_assistant` 既有 token 断言仍绿
- [x] 4.2 `_maybe_collaborate` 返回前调用 `_add_tokens`，使协作轮全部角色的用量计入；已实现（CoordinatorAgent 汇总各角色 usage 为 run_collaboration 返回值 usage 字段，_maybe_collaborate 调 _add_tokens 入账）
  - 验证：新增用例——协作轮正常完成后会话 `total_tokens` 增加该轮全部角色的输入与输出 token

## 5. 集成验证

- [x] 5.1 `test_multi_agent` 全套（原 32 用例 + 新增）通过；实现后 test_multi_agent 41/41（原 32 + 新增 9：三态 5、上限口径 3、token 入账 1）
  - 验证：套件全绿并记录用例数
- [x] 5.2 相关套件回归（`test_assistant` / `test_multi_agent` / `test_evaluation` / agent-config 序列化测试）；实现后分批全绿：test_assistant 50 / harness+evaluation+planning+vision 213 / compaction+session_tree+preview+cost_estimator 145 / prereqs+agent_review+project_memory+skills 113 / toolset+learning+proposal_tree 113 / pipeline 15 / review_backlog+derivatives_style+integration_fixes+api_conventions 86 / media+membership+membership_static+rbac 57 / production+rendition+code_review_max+ffmpeg_quality 65 / ai_gateway+distribution 159 / billing 55
  - 验证：全部通过，无新增失败
- [x] 5.3 `openspec validate 2026-11-15-phase2-multi-agent-budget-remediation --strict` 与 `validate --all`；已通过（strict 通过，见下）
  - 验证：均通过
- [x] 5.4 更新 `2026-11-11-agent-maturity-upgrade/tasks.md` 的进度汇总，登记本变更（从 Phase 1 变更拆出，含默认值行为变更说明）；已更新（agent-maturity tasks.md 审查历史表）
  - 验证：审查历史表与进度汇总可追溯本变更，并标注 ¥1.00 默认值为行为变更
