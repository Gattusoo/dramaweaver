# Proposal: Harness 工具策略与执行审批

> 父计划：Agent Harness 跨领域改造（P1-1）。依赖 P0-1 工具清单。

## Why

当前“写入”有两条路径：内容修改走 `AssistantProposal`，由用户/信任策略 apply；但直接写工具和外部/元工具没有执行审批。具体问题：

- `request_generation` 只创建 GENERATION 提案，apply 才派发；但 manifest 的 `requires_confirmation` 同时被用来表达“执行确认”和“提案 apply 确认”，容易双重确认或双重放行。
- `memory_save` / `memory_record_save` / `inspiration_save` 等直接写工具没有审批状态。
- `TaskStatus` 没有 `WAITING_APPROVAL`，无法表达“停下等用户”。
- 未知工具/无 manifest 的注册表工具没有策略边界，存在 fail-open 风险。
- P1-2 已有 `AssistantRun`/事件/快照/lease，但恢复会把等待中的 idempotent 工具当成 `safe_retry_tools`，可能绕过审批直接执行。

## What Changes

### 1. 策略引擎

`apps/creation/assistant/tool_manifest.py` 增加 `confirmation_stage`：

| 值 | 含义 | 典型工具 |
|---|---|---|
| `none` | 执行层不确认 | 只读、审核、`list_skills`、`inspiration_recommend`、注册表纯计算工具、白名单内 `web_fetch` |
| `proposal_apply` | 执行层 allow，确认在提案 apply | `propose_*`、`request_generation`、change set 类工具 |
| `execution` | 执行前由 P1-1 审批 | `memory_save`、`memory_record_save`、`inspiration_save`、直接副作用/付费/外部动作 |

`requires_confirmation` 只在其声明的 `confirmation_stage` 生效，不再同时表达“执行确认”和“提案 apply 确认”。未声明时按 category 推导：`proposal`/生成提案工具 → `proposal_apply`；其余 `requires_confirmation=true` → `execution`；否则 `none`。

`apps/creation/assistant/policy.py`：

```python
@dataclass(frozen=True)
class PolicyDecision:
    effect: str            # allow | ask | deny
    stage: str             # none | proposal_apply | execution
    reason: str
    risk: str              # low | medium | high | critical
    requires_confirmation: bool
    tool: str
    matched_rule: str
    policy_fingerprint: str
```

`PolicyEngine(profile).decide(tool_name, args, *, manifest=None, user=None, context=None)`。
`args` 参与决策：`web_fetch` 看 host allowlist，`chain_tools` 看每一步，`load_skill` 看是否加载 `tools.py`。

决策顺序（确定性、可测试）：

| 顺序 | 条件 | 决策 |
|---|---|---|
| 1 | 显式 deny 规则（内置 hardline/用户策略） | deny |
| 2 | 无 manifest 或未登记工具 | deny（fail-closed） |
| 3 | `confirmation_stage == proposal_apply` | allow（apply 走提案/trust） |
| 4 | 工具声明了 host/tool allowlist（`web_fetch`/MCP 等）且不匹配 | deny |
| 5 | `confirmation_stage == execution` 且满足任一：`effect in (cost, external, destructive)`、`risk in (high, critical)`、`requires_confirmation` | ask |
| 6 | `confirmation_stage == none` | allow |
| 7 | 其他 | allow（记录 `matched_rule`） |

要点：

- `request_generation` 执行层 **allow**；它只创建 GENERATION 提案，apply 才派发/扣费。
- `propose_shot_delete` 执行层 **allow**；apply 由提案/trust 管，`SHOT_DELETE` 不自动 apply。
- `memory_save` / `memory_record_save` / `inspiration_save` 是直接写，按 `execution` 走 ask。
- `web_fetch` 白名单内 allow，白名单外 deny；工具内部仍会做 scheme/内网/DNS rebinding/重定向校验。
- `chain_tools` 只链注册表纯计算工具时建议 allow；每步复检，未知工具 deny。若保持 high/external 分类则先 ask，直到重新分级。
- `load_skill` 若会加载 `tools.py`（`skills.py:187` 的 `exec_module`），必须从 `skill` 类别 blanket allow 中拆出；只读说明可 allow，代码激活应 `execution`/admin-only。
- 注册表工具：有记录且作者可见/OFFICIAL+verified → `none`（`effect=compute`，子进程隔离）；无记录 → deny。

### 2. 新增 `AssistantApproval`

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | UUID/自增 | 主键 |
| `run_id` | FK AssistantRun | 所属轮次；不要绑 TaskRecord（会重派/克隆） |
| `session_id` | FK AssistantSession | 会话 |
| `play_id` | FK Play | 权限过滤 |
| `tool_name` | str | 工具名 |
| `tool_use_id` | str | journal `tool_call` 的调用身份；审批的唯一绑定 |
| `assistant_message_id` | FK AssistantMessage | 原始 `tool_use` 块所在消息；恢复时取原始参数 |
| `args_hash` | str | 对**校验/修复后** args 的 SHA-256；参数变化即失效 |
| `args_summary` | str | 脱敏/截断的展示参数；完整参数在 journal |
| `risk` | str | 决策风险 |
| `effect` | str | `cost / external / write / destructive / ...` |
| `stage` | str | 固定 `execution` |
| `status` | str | `PENDING / APPROVED / REJECTED / EXPIRED / CONSUMED / CANCELLED` |
| `scope` | str | P1-1 固定 `once` |
| `policy_fingerprint` | str | `policy_profile + tool_manifest_hash` 的 hash |
| `payer_id` | FK User | 付款方/审批人；BYO 下为 `session.user` |
| `requested_by` | FK User | 发起该轮的用户 |
| `reason` | str | 决策理由 |
| `requested_at` | datetime | 创建时间 |
| `expires_at` | datetime | 默认 15 分钟 |
| `decided_by` | FK User \| null | 审批人 |
| `decided_at` | datetime \| null | 决策时间 |
| `decision_reason` | str | 拒绝理由，回流模型 |
| `consumed_at` | datetime \| null | 开始执行时间（一次授权只尝试一次） |
| `resume_seq` | int \| null | `tool_call` / `approval_required` 的 journal seq |

唯一约束：`(run_id, tool_use_id)` 只允许一条审批。`args_hash` 用于恢复校验，不用于身份；同一 run 两次同参调用是两个 `tool_use_id`，各自审批。

`policy_fingerprint` 直接复用 P1-2 `RunSpec` 的 `policy_profile` 与 `tool_manifest_hash`（`run_spec.py:235-237`），不再维护独立 `policy_version` 整数。参数 hash 必须在 `ToolExecutor` 的 `_validate`/修复之后计算，不能沿用 `runner.py:826` 的执行前 hash。

### 3. 状态机与会话语义

`TaskStatus` 增加 `WAITING_APPROVAL`：

```text
RUNNING → WAITING_APPROVAL → RUNNING → SUCCESS
                           ↘ FAILED（过期/取消）
                           ↘ CANCELLED
```

审批状态：

```text
PENDING → APPROVED → CONSUMED
PENDING → REJECTED
PENDING → EXPIRED
PENDING → CANCELLED
APPROVED → CANCELLED（策略/权限/提案变化，未消费）
```

- `WAITING_APPROVAL` 不是终态，也**不是空闲**：释放 worker/lease，但不允许新轮次插队。
- `active_task(session)` 只返回 `PENDING / RUNNING / RETRYING`；新增 `waiting_task(session)` 返回 `WAITING_APPROVAL` 且有未过期审批的 task。
- 发消息：有 `waiting_task` → `409 approval_pending`，返回 `approval_id`，不创建新轮次。
- 取消：同时取消 active 与 waiting；waiting → 审批 `CANCELLED`，task `CANCELLED`。
- 过期：shared 用 Celery beat；local 在 list/approve/cancel/send/status 入口惰性判定；task → `FAILED`，审批 → `EXPIRED`。
- 无交互通道：`ask` 直接转 `deny`（`approval_unavailable`），不创建 15 分钟 pending。
- 审批通过后：`PENDING → APPROVED`（原子 CAS）→ 入队恢复 → `APPROVED → CONSUMED`（执行前 CAS）→ 调用工具；只执行被批准的 `tool_use_id`，继续原循环。执行不在 approve HTTP 请求内完成，执行失败也不回到 `APPROVED`。
- 拒绝：`PENDING → REJECTED` → 入队恢复；向模型返回 `approval_rejected` + `decision_reason`，由模型调整，不自动重试同一调用；任务不因拒绝直接 `FAILED`。
- 过期/取消：不恢复执行；任务 `FAILED`/`CANCELLED`，审批 `EXPIRED`/`CANCELLED`。
- 策略/权限/付款方/提案变化：未消费的 `PENDING/APPROVED` → `CANCELLED`，返回 `approval_policy_changed` / `approval_invalidated`。

### 4. 执行链路与 P1-2 恢复集成

P1-2 已经落地 `AssistantRun`、事件白名单、快照、lease；P1-1 必须直接接上，不能再用可空 `resume_cursor` 占位。

`ToolExecutor` 执行前（**每次 attempt，包括 fallback**）：

1. 校验/修复参数后计算 `args_hash`。
2. `PolicyEngine.decide(current, args, ...)`。
3. `allow` → 原样执行。
4. `deny` → 返回 `{"error": "policy_denied", "reason": ...}`，不执行。
5. `ask` → 返回 pause 信号（`approval_id`、`tool_use_id`、`args_hash`），runner 发 `approval_required`，任务转 `WAITING_APPROVAL`，结束本轮。

策略必须检查 `current`（fallback 后的工具名），不能只检查原始工具；否则 `primary → fallback` 可绕过审批。注册表回退同样要走策略。

审批通过后，恢复执行**只执行被批准的这一次工具调用**，然后继续原循环；审批不可跨 run、跨参数、跨 `tool_use_id` 复用。执行前重新检查 policy/payer/预算/play 权限，通过后先 CAS `APPROVED → CONSUMED` 再调用工具；一次授权只尝试一次，执行失败也不得复用。

#### 暂停与批次恢复（实现约束）

一次模型响应可能带多个 `tool_use`，审批暂停发生在批次中间，不能靠“重跑整个迭代”恢复：

- `_loop` 暂停时返回 `waiting_approval`；`_finish` 必须识别该 outcome：task → `WAITING_APPROVAL`、`completed_at` 保持空、`session.running_task` 清空、不写 `run_finished`、不跑成功沉淀，只写快照并释放 lease。
- 批准/拒绝后由 `_dispatch_turn` 重新入队；`run_assistant_turn` 在模型调用前检查是否存在 `APPROVED/REJECTED` 且未消费的审批。若有，进入批次恢复：以 `assistant_message_id` 定位原始消息（缺失时按 `tool_use_id` 在会话消息中查找），按原 `tool_use` 顺序处理。
- 批次恢复：已有 `tool_result` 的调用按 `tool_use_id` 复用（`lookup_tool_result`，不用 args_hash 当身份）；被批准调用从 assistant 消息的 `tool_use` 块取原始参数，重新校验/修复、重算 `args_hash` 并核对；其余兄弟调用重新过 policy：allow 执行、deny 生成 `policy_denied`、ask 再暂停（同一批次同时只挂一个 pending）。
- 批准只覆盖原工具名；fallback 到别的工具必须重新过 policy，不能沿用审批。
- 拒绝不执行：为被拒绝调用生成 `approval_rejected` + `decision_reason` 的 tool_result，未执行兄弟调用生成明确的未执行结果，保存 tool 消息并继续下一轮模型调用。
- 过期/取消不恢复执行；任务 `FAILED`/`CANCELLED`，悬空 `tool_use` 由 `_pair_tool_results` 在下一次历史构建时补齐。
- 审批表是状态权威，journal 是审计：`resume_state` 的审批视图必须合并 DB 中 `PENDING/APPROVED` 审批，不能只依赖 `approval_required/decided` 事件（事件写入前崩溃不能丢审批）。

P1-2 恢复集成：

- `run_journal.resume_run` 的状态白名单加入 `WAITING_APPROVAL`；对 `WAITING_APPROVAL` 与 `RUNNING` 的崩溃恢复都先看审批状态分流：`PENDING` → 不派发，任务转/保持 `WAITING_APPROVAL`；`APPROVED/REJECTED` → 派发恢复；`EXPIRED/CANCELLED` → 任务终态、不派发。崩溃在“批准后、派发前”时，`APPROVED` 记录必须能触发恢复。
- `resume_state` 的 `unknown_tools` 必须排除有 `PENDING/APPROVED` 审批的 `tool_use_id`；否则 `memory_record_save` 这类 `idempotent=True` 工具会被当作 `safe_retry_tools` **绕过审批直接重试**。
- 没有审批记录但未完成的 `confirmation_stage=execution` 调用（崩溃在 `tool_call` 与审批创建之间）不得走 safe retry：恢复时重新计算 policy，需要审批就补建 `PENDING` 并继续等待，deny 则生成 `policy_denied`。
- 恢复前校验 `args_hash`、`policy_fingerprint`、`payer_id`、play 权限、预算；不一致 → 审批作废，不落到 `RECOVERY_REQUIRED`。
- 审批恢复只执行被批准的调用；已完成的 `tool_result` 按 `tool_use_id` 复用（`lookup_tool_result`）；`find_completed_tool_result` 只用于原有非幂等恢复复用路径，不作为审批身份。
- 快照 `pending_approvals` 折叠改为：`approval_required` 加入 pending；`approval_decided(approved)` 进入 `approved_pending_consumption`；`approval_consumed` 移除。否则“批准后进程崩溃”无法恢复。
- 事件 payload 扩展：
  - `approval_required`：`approval_id / tool / tool_use_id / args_hash / risk / effect / reason / expires_at / policy_fingerprint`
  - `approval_decided`：`approval_id / decision / actor_id / reason`
  - 新增 `approval_consumed`：`approval_id / tool_use_id`

### 5. API

在 assistant 路由下新增：

- `GET /api/assistant/approvals/?status=pending`：待审批列表；返回 `tool / args_summary / risk / reason / expires_at / run_id / tool_use_id / can_approve`。
- `POST /api/assistant/approvals/{id}/approve`：批准；仅 CAS 决策并入队恢复，执行不在 HTTP 请求内完成。可选 `expected_args_hash` 做二次确认；服务端从审批绑定的 assistant 消息 `tool_use` 块取原始调用（journal 只有 hash/摘要），**不接受客户端传 args**。
- `POST /api/assistant/approvals/{id}/reject`：拒绝；`reason` ≤500 字，回流模型。
- `GET /api/assistant/runs/{run_id}/approvals/`：某轮审批历史。

权限：仅 `payer_id`（BYO 下为 `session.user`）可 approve/reject；`can_manage_play` 可查看/评论，不能批准花别人 API Key 的动作；管理员只读审计。

错误码：`approval_expired`、`approval_consumed`、`approval_not_pending`、`approval_policy_changed`、`approval_invalidated`、`approval_payer_mismatch`、`approval_pending`（发消息时）；非 payer 403，play 不可访问 404。

### 6. 与提案/信任的边界

- **内容写入**：继续用 `AssistantProposal`，不产生 `AssistantApproval`。
- **执行动作**：产生 `AssistantApproval`。
- **执行审批永不自动批准**：`PolicyEngine` 返回 `ask` 后只能由人批准；`should_auto_approve` 不作用于 `AssistantApproval`。
- **trust 只作用于内容提案**：`should_auto_approve` 显式排除 `ProposalKind.GENERATION`、`ProposalKind.SHOT_DELETE`、`effect in (cost, external)`、`risk == critical`；不再依赖“`request_generation` 没写 confidence”的偶然安全。
- **生成确认唯一**：`request_generation` 执行层 allow，确认由 GENERATION 提案 apply 承担；P1-1 不重复拦截生成。
- **无交互通道 fail-closed**：定时/批处理/系统触发的 run 不创建 pending，直接 `deny`。
- **只做 once**：P1-1 不提供 session/always 授权；永久授权需要存储、作用域、撤销三件套，留到后续。

## Non-goals

- 不做 MCP/扩展审批（P2-1）。
- 不做计划级审批（P1-3）。
- 不做角色权限矩阵 UI。
- 不改提案的 stale/apply 语义。
- 不造 shell 解析器/命令正则：本项目没有 shell 工具，策略按工具名 + manifest + args 做确定性决策。
- 不做 session/always 授权：P1-1 只提供 `once`，永久授权留到后续。
- 不做 classifier 自动放行：执行审批只能由人批准。

## Capabilities

- ADDED `assistant/policy`：工具策略决策、确认阶段、policy fingerprint。
- ADDED `assistant/approval`：执行审批模型、状态机、恢复。
- MODIFIED `assistant/tool-registry`：执行前接入策略，fallback/注册表回退同样过策略。
- MODIFIED `assistant/proposal`：明确“内容写入走提案、执行走审批”的边界。
- MODIFIED `assistant/trust-level`：执行审批不自动；trust 只作用于内容提案。
- MODIFIED `assistant/run-journal`：审批事件字段、快照折叠与恢复集成。

## Impact

- `apps/creation/assistant/tool_manifest.py`：`confirmation_stage` 与 40 工具逐项标注。
- `apps/creation/assistant/policy.py`：`PolicyEngine`、`PolicyDecision`、`policy_fingerprint`。
- `apps/creation/assistant/models.py`：新增 `AssistantApproval`。
- `apps/creation/models/operations.py`：`TaskStatus.WAITING_APPROVAL`。
- `apps/creation/assistant/resilience.py`：`ToolExecutor` 每次 attempt 过策略，ask 返回 pause 信号。
- `apps/creation/assistant/runner.py`：pause 处理、`_finish` 等待分支、批次恢复、校验后 args_hash、审批事件。
- `apps/creation/assistant/run_journal.py`：`resume_run` 接受 WAITING_APPROVAL、排除已审批的 unknown tools、快照 approved_pending_consumption、事件 payload。
- `apps/creation/assistant/views.py`、`urls.py`、`serializers.py`：审批 API、`active_task/waiting_task`、发消息/取消/状态语义。
- 新迁移（审批表 + 状态选择）。
- `docs/API.md`：审批端点、状态、错误码。
- 前端契约：已迁移至 `shortplayweb` `frontend-policy-approvals-consumption`（2026-12-02）；本变更只定义 API。

## Acceptance

- [ ] 只读工具不产生审批，直接执行。
- [ ] `request_generation` 执行层 allow，只创建 GENERATION 提案；apply 前不扣费、不派发；不产生执行审批。
- [ ] `propose_shot_delete` 执行层 allow；apply 由提案/trust 管，`SHOT_DELETE` 不自动 apply。
- [ ] `memory_save` / `memory_record_save` / `inspiration_save` 产生 `PENDING` 审批；未批准不写库。
- [ ] 审批绑定 `run_id + tool_use_id + 校验后 args_hash + policy_fingerprint + payer_id`；参数/策略/付款方变化后旧审批不可用；执行前置 `CONSUMED`，失败不复用。
- [ ] 同一 run 同参两次调用是两个 `tool_use_id`，各自审批，不互相复用。
- [ ] 无交互通道的 ask 立即 `deny`（`approval_unavailable`），不创建 15 分钟 pending。
- [ ] 超时自动 `EXPIRED`，task `FAILED` 且不执行。
- [ ] 拒绝后模型收到 `approval_rejected` + `decision_reason` 并能继续/收敛。
- [ ] 等待中发消息返回 `409 approval_pending`；cancel 同时取消等待与审批；状态接口暴露 `pending_approval`。
- [ ] 暂停不写 `run_finished`、不跑成功沉淀；多 `tool_use` 批次恢复不重跑已完成兄弟调用，拒绝后可继续收敛。
- [ ] P1-2 恢复：`WAITING_APPROVAL` 可恢复；`PENDING` 不派发；idempotent 工具未批准不自动重试；已批准未消费可恢复；已完成不重放；崩溃窗口不绕过审批。
- [ ] 执行审批永不自动批准；critical 工具即使信任分足够也不自动。
- [ ] 审批事件只进 journal，模型只看到派生 tool result。

## Risks

| 风险 | 缓解 |
|------|------|
| 等待审批导致任务悬挂 | `expires_at` + 定时/惰性清扫 + 明确终态 |
| 参数哈希被绕过/漂移 | 对校验/修复后参数做规范化 JSON 哈希；恢复时重算校验 |
| 同一 run 同参调用撞审批 | 绑 `tool_use_id`，不绑 `args_hash` 身份 |
| 审批重放 | 单次 `CONSUMED` + run/tool_use_id 绑定 + policy_fingerprint |
| P1-2 恢复绕过审批 | `resume_state` 排除有审批的 tool_use_id；idempotent 工具不得自动重试；崩溃窗口重算 policy |
| 批次恢复重跑/漏跑兄弟调用 | 按 `tool_use_id` 复用已完成结果；只执行被批准调用；其余重新过 policy |
| 策略变更后旧审批复用 | `policy_fingerprint` 校验；不一致作废并返回 `approval_policy_changed` |
| 付款方/审批人错位 | `payer_id` + 统一 `resolve_payer`；`can_manage_play` 只读 |
| 等待态被当成空闲 | `active_task` 排除 WAITING_APPROVAL；新增 `waiting_task`；发消息 409 |
| 迁移影响现有任务 | 新状态只追加，不改既有枚举值；迁移可回滚 |
| 审批疲劳 | 低风险 none/allow；只对直接写/外部/高风险 ask；不做 session/always |

## Dependencies

- P0-1 工具清单（category/risk/requires_confirmation）。
- P1-2 事件日志、快照、lease、`tool_use_id`（硬依赖；不再使用可空 `resume_cursor`）。
- 付款方解析：billing gate、AI Gateway 凭证、审批三处共用 `resolve_payer`（P1-1 至少绑定，不要求本次重写计费）。
