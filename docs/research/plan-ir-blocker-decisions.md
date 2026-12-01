# P1-3 阻塞项决策：开源 harness 调研与短剧 agent 方案

> 范围：只解决 P1-3 审阅中 B1–B8 八个阻塞项，不直接改 P1-3 文件、不进入实施。
> 方法：本地 harness 经验（HX-007/008/009/010/011、D-009/D-010）+ 开源产品源码/官方文档；
> 只提炼机制，不照搬产品形态。短剧 agent 的约束是：Django 单体、local SQLite、单 worker、
> 无 sandbox、内容写入走提案、生成/审核有真实费用、P1-1/P1-2 已落地。

## 0. 结论摘要

| 阻塞项 | 决策 | 一句话理由 |
|---|---|---|
| B1 问题工具重复 | 只保留 `ask_user` 一个模型可见工具；在 `ENABLE_PLAN_IR` 下把它升级为持久化 `AssistantInputRequest`，不新增 `request_user_input` | 所有调研的 harness 都只有一个提问入口；重复工具会让模型、manifest、恢复路径三处分叉 |
| B2 计划可见性时序 | 计划在**轮次开始时**进入 system prompt；自动规划必须在构建 prompt 之前完成；轮次中不重建 system prompt；实时进度用 `get_plan`/工具结果 | Codex/Gemini/DSH/Pi 都把计划作为会话产物，而不是运行中改写系统提示 |
| B3 Plan Mode 与 step 绑定矛盾 | 只有 `execute` 模式的**副作用工具**强制 `plan_step_id`；`plan` 模式只读且不绑定；只读调用在 execute 下可选绑定 | Plan Mode 是协作姿态，不是执行计划；调研中没有 harness 对每次调用做硬绑定 |
| B4 新工具未进 manifest | 新增 `planning` 类别，登记 `get_plan/update_plan/submit_plan`；新增按模式过滤 `tool_specs_for_mode`；未知工具 fail-closed | 当前 manifest 是策略/风险/工具面的唯一契约，漏登记会直接 `unknown_tool` |
| B5 计划推进被 `ENABLE_PLANNING` 绑死 | 拆出 `plan_tracking_enabled()`：自动规划仍看 `ENABLE_PLANNING`，显式 Plan Mode 看 `plan_mode`/`ENABLE_PLAN_IR` | Plan Mode 下 `ENABLE_PLANNING=False` 时计划永远不推进，是确定性缺陷 |
| B6 WAITING_INPUT/计划审批未接生命周期 | 新增 `WAITING_INPUT`、`WAITING_PLAN_APPROVAL`；统一 pause/resume 分派；`_finish`、`is_terminal`、`resume_run`、views、过期清扫全部接入 | 只建表不接生命周期，会重演 P1-1 之前的“等待态被当成成功/可重派” |
| B7 progress/recovery 无存储 | `Plan.ir` 语义权威；`Plan.steps` 进度投影；`Plan.progress` 存游标/恢复动作；`PlanRevision` 增加 `ir/revision_no/plan_hash`，`revision` 保留步骤快照 | 语义 revision 与执行进度混在一张 JSON 里，无法审计、无法安全恢复 |
| B8 `submit_plan` 终止机制不兼容 | 用 `ToolContext.plan_submitted` + runner outcome `waiting_plan_approval`，不引入 Pi 的 `control:{terminate:true}`；`submit_plan` 与 `ask_user` 都要求独占批次；步骤上限统一为 8 | 当前 runner 只认自己的 outcome；照搬 control 对象会多一套无人消费的协议 |

## 1. 调研证据

### 1.1 本地经验（已沉淀，直接适用）

- **HX-007 策略与审批分离**：`PolicyEngine` 只决定 allow/ask/deny；审批表只绑定一次调用；
  审批不替代策略，策略也不替代审批。
- **HX-008 精确参数绑定**：审批绑定 `tool_use_id + args_hash + policy_fingerprint + payer`；
  参数/策略/付款方变化旧审批失效。
- **HX-009 journal 是事实源**：DB 是业务权威，journal 是可重放审计；恢复不是第二执行器。
- **HX-010 恢复/幂等/fencing**：不确定副作用不自动重放；恢复只做校验 + 重派；
  `RETRY_UNCHANGED` 只能用于幂等工具。
- **HX-011 计划 IR**：计划是数据，不是提示词；语义计划与执行进度分离；步骤必须有稳定 ID。
- **D-009**：RunSpec 冻结在 `AssistantRun`，恢复用同一契约比较；prompt hash 属上下文层。
- **D-010**：journal/recovery 边界；P1-1/P1-3 只补快照，不另建执行器。

### 1.2 开源产品事实

| 产品 | 提问/用户输入 | 计划可见性 | Plan Mode 结束 | 进度模型 | 执行调用绑定步骤？ |
|---|---|---|---|---|---|
| Claude Code / Agent SDK | `AskUserQuestion`，`canUseTool` 回调；长等待用 `defer` 持久化会话 | 计划在 plan mode 的会话/审批中呈现 | 用户批准/退出 plan mode | Todo/Task 工具，逐项状态；模型可读回 | 否，todo 是软跟踪 |
| Codex | `request_user_input`；Plan 模式阻塞，其他模式非阻塞；`call_id + turn` 绑定，答案作为 tool output 返回 | `<proposed_plan>` 作为响应块给客户端渲染 | 只能由显式 developer message 结束；`update_plan` 不进出 Plan Mode | `update_plan` 独立工具 | 否，源码未规定执行调用绑定 |
| Gemini CLI | `ask_user`（调研项） | 计划是 plans 目录下的 Markdown 文件；模型写、用户可编辑 | `exit_plan_mode(plan_path)`，批准后自动退出并开始实现；拒绝留在 Plan Mode 并回传反馈 | 计划文件 + 执行模式 | 否，文档未描述逐调用绑定 |
| Pi | `questionnaire` 扩展 | Plan Mode 下计划文本在会话；durable 示例用 `PlanDoc` | 用户选择 Execute；`submit_plan` 返回 `control:{terminate:true}` | `[DONE:n]` 软进度；`/todos` 展示 | 否，编号步骤软推进 |
| DSH | `ask_user`（question/decision card） | 计划留在会话消息/tool 参数；`exit_plan_mode` 的 `plan` 字段 | `exit_plan_mode` 单选用例，只有精确 `Approve` 同意；拒绝回传反馈并留在 plan | `todo_write` 全量快照、无 ID、事件溯源、下一轮清除 | 否，todo 是 UI/日志状态 |
| Hermes | 无引擎级提问 | `/plan` 仅提示词，计划写 `.hermes/plans/*.md`；执行另起一轮 | 无模式状态机 | 无结构化进度 | 否 |
| OpenAI Agents SDK | 工具审批 `needs_approval` / `interruptions`；无独立问题对象 | 不涉及 | 不涉及 | 不涉及 | 不涉及；审批按 `call_id` |
| LangGraph | `interrupt()` + checkpointer | 不涉及 | 不涉及 | 图状态 | 不涉及；恢复会重跑节点，要求副作用幂等 |

### 1.3 跨产品结论

1. **提问入口唯一**：Claude `AskUserQuestion`、Codex `request_user_input`、Gemini `ask_user`、
   DSH `ask_user`、Pi `questionnaire`，每个 harness 只有一个模型可见入口。没有产品同时暴露
   `ask_user` 和 `request_user_input` 两套等价工具。
2. **计划是会话产物，不是运行中可变 system prompt**：Codex 把计划作为响应块；Gemini 用计划文件；
   DSH 把计划留在消息/tool 参数；Pi 用 `PlanDoc`/transcript。没有证据支持在工具循环中途重建
   system prompt。
3. **Plan Mode 是协作姿态，不是安全边界**：DSH 明确“mode deliberately enforces NOTHING”，
   安全由 sandbox/审批/文件策略承担；Pi 用只读工具面 + 命令 allowlist；Codex/Claude 用权限模式。
   本项目没有 sandbox，因此更不能把 Plan Mode 当安全边界。
4. **没有 harness 对每次执行调用硬绑定计划步骤**：Codex 未规定；Gemini 未描述；DSH todo 无 ID；
   Pi 用 `[DONE:n]` 软标记；Claude todo 是软跟踪。**硬绑定是本项目为短剧副作用/付费动作增加的
   项目特定约束，不能声称是行业通行做法，必须只用在必要位置。**
5. **持久暂停 = DB/checkpoint + 精确 ID + 恢复入口**：Claude `defer` 持久化会话；
   Codex `prompt_user` 以 `call_id/turn` 等待，答案作为 tool output；OpenAI `RunState` 可序列化；
   LangGraph checkpointer + `Command(resume=...)`。共同点是“等待不占进程，恢复靠持久状态”。
6. **进度是快照/事件，不是语义计划的替代品**：DSH `todo_write` 全量快照 + 事件；
   Claude TaskUpdate 逐项状态；Codex `update_plan`。语义计划（要做什么）与进度（做到哪）分开。
7. **终止由宿主决定**：Pi 的 `control:{terminate:true}` 是 Pi 宿主协议；Codex 用显式 developer
   message 结束 Plan Mode；Gemini 用 `exit_plan_mode` 审批；DSH 用决策卡。共同点是宿主/状态机
   决定是否结束，不是工具随意返回一个对象。
8. **恢复不是第二执行器**：OpenAI 明确审批“不保证 exactly-once”，外部副作用要幂等/对账；
   LangGraph 恢复会重跑节点，要求 interrupt 前副作用幂等；这与 HX-010/D-010 一致。

## 2. 八项决策

### D1（B1）：`ask_user` 单入口 + 持久化输入请求

**决策**

- 模型可见工具只保留 `ask_user`；删除 P1-3b 的 `request_user_input` 工具设计。
- `ask_user` 现有 schema 保持兼容：`questions[{id,prompt,type,options,required}]`；
  可选增加 `header`（短标签），不引入 `secret`。凭据走 credentials 能力，不通过聊天提问收集。
- `ENABLE_PLAN_IR=False`：保持现状（`ctx.questions` → `awaiting_user` → 本轮 SUCCESS）。
- `ENABLE_PLAN_IR=True`：`ask_user` 仍由同一个 handler 校验，但 runner 在工具批次结束后创建
  `AssistantInputRequest`（PENDING），任务进入 `WAITING_INPUT`，不写 `ask_user` 的 tool_result；
  用户回答后从原 tool_use 批次恢复，答案作为 `ask_user` 的 tool_result 返回模型，同一轮继续。
- `ask_user` 必须独占 assistant 消息的 tool_use 批次；与其他工具同批时返回
  `ask_user_must_be_solo`，不暂停、不执行其他工具。`submit_plan` 同理。
- 子代理不可提问（Claude 的 `AskUserQuestion` 也不在子代理可用）；多 Agent 角色工具面继续排除。

**理由**

- 当前 prompt、manifest、测试、事件都围绕 `ask_user`；新增第二工具会让模型选择不稳定，
  也会让恢复逻辑出现两条等价路径。
- 现有 `ask_user` 的“本轮结束、下一条普通消息回答”没有持久实体，崩溃后无法知道在等什么；
  升级为同一 run 的暂停/恢复，才符合 Codex/Claude 的 tool-output 语义。
- 不引入 `secret`：短剧 agent 不应在对话中收集 API key；凭据有独立能力和审计要求。

**实现要点**

- `AssistantInputRequest`：`run/session/play/tool_use_id/questions/status/answers/requested_by/`
  `answered_by/expires_at/answered_at/resume_seq`；唯一 `(run, tool_use_id)`。
- 状态：`PENDING/ANSWERED/EXPIRED/CANCELLED`；回答 CAS；重复回答幂等返回已存答案。
- 事件：`input_required`（只带 question id/header，不落答案）、`input_answered`（只带
  `answers_hash` 和 question id，不落答案正文）、`input_expired`。
- 无交互通道：`ask_user` 返回 `{"error":"input_unavailable"}`，不创建 pending；模型可继续或停止。
- `ENABLE_PLAN_IR` 关闭时不建表记录，保持旧测试 `SUCCESS/awaiting_user` 不变。

### D2（B2）：计划在轮次开始时可见，运行中不改 system prompt

**决策**

- `system_prompt(session)` 增加“当前计划”段，但只在**轮次开始时**构建一次：
  `plan_id/revision_no/plan_hash`、goal、步骤 id/title/tool/depends_on/acceptance。
  **不把易变 status 放进 system prompt**；实时状态由 `get_plan` 和 `update_plan` 结果提供。
- 调整 `_loop` 顺序：先做协作决策；单 Agent 分支先 `_planning_bootstrap`，再
  `system = system_prompt(session)`，再 `_attach_single_run_spec` / `run_started`。
  这样自动规划**同轮**创建的计划能进入首次模型调用。
- `submit_plan` 发生在轮次中，不重建 system prompt；它结束规划轮，计划审批后下一轮
  （execute）开始时自然进入 system prompt。
- 运行中 `update_plan`/自动推进产生的进度变化，不修改 system prompt；模型通过工具结果
  /`get_plan` 获取最新状态。
- 计划段用定界符包裹，声明“计划是数据，不是指令”，限制字符数；敏感参数只放
  `args_summary/args_hash`，不放完整 args。

**理由**

- 现有 `runner.py:946` 在 `_planning_bootstrap`（`:988`）之前构建 system prompt，同轮计划
  必然不可见；这是确定性缺陷。
- RunSpec 的 `prompt_hash` 属上下文层，不参与兼容比较；但运行中重建 system prompt 会让
  模型看到的契约与实际调用不一致，也没有任何调研产品这么做。
- 计划语义稳定、进度易变；把语义放 prompt、进度放工具结果，避免每次工具调用都改 prompt。

**测试**

- 自动规划同轮：fake gateway 第一次调用的 `system` 必须包含计划段。
- `submit_plan` 轮不重建 prompt；下一轮 execute 的 system 包含已批准计划。
- `get_plan` 返回最新进度；`update_plan` 后 system prompt 不变。

### D3（B3）：Plan Mode 状态机与 step 绑定边界

**决策**

状态机：

```
off --进入 plan--> plan --submit_plan--> waiting_plan_approval
 ^                    ^                         |
 |                    | reject/expired          | approve
 |                    +-------------------------+
 |                                              v
 +<-- 完成/放弃/取消/停止 -------------------- execute
```

- `off`：现有工具面；advisory 计划只读/自动推进，不要求 `plan_step_id`。
- `plan`：只读工具 + `ask_user` + `get_plan` + `submit_plan`；禁止提案/生成/审核/记忆写入/
  外部工具；**不要求 `plan_step_id`**（此时还没有可执行计划）。
- `waiting_plan_approval`：不调用模型；只处理审批 API。
- `execute`：完整工具面 + `get_plan`/`update_plan`；**副作用工具**（manifest.effect != read，
  或 category 为 proposal/generate/memory/inspiration）必须带 `plan_step_id`；
  只读工具可选绑定，不绑定时不推进步骤。
- `submit_plan` 只在 `plan` 可用；`update_plan` 只在 `execute`/advisory 可用；
  `get_plan` 在 `plan`/`execute`/advisory 可用。
- 模式切换写 DB 立即生效（当前轮已暂停，不存在“运行中切模式”）；事件 `plan_mode_changed`；
  崩溃后从 DB 恢复，不需要额外的 `plan_mode_pending` 字段。

**理由**

- 提案原文“Plan Mode 下每次工具调用都要 `plan_step_id`”与 `plan` 研究阶段没有计划矛盾；
  这是 B3 的直接修正。
- 调研中没有硬绑定先例；短剧 agent 的付费/不可逆动作需要强约束，只读研究不需要。
- Plan Mode 不是安全边界；安全仍由工具面 + PolicyEngine/manifest/审批承担。

**错误码**

- `plan_mode_readonly`：plan 模式调用写/付费/外部工具。
- `plan_step_required`：execute 下副作用工具缺 `plan_step_id`。
- `plan_step_unknown` / `plan_dependency_unmet` / `plan_tool_mismatch` / `plan_step_not_current`。
- `plan_step_forbidden`：plan 模式携带 `plan_step_id`（应忽略或拒绝，建议拒绝以免误解）。

### D4（B4）：计划工具的 manifest 与模式工具面

**决策**

- `CATEGORIES` 增加 `"planning"`；登记：
  - `get_plan`：read，low，idempotent，reversible，`confirmation_stage=none`。
  - `update_plan`：write，low，idempotent，reversible，`confirmation_stage=none`。
  - `submit_plan`：write，medium，idempotent，reversible，`confirmation_stage=none`。
- 三个工具都进 `_MANIFESTS`，`missing_manifests()` 为空；`manifest_hash` 覆盖它们。
- 新增 `tool_specs_for_mode(mode, specs)`：
  - `plan`：`ask_user/get_plan/submit_plan` + manifest 中 `effect=="read"` 且
    `cost_hint=="none"` 的工具（排除 review/generate/external/write）。
  - `execute`：现有 profile 过滤结果 + `get_plan/update_plan`，排除 `submit_plan`。
  - `off`：现有 profile 过滤结果；`ENABLE_PLAN_IR` 下额外加 `get_plan`，advisory 跟踪时加
    `update_plan`。
- 未知工具、无 manifest 的注册表工具在 plan/execute 模式下继续 fail-closed。
- `ask_user` manifest 保持 `interaction`，不新增 `request_user_input`。

**理由**

- 当前 `ToolExecutor` 对未知工具 fail-closed；不登记 manifest 会导致新工具不可用。
- 工具面必须由 manifest 单一来源推导，不能在新工具里手写白名单；否则策略/风险/审批三处漂移。

### D5（B5）：计划跟踪与自动规划解耦

**决策**

- 新增 `plan_tracking_enabled(session)`：
  - `ENABLE_PLAN_IR=True` 或 `session.plan_mode != "off"` → True；
  - 否则回退 `ENABLE_PLANNING`（保持旧行为）。
- `advance_plan_for_tool(session, tool_name, is_error, *, plan_step_id=None, effect=None)`：
  - `execute` 且有 `plan_step_id`：只推进该步骤；成功 → COMPLETED；失败 → 记 note/attempts，
    不自动完成。
  - `off`/advisory：保留现有启发式（只读→首个可执行；写成功→当前/首个可执行完成）。
  - `plan`：不推进。
- `maybe_plan`/`maybe_tot` 仍只由 `ENABLE_PLANNING` 控制；Plan Mode 的计划来自 `submit_plan`，
  不触发自动规划。
- `system_prompt` 计划段由 `plan_tracking_enabled` 控制，不由 `ENABLE_PLANNING` 单独控制。

**理由**

- 当前 `planning.py:804` 只看 `ENABLE_PLANNING`；Plan Mode 下若用户关闭自动规划，计划永远
  不推进，硬约束失效。这是 B5 的确定性缺陷。
- 自动规划与显式 Plan Mode 是两种来源，不能共用一个开关。

### D6（B6）：暂停态统一接入 P1-2 生命周期

**决策**

- 新增 `TaskStatus.WAITING_INPUT`、`TaskStatus.WAITING_PLAN_APPROVAL`；保留
  `WAITING_APPROVAL` 专用于 P1-1 工具审批。
- 定义 `WAITING_OUTCOMES = {"waiting_approval","waiting_input","waiting_plan_approval"}`。
- `_finish`：三个等待 outcome 都不写 `run_finished`、不跑 turn_end eval/learn、释放
  `running_task`；分别映射到对应 TaskStatus。
- `run_journal.is_terminal`：三个等待态都非终态。
- `resume_run`：
  - 有 PENDING `AssistantApproval` → `waiting_approval`（现状）。
  - 有 PENDING `AssistantInputRequest` → `waiting_input`，202。
  - 有 PENDING `AssistantPlanApproval` → `waiting_plan_approval`，202。
  - 已 ANSWERED/APPROVED 且无 tool_result → 允许派发；`_loop` 走对应 resume 分支。
  - 等待态但无对应 pending/decided → `recovery_required`（状态不一致），不盲目重跑。
- `views.active_task` 排除三个等待态；`waiting_task` 查询三类实体；普通消息/compact 返回
  409 `approval_pending` / `input_pending` / `plan_approval_pending`。
- 取消：同时取消 PENDING 的 approval/input/plan approval；任务 CANCELLED；模式按需回 off。
- 过期：`expire_stale` 扩展；input 过期任务 FAILED + `input_expired`；plan approval 过期
  任务 FAILED + 模式回 off + plan ABANDONED（不把用户困在 plan）。
- 计划审批拒绝：**不直接失败**，CAS REJECTED 后恢复同一 run 的 plan 模式，把
  `{"error":"plan_rejected","reason":...}` 作为 `submit_plan` 的 tool_result 返回，模型可修订
  再提交（对齐 Gemini/DSH 的“拒绝留在 Plan Mode + 回传反馈”）。
- 计划审批通过：CAS APPROVED，写 `effective_at`，DB `plan_mode=execute`；`resume_run` 派发
  新 worker；执行前重查 `plan_hash/revision_no/payer/policy/budget`，不一致则
  `plan_revision_changed`，审批 CANCELLED，回到 plan。

**理由**

- 只建 `WAITING_INPUT` 而不接 `_finish`/`is_terminal`/`resume_run`，等待态会被当成成功或可重派，
  重演 P1-1 之前的缺陷。
- 计划审批是独立闸门，不能用 `WAITING_APPROVAL` 混用；否则 `resume_run` 会把“没有工具审批”
  误判为 `approval_missing`。
- 拒绝后继续规划比直接失败更符合用户意图，也避免计划审批成为一次性死路。

### D7（B7）：语义计划、进度投影、revision 历史三层存储

**决策**

- `Plan.ir`：JSONField，语义权威（`PlanIR`：goal/steps/total_budget/schema_version）。
- `Plan.steps`：JSONField，**进度投影**，保留现有 `id/description/depends_on/status/note`，
  供 UI/现有推进逻辑使用；`description` = IR 的 `title`（兼容旧读取）。
- `Plan.progress`：JSONField，只存执行游标/恢复动作：
  `{current_step_id, recovery_action, last_error, updated_at}`；步骤 attempts 放 `steps[i].attempts`，
  不重复存 statuses。
- `Plan.plan_hash`、`Plan.current_revision_no`。
- `PlanRevision`：
  - 保留 `revision` JSONField 作为**步骤快照**（不破坏现有读取）；
  - 新增 `ir` JSONField（语义快照，可空）、`revision_no`、`plan_hash`；
  - 语义变更才创建 revision 并 bump `current_revision_no`；进度更新不创建 revision。
- 旧数据迁移：`ir=NULL`、`plan_hash=""`、`current_revision_no=0`、`progress={}`；
  `PlanRevision.revision_no` 按 `(plan, created_at, id)` 回填；旧计划按 advisory 降级，
  不启用硬约束。
- 恢复动作四选一存 `Plan.progress.recovery_action`，不存 `PlanRevision`；事件
  `plan_recovery_decided` 记录决策；snapshot 折叠 `plan_id/revision_no/plan_hash/mode/
  current_step_id/recovery_action`。

**理由**

- `PlanProgress.recovery_action` 当前没有字段可落；`PlanRevision.revision` 是 JSONField，
  不能靠“再加一个字段名”解决语义/进度混存。
- 语义 revision 用于审批失效和审计；进度用于恢复/UI；两者生命周期不同，必须分层。
- 保留 `revision` 步骤快照是向后兼容的最小改动；`ir` 提供完整语义审计。

### D8（B8）：`submit_plan` 用宿主 outcome，不用 Pi control 对象

**决策**

- `ToolContext` 增加 `plan_submitted`、`input_requested` 等暂停信号；工具只设置信号并返回普通
  结果，不返回 `control`。
- `submit_plan` 在 `plan` 模式：
  1. 校验计划（1..8 步、DAG、工具 manifest、预算、敏感参数）。
  2. 创建/更新 `Plan` + `PlanRevision`（语义变更才 bump）。
  3. 设置 `ctx.plan_submitted`；不写 `submit_plan` 的 tool_result。
  4. runner 创建 `AssistantPlanApproval` PENDING，写 `plan_approval_required` 事件，返回
     `waiting_plan_approval`。
- 恢复时 `_resume_plan_approval_batch` 根据审批决定合成 `submit_plan` 的 tool_result：
  approved → `{"status":"approved"}`；rejected → `{"error":"plan_rejected","reason":...}`；
  然后按 `plan_mode` 继续/结束。
- `submit_plan`、`ask_user` 都必须独占 assistant 消息的 tool_use 批次；否则返回
  `plan_submit_must_be_solo`/`ask_user_must_be_solo`。
- `plan_step_id` 在 runner/executor 的**同一处**剥离：schema 校验前、args_hash 前、policy 前、
  工具 handler 前、恢复路径中；只作为执行元数据传给 journal/trace/advance，不传给工具。
- `_normalize_steps` 上限从 `raw[:7]` 改为 8；接受 `title` 或 `description`，统一输出
  `description` 投影；保持重复 id 重编号和依赖映射逻辑。

**理由**

- 当前 runner 只认 `continue/waiting_approval/awaiting_user/...`；Pi 的 `control` 对象没有
  消费者，照搬会多一套协议。
- 暂停工具不写 tool_result，才能让审批/拒绝/回答的反馈以 tool_result 形式进入模型；这与
  P1-1 的审批暂停一致。
- 独占批次避免“问用户的同时执行了副作用工具”；这是当前实现的实际风险。
- 7→8 是向后兼容的放宽；不统一会导致 validator 允许 8 步、normalize 截断到 7 步。

## 3. 目标架构

### 3.1 工具面矩阵

| 工具 | off | plan | execute | 说明 |
|---|---|---|---|---|
| 只读（effect=read, cost=none） | ✓ | ✓ | ✓ | plan 模式研究 |
| 提案/写/生成/记忆写/外部 | ✓ | ✗ | ✓ | plan 返回 `plan_mode_readonly` |
| `ask_user` | ✓ | ✓ | ✓ | 唯一提问入口；持久化输入 |
| `get_plan` | ✓（IR 开启） | ✓ | ✓ | 实时进度 |
| `update_plan` | advisory 时 ✓ | ✗ | ✓ | 只改进度/备注 |
| `submit_plan` | ✗ | ✓ | ✗ | 提交计划审批 |

### 3.2 数据模型

| 模型 | 新增/变更 | 作用 |
|---|---|---|
| `Plan` | `ir`, `plan_hash`, `current_revision_no`, `progress` | 语义权威 + 进度投影 + 游标 |
| `PlanRevision` | `ir`, `revision_no`, `plan_hash`；`revision` 保留 | 语义/步骤快照 + 审批失效 |
| `AssistantSession` | `plan_mode`（off/plan/execute） | 模式状态 |
| `AssistantPlanApproval` | 新表 | 计划审批闸门，独立于工具审批 |
| `AssistantInputRequest` | 新表 | 持久化提问 |
| `TaskRecord` | `WAITING_INPUT`, `WAITING_PLAN_APPROVAL` | 暂停态 |

### 3.3 一次 Plan Mode 的完整时序

```
用户进入 plan
  → 新 run，工具面=只读+ask_user+get_plan+submit_plan
  → 模型研究/提问（ask_user 暂停为 WAITING_INPUT；回答后同一 run 继续）
  → submit_plan 校验并落 Plan/Revision
  → WAITING_PLAN_APPROVAL
  → 用户 approve：plan_mode=execute，resume_run 派发新 run
  → execute：副作用工具必须带 plan_step_id；P1-1 逐动作审批仍独立
  → 成功：步骤 COMPLETED；失败：记 attempts/note，模型四选一恢复
  → 全部终态：Plan COMPLETED/FAILED；plan_mode=off
```

### 3.4 错误码

| 错误码 | 场景 |
|---|---|
| `plan_mode_readonly` | plan 模式调用写/付费/外部工具 |
| `plan_mode_unavailable` | 无交互通道进入/执行 Plan Mode |
| `plan_step_required` | execute 副作用工具缺 step id |
| `plan_step_unknown` / `plan_dependency_unmet` / `plan_tool_mismatch` | step 校验失败 |
| `plan_semantic_change_requires_revision` | `update_plan` 试图改语义 |
| `plan_revision_changed` | 审批后 plan_hash/revision 变化 |
| `plan_rejected` | 计划审批拒绝，回传模型 |
| `input_unavailable` / `input_pending` | 无通道 / 等待输入时发普通消息 |
| `ask_user_must_be_solo` / `plan_submit_must_be_solo` | 暂停工具与其他工具同批 |

## 4. 兼容与开关

- `ENABLE_PLAN_IR=False`（默认）：现有 planning/ToT/Reflection/ask_user 行为不变；
  P1-3a 只增加可空字段和只读工具，不启用硬约束。
- `ENABLE_PLAN_IR=True`：P1-3a 计划可见/`get_plan`；P1-3b 显式 Plan Mode + 持久化输入 +
  计划审批；P1-3c 才启用 execute 的 `plan_step_id` 硬约束。
- 旧计划无 `ir`：advisory 降级，不参与 `submit_plan`/execute 硬校验；`get_plan` 返回
  `legacy=True`。
- 旧 `ask_user` 测试：flag 关闭时保持 `SUCCESS/awaiting_user`；flag 开启时新增
  `WAITING_INPUT` 测试。
- 计划审批表独立，不复用 `AssistantApproval` 的 `(run, tool_use_id)` 唯一约束。

## 5. 测试映射（B1–B8）

| 阻塞项 | 必测 |
|---|---|
| B1 | `ask_user` 单入口；flag 开/关行为；回答幂等；跨重启恢复；无通道 fail-closed；子代理不可提问；同批拒绝 |
| B2 | 自动规划同轮 system 含计划；`submit_plan` 下一轮 execute 可见；运行中 `update_plan` 不改 system；`get_plan` 最新 |
| B3 | plan 只读工具面；plan 无 step 绑定；execute 副作用缺 step 拒绝；只读可不绑定；错误码 |
| B4 | `missing_manifests()` 空；`manifest_hash` 稳定；plan/execute 工具面；未知工具 fail-closed |
| B5 | `ENABLE_PLANNING=False` + Plan Mode 仍推进；`ENABLE_PLANNING=True` 旧启发式不变 |
| B6 | `_finish`/`is_terminal`/`resume_run` 三等待态；普通消息 409；过期/取消；计划拒绝后继续规划；审批后 revision 变化 |
| B7 | 语义 revision vs 进度；`plan_hash` 稳定；`Plan.progress` 恢复动作；旧数据迁移；journal 重建 |
| B8 | `submit_plan` 暂停/批准/拒绝 tool_result；`plan_step_id` 剥离（schema/hash/policy/handler/恢复）；1..8 步；title/description 兼容 |

## 6. 明确不照搬

- 不照搬 Pi `control:{terminate:true}`：宿主协议不同，改用 `ToolContext` + outcome。
- 不照搬 DSH“Plan Mode 不设工具白名单”：本项目无 sandbox，必须靠工具面 + manifest +
  PolicyEngine 约束。
- 不照搬 DSH `todo_write` 无 ID/无 delta：短剧执行需要稳定 step id 做审批失效、恢复、
  trace 关联；保留 ID。
- 不照搬 Codex/Gemini 的“无逐调用绑定”：短剧付费/不可逆动作需要更强约束，但只限
  execute 副作用工具。
- 不照搬 Gemini 计划文件：本项目计划需要结构化 IR、审批哈希、journal 折叠，文件不适合。
- 不照搬 Hermes `/plan` 提示词：没有引擎状态，无法恢复/审批。
- 不照搬 `request_user_input` 第二工具：单入口原则。

## 7. 风险与待确认

1. **同 run 恢复 vs 新轮**：本方案选择同 run 恢复（对齐 Codex/Claude）。若前端更希望
   “回答作为新消息”，需要改 API/事件；建议先按同 run 实现，前端通过 answer 端点接入。
2. **计划段是否包含进度**：本方案只放语义，进度靠 `get_plan`；若模型频繁忘记查询，可在
   `update_plan` 结果中返回全量进度，或下一轮 system prompt 再刷新（不在同轮重建）。
3. **计划审批 TTL**：建议 `ASSISTANT_PLAN_APPROVAL_TTL_SECONDS=3600`，
   `ASSISTANT_INPUT_TTL_SECONDS=86400`；与 P1-1 的 900 秒分开。
4. **恢复动作的工具语义**：P1-3c 需要明确 `update_plan` 是否承载 `recovery_action`；
   建议承载，且 `ADJUST_AND_RETRY` 必须走新 revision + 重新计划审批。
5. **旧计划迁移**：`PlanRevision.revision_no` 回填需要数据迁移；旧计划 `ir=NULL` 只读降级。

## 8. 对 P1-3 tasks.md 的具体改动清单

> 只列需要改的任务，不在这里改文件；确认后再用 Edit 落 tasks/proposal/spec。

- **1.3/1.4**：`Plan` 增加 `progress`；`PlanRevision` 增加 `ir/revision_no/plan_hash`；
  明确 `revision` 保留为步骤快照；迁移回填 `revision_no`，旧计划 `ir=NULL`。
- **2.1/3.3**：步骤上限统一 8；`_normalize_steps` 接受 `title`/`description`；
  `update_plan` 禁止语义变更，语义变更走 `submit_plan`。
- **3.2**：system prompt 计划段只放语义（goal/steps/tool/deps/acceptance/revision/hash），
  不放易变 status；新增 `3.7`：bootstrap 在 system_prompt 之前、同轮可见测试。
- **6.2**：工具面改为 `ask_user`（不新增 `request_user_input`）+ `get_plan/submit_plan`；
  plan 模式只读；execute 才要求副作用工具带 `plan_step_id`。
- **6.3**：`submit_plan` 返回 `ctx.plan_submitted`，不返回 `control`；runner outcome
  `waiting_plan_approval`。
- **7.1–7.7**：新增 `WAITING_PLAN_APPROVAL`；拒绝后回 plan 继续修订；过期/取消回 off +
  plan ABANDONED；审批后 revision/hash/payer/policy 变化使旧审批失效。
- **8.1–8.7**：升级现有 `ask_user` 为持久化 `AssistantInputRequest`；新增
  `WAITING_INPUT`；`_finish`/`is_terminal`/`resume_run`/views/过期全部接入；
  `ask_user` 独占批次；无 `secret`；flag 关闭保持旧行为。
- **10.1/10.4**：`plan_step_id` 在 schema/hash/policy/handler/恢复路径统一剥离；
  `advance_plan_for_tool` 在 `ENABLE_PLANNING=False` 的 Plan Mode 下仍推进。
- **12.x**：`Plan.progress.recovery_action` 落库；`ADJUST_AND_RETRY` 生成新 revision 并重新
  计划审批；`RETRY_UNCHANGED` 仅幂等工具；`STOP` 保留现场并回 off。
- **新增测试**：`test_plan_ir_visibility.py`、`test_plan_mode_lifecycle.py`、
  `test_plan_approval_resume.py`、`test_durable_input.py`、`test_plan_step_binding.py`。

## 9. 来源

- Claude Agent SDK, Handle approvals and user input:
  https://code.claude.com/docs/en/agent-sdk/user-input.md
- Claude Agent SDK, Track todos:
  https://code.claude.com/docs/en/agent-sdk/todo-tracking.md
- Codex `request_user_input` handler:
  https://raw.githubusercontent.com/openai/codex/main/codex-rs/core/src/tools/handlers/request_user_input.rs
- Gemini CLI plan mode:
  https://raw.githubusercontent.com/google-gemini/gemini-cli/main/docs/cli/plan-mode.md
- Gemini CLI planning tools:
  https://raw.githubusercontent.com/google-gemini/gemini-cli/main/docs/tools/planning.md
- Pi plan-mode extension:
  https://raw.githubusercontent.com/earendil-works/pi/main/packages/coding-agent/examples/extensions/plan-mode/README.md
- Pi durable plan-mode example:
  https://raw.githubusercontent.com/earendil-works/pi/main/packages/durable/test/examples/26-plan-mode.ts
- DSH plan mode note:
  https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/.agents/notes/archived/feature/2026-07-07-plan-mode.md
- DSH todo_write note:
  https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/.agents/notes/archived/feature/2026-06-29-todo-write-tool.md
- OpenAI Agents SDK HITL:
  https://openai.github.io/openai-agents-python/human_in_the_loop/
- LangGraph interrupts:
  https://docs.langchain.com/oss/python/langgraph/interrupts
