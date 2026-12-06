# assistant/approval Specification

## Purpose

执行审批能力：副作作用工具（直接写、外部调用、元工具）在执行前须经用户或信任策略批准。以 `AssistantApproval` 为载体，与内容提案（`AssistantProposal`）双通道并存：提案解决"内容是否正确"，审批解决"这个动作现在要不要执行"。等待审批的任务处于 `WAITING_APPROVAL` 等待态，批准后从原 tool_use 批次恢复同一 run；审批不可见时 fail-closed。

## Requirements

### Requirement: 执行审批实体

系统 SHALL 提供 `AssistantApproval` 实体，记录 `run_id / session_id / play_id / tool_name / tool_use_id / assistant_message_id / args_hash / args_summary / risk / effect / stage / status / scope / policy_fingerprint / payer_id / requested_by / reason / requested_at / expires_at / decided_by / decided_at / decision_reason / consumed_at / resume_seq`。审批 SHALL 绑定 `(run_id, tool_use_id)`；同一调用只允许一条审批。`assistant_message_id` SHALL 指向原始 `tool_use` 块所在消息，恢复时从该消息取原始参数并重新校验。`args_hash` SHALL 对校验/修复后的参数计算，用于恢复校验，不用于身份。`policy_fingerprint` SHALL 来自 RunSpec 的 `policy_profile + tool_manifest_hash`。`payer_id` SHALL 记录付款方，审批权限绑定它。

#### Scenario: 创建待审批

- **WHEN** 策略引擎返回 `ask`
- **THEN** 系统创建 `PENDING` 审批，记录 `tool_use_id`、校验后参数 hash、policy fingerprint、payer 与过期时间

#### Scenario: 同参两次调用各自审批

- **WHEN** 同一 run 内同一工具以相同参数调用两次
- **THEN** 两次调用是两个 `tool_use_id`，各自创建审批，不互相复用

#### Scenario: 参数或策略变化后旧审批失效

- **WHEN** 参数 hash、`policy_fingerprint` 或 `payer_id` 与审批记录不一致
- **THEN** 旧审批不可用，必须重新审批

#### Scenario: 过期

- **WHEN** 审批超过 `expires_at` 未被处理
- **THEN** 状态转为 `EXPIRED`，任务失败，工具不执行

#### Scenario: 取消

- **WHEN** 会话被取消、play 被删除或权限被收回
- **THEN** 未消费的 `PENDING/APPROVED` 审批转为 `CANCELLED`，工具不执行

### Requirement: 等待与恢复

系统 SHALL 支持 `TaskStatus.WAITING_APPROVAL`。进入等待时 SHALL 释放 worker/lease 并发 `approval_required` 事件；`WAITING_APPROVAL` SHALL NOT 被视为终态或空闲，`active_task` 不返回它，新增 `waiting_task` 识别它。等待期间发消息 SHALL 返回 `409 approval_pending`，不得创建新轮次。批准后 SHALL 只执行被批准的 `tool_use_id` 并置 `CONSUMED`，拒绝后 SHALL 向模型返回 `approval_rejected` + `decision_reason` 并允许其调整。无交互通道的 ask SHALL 立即 deny（`approval_unavailable`），不得创建 pending。恢复 SHALL NOT 重复执行已完成的工具调用，也 SHALL NOT 让未批准的 idempotent 工具走 safe retry。

#### Scenario: 未批准不执行

- **WHEN** 直接写工具进入 `WAITING_APPROVAL`
- **THEN** 不写库、不扣费、不派发任务

#### Scenario: 等待中不允许新轮次

- **WHEN** 会话存在未过期的 `WAITING_APPROVAL`
- **THEN** 发送消息返回 `409 approval_pending`，不创建新 run

#### Scenario: 批准后只执行一次

- **WHEN** 用户批准待审批
- **THEN** 恢复时执行前 CAS `APPROVED → CONSUMED` 再调用工具；执行失败也不回到 `APPROVED`，不可重放

#### Scenario: 拒绝后可收敛

- **WHEN** 用户拒绝待审批
- **THEN** 系统入队恢复，模型收到 `approval_rejected` 与拒绝理由，本轮可继续或结束；任务不因拒绝直接 FAILED

#### Scenario: 暂停不结束轮次

- **WHEN** `ask` 发生在一条 assistant 消息的多个 `tool_use` 中间
- **THEN** 任务进入 `WAITING_APPROVAL`，不写 `run_finished`，不跑成功沉淀，已完成的兄弟调用结果保留

#### Scenario: 批次恢复不重跑

- **WHEN** 批准后恢复多工具批次
- **THEN** 已有结果的兄弟调用按 `tool_use_id` 复用，只执行被批准调用；其他兄弟重新过 policy，ask 可再次暂停

#### Scenario: 过期或取消不恢复

- **WHEN** 审批过期或任务被取消
- **THEN** 不执行工具，任务进入 `FAILED`/`CANCELLED`，悬空 `tool_use` 由历史修复补齐

#### Scenario: 无交互通道 fail-closed

- **WHEN** 定时/批处理/系统触发的 run 遇到 `ask`
- **THEN** 策略直接返回 deny（`approval_unavailable`），不创建 pending

#### Scenario: 恢复不绕过审批

- **WHEN** run 处于 `WAITING_APPROVAL` 且存在 `PENDING/APPROVED` 审批
- **THEN** P1-2 恢复不得把对应 `tool_use_id` 当作 unknown/idempotent safe retry 直接执行；`PENDING` 不派发，`APPROVED/REJECTED` 才派发恢复

#### Scenario: 审批记录缺失也不放行

- **WHEN** 未完成的 `confirmation_stage=execution` 调用没有审批记录（崩溃在 tool_call 与审批创建之间）
- **THEN** 恢复时重新计算 policy；需要审批则补建 `PENDING` 并等待，deny 则返回 `policy_denied`，不得 safe retry

#### Scenario: 恢复不重复副作用

- **WHEN** 运行在工具执行后崩溃并恢复
- **THEN** 已完成的工具调用不重复执行；已批准未消费的调用可恢复执行一次

### Requirement: 审批权限与自动批准

approve/reject SHALL 仅允许 `payer_id`（BYO 下为 `session.user`）执行；`can_manage_play` SHALL 只读查看/评论，不得批准花别人 API Key 的动作；管理员 SHALL 只读审计。执行审批 SHALL NOT 由 trust/classifier 自动批准；`should_auto_approve` SHALL 只作用于内容提案，并显式排除 `GENERATION`、`SHOT_DELETE`、`cost`、`external`、`critical`。审批事件 SHALL 只写 journal，模型只看到派生 tool result。

#### Scenario: 非付款方审批被拒

- **WHEN** 非 `payer_id` 用户调用 approve/reject
- **THEN** 返回 403，审批保持 `PENDING`

#### Scenario: 执行审批不自动

- **WHEN** 策略返回 `ask`
- **THEN** 只能由人批准；trust 分、classifier 或同轮信任策略不得把审批置为 `APPROVED`

#### Scenario: 自动 apply 排除付费/关键提案

- **WHEN** `should_auto_approve` 评估 `GENERATION`、`SHOT_DELETE`、cost/external 或 critical 提案
- **THEN** 返回 false，必须人工 apply

#### Scenario: 审批事件不进模型上下文

- **WHEN** 审批创建、决策或消费
- **THEN** 事件只写 `AssistantRunEvent`，模型只看到 `approval_rejected` / `approval_expired` / `policy_denied` 等 tool result
