# Tasks

## 1. Manifest 与策略引擎

- [x] 1.1 `ToolManifest` 增加 `confirmation_stage`，未声明时按类别推导
- [x] 1.2 为 40 个内置工具标注 stage；`request_generation`/`propose_*` = `proposal_apply`，memory/inspiration 直接写 = `execution`，只读 = `none`
- [x] 1.3 新增 `apps/creation/assistant/policy.py`：`PolicyDecision` + `PolicyEngine.decide(tool, args, ...)`
- [x] 1.4 实现决策顺序：显式 deny → 未登记 deny → `proposal_apply` allow → 有 allowlist 且不匹配 deny → `execution` ask → `none` allow；无 allowlist 的外部工具（`chain_tools`）走 ask
- [x] 1.5 `policy_fingerprint`：复用 RunSpec 的 `policy_profile + tool_manifest_hash`
- [x] 1.6 `web_fetch` host allowlist、`chain_tools` 逐步、`load_skill` tools.py 的 args-aware 判定
- [x] 1.7 单测：只读 allow、提案/生成 allow、直接写 ask、白名单 allow/deny、未知 deny、critical 直接执行 ask

## 2. 审批模型

- [x] 2.1 `AssistantApproval` 模型与字段（run/tool_use_id/args_hash/args_summary/policy_fingerprint/payer_id/...）
- [x] 2.2 唯一约束 `(run, tool_use_id)`；索引 `(session, status, expires_at)`
- [x] 2.3 迁移（新表 + 状态选择）
- [x] 2.4 `args_hash` 对校验/修复后参数计算，和 journal 同算法
- [x] 2.5 状态 CAS：PENDING→APPROVED/REJECTED/EXPIRED/CANCELLED；APPROVED→CONSUMED/CANCELLED
- [x] 2.6 单测：同 run 同参两次调用各自审批、参数变化失效、重复审批 409

## 3. 任务与会话语义

- [x] 3.1 `TaskStatus.WAITING_APPROVAL`
- [x] 3.2 `active_task` 排除 WAITING_APPROVAL；新增 `waiting_task`
- [x] 3.3 发消息：waiting_task → 409 `approval_pending`
- [x] 3.4 cancel 同时取消 active/waiting；审批 → CANCELLED
- [x] 3.5 过期清扫：shared Celery task/beat 示例；local 入口惰性判定；task FAILED + approval EXPIRED
- [x] 3.6 无交互通道：ask → deny `approval_unavailable`，不创建 pending
- [x] 3.7 状态接口返回 `pending_approval`
- [x] 3.8 单测：等待中发消息/取消/过期/无通道

## 4. 执行链路

- [x] 4.1 `ToolExecutor` 每次 attempt（含 fallback）执行 PolicyEngine
- [x] 4.2 校验/修复后计算 args_hash；ask 返回 pause 信号
- [x] 4.3 allow 原样执行；deny 返回 `policy_denied`
- [x] 4.4 ask 创建/复用审批、task WAITING_APPROVAL、发 `approval_required`、结束本轮
- [x] 4.5 恢复入口只执行被批准的 `tool_use_id`，执行前重查 policy/payer/预算/权限
- [x] 4.6 执行前 CAS `APPROVED → CONSUMED`（一次授权只尝试一次，失败不复用）；拒绝返回 `approval_rejected` + reason
- [x] 4.7 单测：fallback 不能绕过、同参两次、拒绝后收敛、消费后不可重放
- [x] 4.8 `_finish` 识别 `waiting_approval`：task WAITING_APPROVAL、不写 run_finished、不跑成功沉淀、释放 lease
- [x] 4.9 批次恢复：按 `assistant_message_id`/`tool_use_id` 定位原批次，复用已完成结果，只执行被批准调用，兄弟调用重新过 policy
- [x] 4.10 拒绝恢复：生成 `approval_rejected` 结果并继续模型循环；过期/取消不恢复
- [x] 4.11 单测：多 tool_use 批次暂停/恢复、拒绝后模型可调整、已执行兄弟不重跑

## 5. P1-2 恢复集成

- [x] 5.1 `run_journal.resume_run` 接受 WAITING_APPROVAL；WAITING_APPROVAL/RUNNING 崩溃恢复先按审批状态分流（PENDING 不派发/APPROVED 或 REJECTED 派发/EXPIRED 或 CANCELLED 终态）
- [x] 5.2 `resume_state` 排除有 PENDING/APPROVED/REJECTED 审批的 tool_use_id，禁止 idempotent 自动重试绕过
- [x] 5.3 恢复前/执行前校验 args_hash/policy_fingerprint/payer/play/预算；不一致审批作废
- [x] 5.4 快照折叠：pending → approved_pending_consumption → consumed；DB 审批为状态权威
- [x] 5.5 事件 payload：approval_required/decided/consumed 字段扩展
- [x] 5.6 单测：idempotent 工具等待审批时恢复不执行、批准后恢复、已完成不重放、策略变化失效
- [x] 5.7 无审批记录的未完成 execution 调用：恢复时重算 policy，补建 pending 或生成 policy_denied，不走 safe retry
- [x] 5.8 单测：崩溃在 tool_call 与审批创建之间不绕过审批；DB 有审批但事件缺失仍能恢复

## 6. API

- [x] 6.1 `GET /api/assistant/approvals/?status=pending`
- [x] 6.2 `POST /api/assistant/approvals/{id}/approve`（可选 `expected_args_hash`）
- [x] 6.3 `POST /api/assistant/approvals/{id}/reject`（`reason`）
- [x] 6.4 `GET /api/assistant/runs/{run_id}/approvals/`
- [x] 6.5 权限：payer only；`can_manage_play` 只读；admin 审计
- [x] 6.6 串行化：字段、状态、错误码（`approval_expired/consumed/not_pending/policy_changed/invalidated/payer_mismatch/pending`）
- [x] 6.7 单测：非 payer 403、过期/消费 409、重复 approve 只成功一次

## 7. 信任边界

- [x] 7.1 执行审批永不自动；trust 只作用于内容提案
- [x] 7.2 `should_auto_approve` 排除 GENERATION/SHOT_DELETE/cost/external/critical
- [x] 7.3 payer 解析统一：审批与助手计费闸共用 `resolve_payer`（credentials 仍按 agent 属主凭证解析）
- [x] 7.4 单测：GENERATION 不自动 apply、critical 不自动、payer 不一致拒绝

## 8. 文档与回归

- [x] 8.1 `docs/API.md`：审批端点、状态、错误码
- [x] 8.3 更新 policy/approval spec 与 proposal
- [x] 8.4 回归：现有提案/信任/registry/journal 测试全绿（全量 apps.creation 1697 tests OK，2026-11-30）

> 原 8.2 前端审批 UI 已迁移至 `shortplayweb` 仓库 `frontend-policy-approvals-consumption`（2026-12-02）；本仓不再保留前端任务。
