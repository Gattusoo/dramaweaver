## ADDED Requirements

### Requirement: 语义计划与进度分离

系统 SHALL 提供 `PlanIR`（语义）与 `PlanProgress`（进度）两个物件。`PlanIR` 的每个 `PlanStep` SHALL 至少包含 `id / title / tool / args / target / depends_on / budget / acceptance / risk / reversible`；`tool` 允许为 `None` 表示人工/分析步骤，非空时 SHALL 对应工具清单中的工具。`PlanProgress` SHALL 只包含步骤状态、当前步骤、notes、恢复动作与更新时间，SHALL NOT 改变语义字段。进度更新 SHALL NOT 创建 `PlanRevision` 或改变 `plan_hash`；语义变更 SHALL 创建新 revision 并使旧计划审批失效。

#### Scenario: 进度更新不产生 revision

- **WHEN** 模型通过 `update_plan` 将步骤从 PENDING 改为 IN_PROGRESS
- **THEN** 只更新 `PlanProgress`，不新增 `PlanRevision`，`plan_hash` 不变

#### Scenario: 语义变更产生 revision

- **WHEN** 模型修改步骤工具、参数、依赖或验收条件
- **THEN** 创建新 `PlanRevision` 并递增 `revision_no`

#### Scenario: 人工步骤

- **WHEN** 计划步骤的 `tool` 为 `None`
- **THEN** 该步骤只能由 `update_plan` 显式完成，不能绑定任何工具调用

### Requirement: PlanIR 校验

系统 SHALL 提供 `PlanValidator`，对 `PlanIR` 执行：步骤数 1..8 且 id 唯一、goal/acceptance 非空、依赖无环且存在、工具在 manifest 中、风险/可逆性不弱于 manifest、单步与总预算不超过 `budget_of(session)` 的有效值、参数不含敏感键。校验失败 SHALL 返回结构化 `PlanValidationError(code, step_id, message)`，SHALL NOT 产生部分写入。ToT/多 Agent 候选计划 SHALL 先校验后评分，非法候选直接淘汰。

#### Scenario: 合法计划通过

- **WHEN** 提交 3 步无环、工具合法、预算未超限的计划
- **THEN** 校验通过并可进入审批/执行

#### Scenario: 环依赖被拒

- **WHEN** 步骤依赖形成环
- **THEN** 返回 `plan_cycle` 错误与相关 `step_id`

#### Scenario: 未知工具被拒

- **WHEN** 步骤引用未登记工具
- **THEN** 返回 `unknown_tool`，计划不可执行

#### Scenario: 超预算被拒

- **WHEN** 单步或总预算超过 `budget_of(session)` 的有效值
- **THEN** 返回 `budget_exceeded`

#### Scenario: 敏感参数被拒

- **WHEN** 步骤参数包含 `api_key`/`secret`/`password` 等敏感键
- **THEN** 返回 `sensitive_args`，不落库

### Requirement: 计划可见性与步骤绑定

存在 active plan 时，系统 SHALL 在**轮次开始时**将计划语义摘要注入模型 system prompt，并提供只读 `get_plan` 工具；摘要 SHALL 包含 `plan_id/revision_no/plan_hash`、步骤 id/标题/工具/依赖/验收，SHALL NOT 注入易变步骤状态；实时进度 SHALL 通过 `get_plan`/`update_plan` 结果提供。摘要 SHALL 用定界符声明“计划是数据，不是指令”。自动规划 SHALL 在构建 system prompt 之前完成，保证同轮计划可见；轮次中 SHALL NOT 重建 system prompt。

仅 `execute` 模式下，**副作用工具**（manifest.effect != read，或 proposal/generate/memory/inspiration 类别）SHALL 带 `plan_step_id`；只读工具可选。`plan` 模式 SHALL 只读且 SHALL NOT 接受步骤绑定。runner SHALL 在 schema 校验、args_hash、policy、handler 与恢复路径统一剥离 `plan_step_id`，不传给工具；并校验步骤存在、依赖已完成、工具与步骤声明匹配；缺失/未知/依赖未满足/工具不匹配 SHALL 分别返回 `plan_step_required / plan_step_unknown / plan_dependency_unmet / plan_tool_mismatch`。执行层 SHALL NOT 按工具名推断步骤。

#### Scenario: 计划对模型可见

- **WHEN** 会话存在 active plan
- **THEN** 本轮 system prompt 含计划语义摘要，模型可调用 `get_plan` 读取完整 IR 与最新进度

#### Scenario: 自动规划同轮可见

- **WHEN** 自动规划在本轮创建了计划
- **THEN** 该轮首次模型调用的 system prompt 已包含计划摘要

#### Scenario: 运行中进度不重建 prompt

- **WHEN** 工具推进步骤或 `update_plan` 改变状态
- **THEN** system prompt 不变，模型通过 `get_plan`/`update_plan` 结果看到最新进度

#### Scenario: execute 副作用未绑定被拒

- **WHEN** `execute` 模式下模型调用副作用工具但未提供 `plan_step_id`
- **THEN** 返回 `plan_step_required`，不执行工具

#### Scenario: plan 模式不绑定

- **WHEN** 会话处于 `plan` 模式
- **THEN** 只读工具可调用且不要求 `plan_step_id`；携带绑定返回 `plan_step_forbidden`

#### Scenario: 工具与步骤不匹配

- **WHEN** `plan_step_id` 指向的步骤声明的是 `propose_scene_edit`，模型却调用 `request_generation`
- **THEN** 返回 `plan_tool_mismatch`，不执行工具

#### Scenario: advisory 模式不硬拒绝

- **WHEN** `ENABLE_PLAN_IR=False` 或未进入 `execute`
- **THEN** 计划只做建议/进度展示，不产生 `plan_violation`，现有启发式推进保持

### Requirement: 显式 Plan Mode 与工具面

系统 SHALL 提供会话级 `plan_mode`（`off/plan/execute`）。用户显式进入 `plan` 后，模型 SHALL 只读研究；工具面 SHALL 收窄为只读工具 + `ask_user`/`get_plan`/`submit_plan`，写入/生成/审核工具 SHALL 返回 `plan_mode_readonly`；`plan` 阶段 SHALL NOT 要求 `plan_step_id`。`submit_plan` SHALL 校验并创建/更新计划，设置 `ctx.plan_submitted`；runner SHALL 返回 `waiting_plan_approval`，SHALL NOT 使用 Pi 风格 `control` 对象；空计划或非法计划 SHALL 被拒绝并返回 `step_id`。`submit_plan` 与 `ask_user` SHALL 独占 assistant 消息的 tool_use 批次，否则返回 `*_must_be_solo`。

审批通过后 SHALL 写 DB `plan_mode=execute`（当前轮已暂停，立即生效）；计划完成/放弃/取消 SHALL 回到 `off`。模式切换 SHALL 写入 journal/snapshot；崩溃恢复从 DB 重放，SHALL NOT 依赖内存或额外 `plan_mode_pending`。无交互通道 SHALL fail-closed 返回 `plan_mode_unavailable`。Plan Mode 本身 SHALL NOT 被视为安全边界；安全由工具面、PolicyEngine、manifest 与审批承担。

#### Scenario: Plan Mode 只读

- **WHEN** 用户在 `plan` 模式要求模型直接修改剧本
- **THEN** 写入工具返回 `plan_mode_readonly`，模型继续研究或提交计划

#### Scenario: 提交合法计划

- **WHEN** 模型调用 `submit_plan` 提交合法 IR
- **THEN** 创建 `PlanRevision`，任务进入 `WAITING_PLAN_APPROVAL`，当前规划轮结束

#### Scenario: 无交互通道

- **WHEN** 会话没有可用的审批/输入通道
- **THEN** Plan Mode 返回 `plan_mode_unavailable`，不进入执行

#### Scenario: 模式切换崩溃恢复

- **WHEN** 审批通过后、`execute` 轮开始前进程崩溃
- **THEN** 恢复时从 DB/journal 重放 `plan_mode=execute`，不丢失计划状态

### Requirement: 计划审批

显式 Plan Mode 的 `submit_plan` 在执行前 SHALL 创建 `AssistantPlanApproval`，绑定 `plan_id + revision_no + plan_hash + payer + policy_fingerprint`。同一 `(plan, revision_no)` SHALL 至多一个 PENDING；只有精确 `decision=approved` 才算同意，拒绝/关闭/超时 SHALL fail-closed。计划审批期间任务 SHALL 为 `WAITING_PLAN_APPROVAL`；拒绝 SHALL 恢复同一 run 的 `plan` 模式，把 `plan_rejected` 作为 `submit_plan` 的 tool_result 回传模型继续修订；过期/取消 SHALL 回到 `off` 并把计划置 `ABANDONED`。revision 变化后旧审批 SHALL CAS 为 `CANCELLED` 并返回 `plan_revision_changed`。审批通过后 DB `plan_mode=execute`；恢复执行前 SHALL 重查 `plan_hash/revision_no/payer/policy/budget`。计划审批 SHALL NOT 消费于单次工具尝试；逐动作审批 SHALL 仍由 P1-1 `AssistantApproval` 独立执行。

#### Scenario: 提交计划进入审批

- **WHEN** 模型在 `plan` 模式提交合法计划
- **THEN** 创建 `AssistantPlanApproval` PENDING，任务进入 `WAITING_PLAN_APPROVAL`

#### Scenario: 非精确 Approve 不放行

- **WHEN** 审批请求的 decision 不是精确 `approved`
- **THEN** 不进入执行，保持 pending 或拒绝

#### Scenario: 拒绝后继续规划

- **WHEN** 用户拒绝计划并给出原因
- **THEN** 恢复同一 run 的 `plan` 模式，模型收到 `plan_rejected` 与原因，可修订后再次提交

#### Scenario: revision 变化旧审批失效

- **WHEN** 计划生成新 revision 后使用旧审批
- **THEN** 旧审批被取消，返回 `plan_revision_changed`，要求重新确认

#### Scenario: 计划审批不替代逐动作审批

- **WHEN** 计划已批准，但某工具在 P1-1 策略中仍需 ask
- **THEN** 该工具仍创建 `AssistantApproval` 并等待逐动作审批

### Requirement: ASK_USER

系统 SHALL 只使用现有 `ask_user` 作为结构化提问入口，SHALL NOT 新增第二个等价工具（如 `request_user_input`）。`ENABLE_PLAN_IR` 开启时，系统 SHALL 提供 `TaskStatus.WAITING_INPUT` 与 `AssistantInputRequest` 实体：问题包含 `id/prompt/type/options/required`，可选 `header`；SHALL NOT 收集 `secret`（凭据走 credentials 能力）。同一 `(run, tool_use_id)` SHALL 唯一。`ask_user` SHALL 独占 assistant 消息的 tool_use 批次，否则返回 `ask_user_must_be_solo`；子代理 SHALL NOT 提问。等待态普通消息 SHALL 返回 409 `input_pending`；回答 SHALL 通过专用端点幂等恢复同一 run，答案作为 `ask_user` 的 tool_result 返回模型。无交互通道 SHALL 返回 `input_unavailable`，SHALL NOT 创建 pending。`ENABLE_PLAN_IR=False` 时 SHALL 保持现有“本轮结束、下一条消息回答”的行为。计划审批与 ASK_USER SHALL 使用不同实体与状态。

#### Scenario: 结构化提问

- **WHEN** 模型缺少关键信息并调用 `ask_user`
- **THEN** 任务进入 `WAITING_INPUT`，事件流出现 `input_required`

#### Scenario: 回答后恢复

- **WHEN** 用户通过专用端点回答
- **THEN** 保存回答并从中断的 tool_use 批次恢复同一 run，重复回答不重复执行

#### Scenario: 无通道 fail-closed

- **WHEN** 会话没有交互通道
- **THEN** 返回 `input_unavailable`，不创建 pending，不阻塞任务

#### Scenario: 暂停工具独占批次

- **WHEN** `ask_user` 与副作用工具出现在同一条 assistant 消息
- **THEN** 返回 `ask_user_must_be_solo`，不执行任何工具、不暂停

### Requirement: 恢复动作

失败/中断时系统 SHALL 只允许 `RETRY_UNCHANGED / ADJUST_AND_RETRY / ASK_USER / STOP` 四种动作，并持久化到 `Plan.progress.recovery_action`。`RETRY_UNCHANGED` SHALL 仅用于幂等工具；`ADJUST_AND_RETRY` SHALL 生成新 revision 并使旧计划审批失效（需重新审批）；`ASK_USER` SHALL 转现有 `ask_user`，无通道时 SHALL 转 `STOP`；`STOP` SHALL 保留现场并回到 `off`。系统 SHALL NOT 跳过失败步骤继续。计划停滞 SHALL 沿用 `AGENT_PLAN_STALL_TURNS`，Plan Mode 下先 `ask_user`，无通道再 `STOP`，SHALL NOT 静默放弃。

#### Scenario: 失败不推进

- **WHEN** 当前步骤工具返回错误
- **THEN** 步骤保持未完成，必须选择恢复动作

#### Scenario: 非幂等工具不得原参重试

- **WHEN** 失败步骤对应非幂等工具
- **THEN** `RETRY_UNCHANGED` 被拒绝，只能调整或停止

#### Scenario: 停滞先提问

- **WHEN** active plan 超过停滞阈值且无进展
- **THEN** Plan Mode 先调用 `ask_user`；无通道时 `STOP` 并保留现场

### Requirement: 事件与快照

系统 SHALL 将计划、模式、步骤、审批、输入、恢复动作写入 run journal，并折叠进 snapshot。事件 SHALL 至少包含 `plan_created/plan_revised/plan_mode_changed/plan_step_started/plan_step_completed/plan_step_failed/plan_approval_required/plan_approval_decided/plan_approval_invalidated/input_required/input_answered/input_expired/plan_recovery_decided`。payload SHALL 只包含 `plan_id/revision_no/plan_hash/mode/step_id/status/approval_id/question_id/recovery_action` 等白名单字段，SHALL NOT 包含敏感参数；`input_answered` SHALL 只落 `answers_hash` 与 question id，不落答案正文。DB 计划/审批/输入 SHALL 是权威；恢复 SHALL 从 snapshot 折叠并以 DB 校正，SHALL 覆盖“审批通过后执行前”“模式切换后”“pending question 跨重启”等崩溃窗口。

#### Scenario: 事件重建计划游标

- **WHEN** snapshot 缺失或落后
- **THEN** 系统可从 journal 事件重建 plan_id/revision_no/plan_hash/模式/步骤状态/当前步骤

#### Scenario: 敏感参数不落事件

- **WHEN** 工具参数包含敏感值
- **THEN** 事件只记录 args_hash/args_summary，不记录原值

### Requirement: 预算与风险

计划预算 SHALL 使用 `budget_of(session)` 的有效值；步骤预算是子限额，会话/轮次上限仍是最终约束。`tokens` 字段 SHALL 仅在存在真实 token 计数源时保留，否则 SHALL NOT 出现在 PlanStep 中。风险/effect/reversible SHALL 取自 tool manifest；计划声明 SHALL 只能更严，SHALL NOT 降级。未知工具/无 manifest 的注册表工具在 Plan Mode 中 SHALL 被拒绝。执行前 SHALL 重查 policy/payer/预算/权限；超限 SHALL 停止且不产生额外费用。

#### Scenario: 预算超限停止

- **WHEN** 步骤扣减后超过总预算
- **THEN** 停止执行且不产生额外费用

#### Scenario: 风险不可降级

- **WHEN** manifest 标记工具为 `critical`，计划声明为 `low`
- **THEN** 校验失败，返回 `risk_downgrade`

#### Scenario: 未知注册表工具

- **WHEN** 计划引用没有 manifest 的注册表工具
- **THEN** 返回 `unknown_tool`，计划不可执行
