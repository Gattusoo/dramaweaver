# Tasks

> 三阶段：P1-3a（IR/可见性/持久化，advisory）→ P1-3b（显式 Plan Mode/审批/ASK_USER）→ P1-3c（硬绑定/预算/恢复）。每阶段独立回归；未完成项保持 `[ ]`。

## P1-3a：PlanIR 基础（advisory，无执行约束）

### 1. 模型与迁移

- [ ] 1.1 新增 `plan_ir.py`：`PlanStep`、`PlanIR`、`PlanProgress`、`PlanValidationError`；`tool` 允许 `None`（人工/分析步骤）
- [ ] 1.2 `plan_hash` canonical 序列化：覆盖 goal/steps(id/title/tool/args/target/depends_on/acceptance/risk/reversible)/total_budget/schema_version；排除 status/note/时间戳
- [ ] 1.3 `Plan` 增加 `ir`、`progress`（游标/恢复动作/最近错误）、`plan_hash`、`current_revision_no`；`PlanRevision` 增加 `ir`、`revision_no`、`plan_hash`（`revision` 保留为步骤快照）；`AssistantSession` 增加 `plan_mode`（off/plan/execute）
- [ ] 1.4 迁移：新字段可空/有默认；`PlanRevision.revision_no` 按 `(plan, created_at, id)` 回填；旧 `Plan` 无 IR 按 advisory 降级，不启用硬约束
- [ ] 1.5 序列化/反序列化：未知 schema_version 拒绝；缺字段给出结构化错误
- [ ] 1.6 `ENABLE_PLAN_IR` 设置（默认 false）；关闭时现有行为逐字节不变

### 2. 校验器

- [ ] 2.1 步骤数 1..8、id 唯一、goal/acceptance 非空
- [ ] 2.2 DAG 无环 + 依赖存在性 + 不在自身之后 + 拓扑可执行
- [ ] 2.3 工具白名单：`tool` 非空必须在 manifest；人工步骤不得绑定工具；无 manifest 的注册表工具拒绝
- [ ] 2.4 风险/可逆性取 manifest，计划只能更严；`critical`/不可逆步骤标记需审批
- [ ] 2.5 预算：单步 ≤ 总预算 ≤ `budget_of(session)` 有效值；`tokens` 无真实计数源则从 PlanStep 去掉
- [ ] 2.6 参数敏感键检测；只落 args_hash/args_summary
- [ ] 2.7 单测：每类非法计划返回对应 code/step_id，且不产生部分写入

### 3. 生成与可见性

- [ ] 3.1 `PlanningEngine` 产出 `PlanIR`；LLM 失败回退启发式；自动规划保持 advisory
- [ ] 3.2 `system_prompt` 注入当前计划段：plan_id/revision_no/plan_hash、步骤 id/标题/工具/依赖/验收；**不注入易变 status**；定界符 + 条数/字符上限
- [ ] 3.3 新增 `get_plan` 只读工具；`update_plan` 只更新状态/notes，语义变更返回 `plan_semantic_change_requires_revision`；`_normalize_steps` 上限统一 8，接受 `title`/`description`
- [ ] 3.4 语义变更才创建 `PlanRevision` 并 bump `current_revision_no`；进度更新不 bump
- [ ] 3.5 `Plan.steps` 作为进度投影；`Plan.ir` 为语义权威；`Plan.progress` 存游标/恢复动作；三者通过 revision_no 关联
- [ ] 3.6 ToT 候选先校验再评分；Reflection 只生成 `PlanRevision`
- [ ] 3.7 `_planning_bootstrap` 移到 `system_prompt` 之前（协作决策之后），保证自动规划同轮可见；轮次中不重建 prompt；补同轮可见测试

### 4. Journal 与 API

- [ ] 4.1 新事件 `plan_created/plan_revised/plan_step_started/plan_step_completed/plan_step_failed`；payload 白名单不含敏感参数
- [ ] 4.2 snapshot 折叠 plan_id/revision_no/plan_hash/mode/statuses/current_step_id；DB 权威、事件可重建
- [ ] 4.3 扩展 `GET /api/assistant/sessions/{id}/plan/` 返回 ir/progress/revision_no/plan_hash/mode；run 作用域只读别名
- [ ] 4.4 `docs/API.md` 补计划字段/状态/错误码
- [ ] 4.5 单测：崩溃后从 journal 重建计划游标；重复恢复不重放步骤

### 5. P1-3a 回归

- [ ] 5.1 `test_plan_ir.py` 覆盖 hash/validator/可见性/revision
- [ ] 5.2 现有 planning/ToT/Reflection 测试全绿；`ENABLE_PLAN_IR=False` 行为不变
- [ ] 5.3 全量 `apps.creation` 回归

## P1-3b：显式 Plan Mode 与审批

### 6. 模式与工具面

- [ ] 6.1 `AssistantSession.plan_mode` 状态机（off/plan/execute）；进入/退出 API 与 `plan_mode_changed` 事件
- [ ] 6.2 Plan Mode 工具面：只读 + `ask_user`/`get_plan`/`submit_plan`；写入/生成/审核返回 `plan_mode_readonly`；`plan` 阶段不要求 `plan_step_id`
- [ ] 6.3 `submit_plan` 工具：校验后创建/更新 Plan + revision，设置 `ctx.plan_submitted`；runner 返回 `waiting_plan_approval`（不返回 `control`）；空/非法计划拒绝并给 step_id；必须独占 tool_use 批次
- [ ] 6.4 模式切换写 DB 立即生效（当前轮已暂停）；journal/snapshot 覆盖崩溃；计划完成/放弃/取消回到 off；不需要 `plan_mode_pending`
- [ ] 6.5 无交互通道 fail-closed：`plan_mode_unavailable`，不进入/不执行
- [ ] 6.6 单测：只读工具面、非法提交、模式切换崩溃恢复
- [ ] 6.7 新增 `planning` 类别并登记 `get_plan/update_plan/submit_plan`；新增 `tool_specs_for_mode`；`missing_manifests()` 为空

### 7. 计划审批

- [ ] 7.1 新增 `AssistantPlanApproval`（独立表，不复用 P1-1 `AssistantApproval`）；字段含 plan/revision_no/plan_hash/payer/policy_fingerprint/status/expires_at/effective_at
- [ ] 7.2 部分唯一约束：同一 `(plan, revision_no)` 至多一个 PENDING；迁移
- [ ] 7.3 审批创建：`submit_plan` 后；仅精确 `approved` 同意，reject 必须带原因
- [ ] 7.4 revision 变化/参数变化/payer 变化/policy 变化使旧审批 CAS `CANCELLED`；返回 `plan_revision_changed`
- [ ] 7.5 API：`GET .../plan/approval/`、`POST .../plan/approve/`、`POST .../plan/reject/`；run 只读别名；payer/管理员权限
- [ ] 7.6 计划审批不消费于单次工具尝试；P1-1 逐动作审批仍独立生效
- [ ] 7.7 单测：精确 Approve、拒绝、重复、过期、revision 变化、payer 不一致
- [ ] 7.8 `TaskStatus.WAITING_PLAN_APPROVAL`；`_finish`/`is_terminal`/`resume_run`/views 接入；普通消息 409 `plan_approval_pending`
- [ ] 7.9 拒绝后恢复同一 run 的 plan 模式，把 `plan_rejected` 作为 `submit_plan` tool_result；过期/取消回 off + plan ABANDONED；审批通过写 `plan_mode=execute` 并重查 hash/payer/policy/budget

### 8. ASK_USER

- [ ] 8.1 `TaskStatus.WAITING_INPUT`；`active_task` 排除、`waiting_task` 包含；等待态普通消息 409 `input_pending`；cancel 取消
- [ ] 8.2 新增 `AssistantInputRequest`（run/session/play/tool_use_id/questions/status/answers/requested_by/answered_by/expires_at），唯一 `(run, tool_use_id)`；迁移
- [ ] 8.3 升级现有 `ask_user`（不新增 `request_user_input`）：问题结构保持 `id/prompt/type/options/required`，可选 `header`；不引入 `secret`；必须独占 tool_use 批次；子代理不可提问
- [ ] 8.4 非交互/无人值守：`input_unavailable`，不创建 pending；超时/取消/错误分别有语义
- [ ] 8.5 API：`GET /api/assistant/inputs/?status=pending`、`POST /api/assistant/inputs/{id}/answer/`；回答幂等并从原 tool_use 批次恢复同一 run；flag 关闭保持旧行为
- [ ] 8.6 事件 `input_required/input_answered/input_expired`；`input_required` 带 question id/header，`input_answered` 只带 answers_hash/question id；snapshot 折叠 pending question 元数据
- [ ] 8.7 单测：跨重启恢复、重复回答、过期、无通道、同批拒绝、flag 关闭回归
- [ ] 8.8 `_finish`/`is_terminal`/`resume_run`/`run_assistant_turn` 接入 `WAITING_INPUT`；等待态不跑 turn_end eval/learn、不发 done

### 9. P1-3b 回归

- [ ] 9.1 审批/输入测试全绿；P1-1 现有审批语义不变
- [ ] 9.2 文档：模式、审批、输入端点与错误码

## P1-3c：执行约束与恢复

### 10. 步骤绑定

- [ ] 10.1 `execute` 模式工具 input 增加可选 `plan_step_id`；副作用工具必填；runner/executor 在 schema 校验/args_hash/policy/执行/恢复前统一剥离，不传给工具
- [ ] 10.2 校验：step 存在、依赖完成、为当前可执行步骤、工具与步骤声明匹配；分别返回 `plan_step_unknown/plan_dependency_unmet/plan_tool_mismatch/plan_step_required`；`plan` 模式不接受绑定
- [ ] 10.3 步骤完成只由成功且匹配 `plan_step_id` 的副作用工具结果驱动；失败不推进；只读工具可选绑定；人工步骤只能 `update_plan`
- [ ] 10.4 `execute` 禁用按工具名推断；advisory 模式保留现有启发式且不产生 `plan_violation`；`plan_tracking_enabled()` 与 `ENABLE_PLANNING` 解耦，`ENABLE_PLANNING=False` 的 Plan Mode 仍推进
- [ ] 10.5 单测：缺失/未知/依赖未满足/工具不匹配/成功后完成/plan 模式不绑定/`ENABLE_PLANNING=False`

### 11. 预算与风险

- [ ] 11.1 预算取 `budget_of(session)`；步骤预算是子限额；会话/轮次上限仍是最终约束
- [ ] 11.2 `tokens` 仅在真实计数源存在时保留；否则从 PlanStep/校验中移除
- [ ] 11.3 风险/effect/reversible 取 manifest；未知工具拒绝；计划不能降级；critical/不可逆需审批
- [ ] 11.4 执行前重查 policy/payer/预算/权限；超限停止且不产生额外费用
- [ ] 11.5 单测：预算边界、风险降级、未知工具、policy 变化

### 12. 恢复动作

- [ ] 12.1 恢复动作四选一持久化到 `Plan.progress.recovery_action`：`RETRY_UNCHANGED/ADJUST_AND_RETRY/ASK_USER/STOP`；禁止跳过失败步骤
- [ ] 12.2 `RETRY_UNCHANGED` 仅幂等工具；每步重试上限 + attempts 计数
- [ ] 12.3 `ADJUST_AND_RETRY` 生成新 revision 并使旧计划审批失效（重新审批）
- [ ] 12.4 `ASK_USER` 转现有 `ask_user`；无通道 `STOP`
- [ ] 12.5 `STOP` 保留现场；cancel 清理 waiting 状态；STOP 后回 off
- [ ] 12.6 计划停滞沿用 `AGENT_PLAN_STALL_TURNS`；Plan Mode 先 `ask_user`，无通道 STOP，不静默放弃
- [ ] 12.7 单测：四动作、重试上限、停滞、崩溃窗口、ADJUST 后重新审批

### 13. 集成

- [ ] 13.1 ToT/Reflection 接入：候选先校验、Reflection 只产出 revision
- [ ] 13.2 多 Agent 候选计划先过 validator
- [ ] 13.3 trace 的 tool_call span 增加 `plan_id/revision_no/step_id`
- [ ] 13.4 事件 payload 白名单扩展；不落敏感参数
- [ ] 13.5 集成测试：Plan Mode 端到端（规划→审批→执行→失败恢复）

### 14. P1-3c 回归

- [ ] 14.1 全量 `apps.creation` 回归
- [ ] 14.2 审批/journal/恢复测试全绿
- [ ] 14.3 无额外模型/工具调用；无 plan 时行为不变

## 15. 文档与归档

- [ ] 15.1 `docs/API.md`：计划、模式、审批、输入端点与错误码
- [ ] 15.2 `docs/harness/` 或 trace 文档补 plan_id/revision_no/step_id
- [ ] 15.3 归档时生成主 spec（`openspec/specs/assistant/plan-ir/spec.md` 等）
- [ ] 15.4 验收清单与风险复盘
