# Proposal: Harness 计划 IR 与执行约束

> ❄️ **冻结待重审（2026-12-07）**：MVP 期间不实施本变更任何任务；待 `2026-12-07-backend-shortplay-agent-mvp` 结论落地后按「成片贡献导向」裁决 keep/重写/废弃。见 D-032。

> 父计划：Agent Harness 跨领域改造（P1-3）。依赖 P0-1 工具清单、P1-1 审批、P1-2 事件日志。
> 状态：规划中（0 任务）。2026-11-30 依据 `docs/research/plan-ir-execution-survey.md` 修订为三阶段；此前 40 任务一次性实施的拆分作废。2026-12-01 依据 `docs/research/plan-ir-blocker-decisions.md` 并入 B1–B8 决策：`ask_user` 单入口、执行期副作用工具步骤绑定、暂停态生命周期、三层存储、宿主 outcome 终止。

## Why

`apps/creation/assistant/planning.py` 的 Plan 目前是**未进入模型上下文的建议性文本**：

- `runner.system_prompt()` 没有计划段；模型看不到计划，也没有 `get_plan`。
- `advance_plan_for_tool` 只按工具名白名单（`_ADV_READ_TOOLS` / `_ADV_WRITE_TOOLS`）启发式推进；失败分支只写 `note`，不推进、不产生恢复动作。
- 计划不约束工具面，模型可以完全无视计划。
- 没有计划审批、结构化 ASK_USER，也没有计划游标/模式切换的 journal/snapshot。
- `ToT` 候选只打分不校验；`Reflection` 的策略调整不能生成 `PlanRevision`。
- 现有 `PlanRevision.revision` 是 JSONField（步骤快照），不能再用同名整数字段；需要新增 `revision_no`。

### 调研结论（2026-11-30）

| 决策 | 结论 | 依据 |
|---|---|---|
| Plan Mode | 用户显式进入；自动规划只做 advisory，不能因复杂度自动上锁 | Claude Code / Codex / Gemini / Pi（工具面切换）/ DSH（mode 事件） |
| 语义计划 vs 进度 | 必须分开：PlanIR 是可审批语义，PlanProgress 是状态投影 | DSH `todo_write`、Pi `PlanDoc`、Codex `update_plan` |
| 可见性 | 轮次开始时注入 system prompt（只放语义），运行中不重建；进度用 `get_plan` | Codex `<proposed_plan>`、Gemini 计划文件、DSH 会话消息、Pi `PlanDoc` |
| 步骤绑定 | 仅 `execute` 的副作用工具强制 `plan_step_id`；`plan` 只读且不绑定；只读调用可选 | 调研无逐调用硬绑定先例；短剧付费/不可逆动作的项目特定约束 |
| 计划审批 | 显式 Plan Mode 的 `submit_plan` 是进入执行闸门；精确 Approve、fail-closed；拒绝回 plan 修订 | Claude Code、Gemini `exit_plan_mode`、DSH `exit_plan_mode`、OpenClaw prepared plan |
| ASK_USER | 只保留 `ask_user`；持久化 `AssistantInputRequest`；同 run 恢复；不新增第二提问工具 | Claude `AskUserQuestion`、Codex `request_user_input`、DSH `ask_user`、Pi `questionnaire` |
| 恢复 | journal/snapshot + 幂等；DB 是权威，事件可重建；模式切换也要持久化 | LangGraph checkpointer、OpenAI `RunState`、DSH mode 事件 |
| 无 sandbox | Plan Mode 本身不是安全边界；本项目必须用工具面 + PolicyEngine/manifest 补足 | DSH 明确 plan mode 非安全边界；Pi 用只读工具面 |
| workflow | JS/DAG workflow 不是 PlanIR；不混入本变更 | DSH 动态 workflow 无审批/恢复 |

## What Changes

### 0. 三阶段与开关

- **P1-3a（IR 基础，advisory）**：PlanIR/PlanProgress、校验/hash/持久化、prompt 可见性、`get_plan`/`update_plan`、journal 事件/snapshot、session API；`ENABLE_PLAN_IR` 默认 false；不做执行约束。
- **P1-3b（显式 Plan Mode）**：用户进入 `plan_mode` 后只读研究；`submit_plan` 提交计划；计划审批、revision 失效；升级现有 `ask_user` 为持久化 `AssistantInputRequest` + `WAITING_INPUT`（不新增 `request_user_input`）。
- **P1-3c（执行约束与恢复）**：`plan_step_id` 绑定、工具面/依赖/风险校验、预算、四恢复动作、stuck detector、ToT/Reflection 接入。
- 自动规划保持现有 `ENABLE_PLANNING` 行为，只生成 advisory 计划；只有显式 `plan_mode` + `ENABLE_PLAN_IR` 才启用硬约束。无合法 IR 时 fail-closed（继续规划/提问），不回退到“无计划可写”。

### 1. `PlanIR` 与 `PlanProgress`（P1-3a）

`apps/creation/assistant/plan_ir.py`：

```python
@dataclass(frozen=True)
class PlanStep:
    id: int                     # 计划内唯一，沿用现有整数 id
    title: str
    tool: str | None            # None=人工/分析步骤；非空必须在 manifest
    args: dict                  # canonical，不存敏感值
    target: dict                # play/episode/scene/shot 等资源引用
    depends_on: tuple[int, ...] # DAG
    budget: dict                # iterations / tool_calls / cost / tokens
    acceptance: str             # 可判定条件
    risk: str                   # 只能比 manifest 更严
    reversible: bool

@dataclass(frozen=True)
class PlanIR:
    plan_id: int
    revision_no: int
    goal: str
    steps: tuple[PlanStep, ...]
    total_budget: dict
    schema_version: int = 1

@dataclass(frozen=True)
class PlanProgress:
    statuses: dict[int, str]    # PENDING/IN_PROGRESS/COMPLETED/FAILED/SKIPPED
    current_step_id: int | None
    notes: dict[int, str]
    recovery_action: str | None
    updated_at: str | None
```

存储：

- `Plan.ir` JSONField（语义权威）、`Plan.steps` 保留为进度投影（现有 UI/推进逻辑）、`Plan.progress` 存游标/恢复动作/最近错误、`Plan.plan_hash`、`Plan.current_revision_no`。
- `AssistantSession.plan_mode`（`off`/`plan`/`execute`，默认 `off`）。
- `PlanRevision` 增加 `ir`（语义快照，可空）、`revision_no`、`plan_hash`；`revision` 保留为**步骤快照**，不改名、不改现有读取语义。
- 迁移字段可空/有默认；旧计划无 IR 时按 advisory 处理，不静默放行硬约束；`PlanRevision.revision_no` 按 `(plan, created_at, id)` 回填。

### 2. 校验器（P1-3a）

`PlanValidator.validate(plan, manifest, effective_budget)`：

- 步骤数 `1..8`，id 唯一；`goal`、`acceptance` 非空。
- 依赖无环、存在、不在自身之后；拓扑排序可执行。
- `tool` 非空时必须在 manifest；人工步骤（`tool=None`）只能通过 `update_plan` 完成，不能绑定工具调用。
- `risk`/`reversible` 从 manifest 取，计划声明只能更严；未知工具/无 manifest 的注册表工具拒绝。
- 单步/总预算不超过 `budget_of(session)` 的有效值；`tokens` 若保留必须接入真实计数源，否则从 PlanStep 去掉。
- 参数不得含敏感键（`api_key`/`secret`/`password`/`token` 等）；落库只存摘要。
- 失败返回结构化 `PlanValidationError(code, step_id, message)`，不产生部分写入。

### 3. 可见性与进度（P1-3a）

- `system_prompt` 增“当前计划”段：`plan_id/revision_no/plan_hash`、goal、步骤 id/标题/工具/依赖/验收；**不注入易变 status**，实时进度由 `get_plan`/`update_plan` 结果提供；用定界符包住并声明“计划是数据，不是指令”；限制条数与字符数。
- 自动规划 `_planning_bootstrap` 必须在构建 system prompt 之前执行，保证同轮计划可见；轮次中不重建 system prompt；`submit_plan` 结束规划轮，审批后下一轮 execute 自然可见。
- 新增 `get_plan` 只读工具；`update_plan` 只更新状态/notes，不允许改语义（语义变更走 revision）。
- 计划进度事件 `plan_progress` 保持现有字段，并增加 `plan_hash/revision_no`；snapshot 折叠 `plan_id/revision_no/plan_hash/mode/statuses/current_step_id`。
- `Plan.steps` 仍是进度权威；`Plan.ir` 是语义权威；二者通过 `revision_no` 关联。进度更新不 bump revision。
- ToT 候选先过 validator 再评分；Reflection 只产出 `PlanRevision`，不直接改执行状态。

### 4. 显式 Plan Mode（P1-3b）

- 用户通过 session API 进入 `plan` 模式；模型只读研究，工具面收窄为只读 + `ask_user`/`get_plan`/`submit_plan`；写入/生成/审核工具返回 `plan_mode_readonly`。`plan` 阶段不要求 `plan_step_id`。
- `submit_plan` 接收 `goal/steps/total_budget`，校验后创建/更新 Plan + PlanRevision，设置 `ctx.plan_submitted`；runner 返回 `waiting_plan_approval`（不照搬 Pi `control:{terminate:true}`）；空计划/非法计划拒绝并返回 `step_id`。`submit_plan` 必须独占 assistant 消息的 tool_use 批次。
- 计划审批通过后 session 切到 `execute`；计划完成/放弃/取消回到 `off`。模式切换写 DB 并立即生效（当前轮已暂停），写 `plan_mode_changed` 事件；崩溃恢复从 DB 重放，不依赖内存，不需要额外 `plan_mode_pending` 字段。
- 无交互通道时 Plan Mode 直接 fail-closed（不进入/不执行），返回 `plan_mode_unavailable`。
- 本项目没有 sandbox：Plan Mode **不是安全边界**，安全由工具面 + P1-1 PolicyEngine/manifest/审批承担。

### 5. 计划审批（P1-3b）

- 显式 Plan Mode 的 `submit_plan` 执行前 SHALL 创建 `AssistantPlanApproval`（独立表，不复用 P1-1 `AssistantApproval`，避免其 `(run, tool_use_id)` 非空唯一约束）：`plan/session/play/revision_no/plan_hash/status/payer/policy_fingerprint/requested_by/decided_by/reason/expires_at/decided_at/effective_at`。advisory 计划不进入执行，因此不创建计划审批。
- 状态：`PENDING/APPROVED/REJECTED/EXPIRED/CANCELLED`；同一 `(plan, revision_no)` 至多一个 `PENDING`（部分唯一约束）。
- 只有精确 `decision=approved` 算同意；`reject` 必须带原因；其余/关闭/超时 fail-closed。审批绑定 `plan_hash`，revision 变化后旧审批 CAS 为 `CANCELLED`，返回 `plan_revision_changed`。
- 计划审批期间任务为 `WAITING_PLAN_APPROVAL`；拒绝后恢复同一 run 的 `plan` 模式，把 `plan_rejected` 作为 `submit_plan` 的 tool_result 回传模型继续修订；过期/取消回 `off` 并把计划置 `ABANDONED`。审批通过后 DB `plan_mode=execute`，恢复执行前重查 `plan_hash/revision_no/payer/policy/budget`。
- 计划审批是“进入执行”的闸门，**不消费于单次工具尝试**；逐动作审批仍由 P1-1 消费。
- API session 作用域：`GET /api/assistant/sessions/{id}/plan/approval/`、`POST .../plan/approve/`、`POST .../plan/reject/`；`GET /api/assistant/runs/{run_id}/plan/` 只读别名。

### 6. ASK_USER（P1-3b）

- 升级现有 `ask_user`（不新增 `request_user_input`）+ `TaskStatus.WAITING_INPUT` + `AssistantInputRequest`（run/session/play/tool_use_id/questions JSON/status/answers JSON/requested_by/answered_by/expires_at），唯一 `(run, tool_use_id)`。
- 问题结构保持 `id/prompt/type/options/required`，可选 `header`；不引入 `secret`，凭据走 credentials 能力。回答 map 持久化；`ask_user` 必须独占 assistant 消息的 tool_use 批次；子代理不可提问。
- `ENABLE_PLAN_IR=False` 时保持现有“本轮结束、下一条消息回答”的行为；开启时回答后从原 tool_use 批次恢复同一 run，答案作为 `ask_user` 的 tool_result 返回模型。
- 非交互/无人值守：`input_unavailable`，不创建 pending；超时/取消/错误分别有语义。
- API：`GET /api/assistant/inputs/?status=pending`、`POST /api/assistant/inputs/{id}/answer/`；回答幂等并从原 tool_use 批次恢复。
- 事件 `input_required/input_answered/input_expired`；`input_required` 带 question id/header，`input_answered` 只带 `answers_hash`/question id，不落答案正文；snapshot 折叠 pending question 元数据。
- 普通消息在等待态返回 409 `input_pending`；cancel 同时取消 active/waiting；过期清扫同 P1-1。
- 计划审批与 ASK_USER 分开：计划审批回答“是否执行”，ASK_USER 回答“缺失信息”；不复用彼此的实体/状态。

### 7. 执行约束与恢复（P1-3c）

- 仅 `execute` 模式下，工具 input 允许可选 `plan_step_id`；副作用工具（manifest.effect != read，或 proposal/generate/memory/inspiration 类别）必须提供；只读工具可选。runner/executor 在 schema 校验、args_hash、policy、handler 与恢复路径统一剥离，不传给工具。缺失 → `plan_step_required`；未知/非当前可执行步骤 → `plan_step_unknown`；依赖未完成 → `plan_dependency_unmet`；工具与步骤声明不匹配 → `plan_tool_mismatch`。`plan` 模式不要求也不接受 step 绑定。
- 步骤完成只由“成功且匹配 `plan_step_id` 的工具结果”驱动；失败不推进；人工步骤只能由 `update_plan` 显式完成。advisory 模式保留现有启发式，不启用 `plan_violation`。
- 预算使用 `budget_of(session)` 的有效值；步骤预算是子限额，会话/轮次上限仍是最终约束；执行前重查 policy/payer/预算/权限。
- 失败/中断只允许四种动作：`RETRY_UNCHANGED`（仅幂等工具）、`ADJUST_AND_RETRY`（新 revision 并重新计划审批）、`ASK_USER`（转 `ask_user`）、`STOP`（保留现场）；禁止跳过失败步骤。
- 计划停滞沿用 `AGENT_PLAN_STALL_TURNS`；Plan Mode 下先 `ASK_USER`，无通道则 `STOP`，不静默放弃。
- 工具结果/trace 增加 `plan_id/revision_no/step_id`；ToT 候选先校验；Reflection 只能生成 revision。

### 8. 恢复与事件（P1-3a/b/c）

- 新事件：`plan_created/plan_revised/plan_mode_changed/plan_step_started/plan_step_completed/plan_step_failed/plan_approval_required/plan_approval_decided/plan_approval_invalidated/input_required/input_answered/input_expired/plan_recovery_decided`。
- `run_journal` payload 白名单扩展 `plan_id/revision_no/plan_hash/mode/step_id/status/approval_id/question_id`；不落敏感参数。
- snapshot 折叠计划/审批/问题/恢复动作；DB 是权威，事件可重建；崩溃窗口覆盖“审批通过后执行前”“模式切换后”“pending question 跨重启”。

## Non-goals

- 不做画布运行计划（P3）。
- 不做多 Agent 计划协商/拍卖。
- 不改变提案的 apply 语义。
- 不把自然语言计划强转为唯一正确路径；P1-3a 是建议，P1-3b/c 只在显式 Plan Mode 下约束。
- 不做 workflow/DAG 引擎；DSH 动态 workflow 是独立能力，不混入 PlanIR。
- 不新增第二个提问工具（`request_user_input`）；只升级现有 `ask_user`。
- 不照搬 Pi `control:{terminate:true}`；终止由 `ToolContext` + runner outcome 决定。
- 不做计划 fork/rewind（Pi `PlanDoc` 能力，后续）。
- 不引入 sandbox；Plan Mode 不是安全边界，安全由工具面 + PolicyEngine/manifest/审批承担。

## Capabilities

- ADDED `assistant/plan-ir`：PlanIR/PlanProgress、校验、可见性、Plan Mode、计划审批、ASK_USER、恢复动作。
- MODIFIED `assistant/planning`：advisory 与 Plan Mode 分流；结果驱动完成；语义 revision 与进度分离。
- MODIFIED `assistant/multi-agent`：ToT/竞争候选计划先校验。
- MODIFIED `assistant/trace`：span 增加 `plan_id / revision_no / step_id`。

## Impact

- 新增 `apps/creation/assistant/plan_ir.py`。
- `apps/creation/assistant/models.py`：`Plan` 增加 `ir`、`progress`、`plan_hash`、`current_revision_no`；`PlanRevision` 增加 `ir`、`revision_no`、`plan_hash`；`AssistantSession` 增加 `plan_mode`；新增 `AssistantPlanApproval`、`AssistantInputRequest`；`TaskRecord` 增加 `WAITING_INPUT`、`WAITING_PLAN_APPROVAL`。
- 新迁移（字段可空/有默认；旧计划按 advisory 降级）。
- `apps/creation/assistant/planning.py`：生成/校验/推进/revision 分流。
- `apps/creation/assistant/runner.py`：计划 prompt、工具面、`plan_step_id`、预算、失败恢复。
- `apps/creation/assistant/run_journal.py`：计划/模式/审批/问题事件与 snapshot 折叠。
- `apps/creation/assistant/views.py`、`serializers.py`、`application/urls.py`：计划/审批/输入端点。
- `docs/API.md`：计划端点、状态机、错误码。
- 测试：`test_planning.py` 扩展 + `test_plan_ir.py`、`test_plan_visibility.py`、`test_plan_mode_lifecycle.py`、`test_plan_approval.py`、`test_durable_input.py`、`test_plan_step_binding.py`。

## Acceptance

### P1-3a（IR 基础，advisory）

- [ ] `ENABLE_PLAN_IR=False` 时现有 planning/ToT/Reflection 行为逐字节不变。
- [ ] 非法计划（环、未知工具、超预算、空验收、敏感参数）被拒绝并给出 `step_id`。
- [ ] 计划注入 prompt 且 `get_plan` 可读；`update_plan` 不能改语义。
- [ ] `plan_hash` 稳定；进度更新不改变 hash；旧计划无 hash 时按 advisory 降级。
- [ ] journal/snapshot 可重建计划游标与步骤状态。

### P1-3b（显式 Plan Mode 与审批）

- [ ] 显式 Plan Mode 只读；写入/生成工具返回 `plan_mode_readonly`；`plan` 模式不要求 `plan_step_id`。
- [ ] `submit_plan` 空计划/非法计划被拒；合法计划进入 `WAITING_PLAN_APPROVAL`；拒绝后回 plan 修订，过期/取消回 off。
- [ ] 只有精确 Approve 才同意；拒绝/超时/关闭 fail-closed；revision 变化旧审批失效。
- [ ] 升级后的 `ask_user` 跨重启恢复同一 run；无通道返回 `input_unavailable`；等待态普通消息 409。
- [ ] 计划审批不替代 P1-1 逐动作审批。

### P1-3c（执行约束与恢复）

- [ ] `execute` 下副作用工具未带 `plan_step_id` 被拒绝；未知/依赖未满足/工具不匹配分别返回对应错误；`plan` 模式只读不绑定。
- [ ] 工具失败不推进步骤；人工步骤只能由 `update_plan` 完成。
- [ ] 恢复只能四选一；`RETRY_UNCHANGED` 仅幂等工具；`ADJUST_AND_RETRY` 生成新 revision 并重新计划审批。
- [ ] 预算超限停止且不产生额外费用；风险取 manifest，计划只能更严。
- [ ] 停滞先 `ASK_USER`/`STOP`，不静默放弃。
- [ ] 回归：现有 planning/ToT/Reflection/审批/journal 测试全绿。

## Risks

| 风险 | 缓解 |
|------|------|
| 计划约束过强，模型无法完成任务 | 只读放行；人工步骤；`ADJUST_AND_RETRY` 生成新 revision |
| 计划与真实执行漂移 | 显式 `plan_step_id`；完成由成功工具结果驱动；span 记录 step_id |
| 计划审批过多 | 仅不可逆/critical 步骤需要；低风险 allow；逐动作审批仍分层 |
| 迁移影响现有 Plan | 新字段可空/有默认；旧计划按“无 IR”降级为 advisory；`ENABLE_PLAN_IR` 默认 off |
| 无 sandbox 导致 Plan Mode 只是 UI | 明确非安全边界；工具面 + PolicyEngine/manifest 是唯一约束源 |
| token 预算不真实 | 没有真实计数源就删掉 PlanStep.tokens，不用 `DEFAULT_BUDGET` 冒充硬上限 |
| 事件量/敏感信息 | payload 白名单 + 长度上限；只落 args_hash/args_summary |
| 模式切换崩溃丢失 | `plan_mode_changed` 事件 + snapshot；DB 权威，恢复重放 |
| 计划段与运行中进度漂移 | system prompt 只放语义；实时进度走 `get_plan`/`update_plan` 结果，不重建 prompt |
| 暂停工具与其他工具同批执行副作用 | `ask_user`/`submit_plan` 必须独占 tool_use 批次，否则拒绝并返回 `*_must_be_solo` |
| 计划审批与工具审批状态混淆 | 独立 `AssistantPlanApproval` + `WAITING_PLAN_APPROVAL`；`resume_run` 分派，不复用 `(run, tool_use_id)` |
| 输入答案落事件泄露 | journal 只落 `answers_hash`/question id；答案正文只在 DB，恢复时作为 tool_result |

## Dependencies

- P0-1 工具清单（工具白名单/风险/effect/reversible）。
- P1-1 审批（逐动作审批；计划审批独立表）。
- P1-2 事件日志（计划游标、模式切换、审批/问题恢复）。
- `docs/research/plan-ir-execution-survey.md`（Pi/Hermes/DSH/OpenClaw 证据与反模式）。
