# Proposal: 计费结算接线补全（assistant 对账 / cancel 对账 / retry 过闸 / 崩溃清扫）

> ❄️ **冻结（2026-12-07），标「shared 暴露前必修」**：本变更所修 6 条路径全部仅在 shared 模式（ENABLE_BILLING_HOLD=True）触发；MVP 跑 local 模式不受影响，故不进 MVP。任何 shared 部署/对外暴露之前本变更必须先实施。见 D-032。

> 状态：2026-12-05 立项。来源：B 级安全面定向核查（spec-review-process 追溯分级）发现计费面 4 个 blocking。
> 本变更只修既有路径的接线完整性，不改计费语义、不改结算内核（wallet.py 的 hold/settle/refund 已验证正确）。

## Why

计费闸（dispatch_gate 预扣 + `_billing_settle` 终态对账）在 pipeline 路径接线完整，但至少四条已知路径绕过了对账/闸，全部在 shared 模式（ENABLE_BILLING_HOLD=True）可直接触发（同类扫描以 tasks 5.1 结果为准，可能继续发现新路径）：

1. **assistant 预扣永不结算**：`assistant/views.py` 的 `_assistant_billing_gate` 创建 ACTIVE hold，但 `assistant/runner.py` 的 `_finish` 只更新 TaskRecord 状态、从不调用对账。每条 assistant 消息的预扣悬挂 24h（等 `expire_stale_holds` 兜底），连续对话把余额冻结到 402。assistant 的三条取消路径（consumers interrupt、views cancel、approvals 过期）同样绕过对账。
2. **API cancel 端点不对账**：`views/operations.py` 的 `cancel` 直接置 CANCELLED，不调 `_billing_settle_safe`（tasks.py `_mark_cancelled` 有对账）。
3. **retry_failed 绕过计费闸**：`views/operations.py` 新建 TaskRecord 直接 `send_task`，不占槽位、不预扣 → 免费执行 + 突破并发上限；且复制的 input_summary 带旧 `billing_hold`，会对已结算 hold 误对账。
4. **worker 崩溃 RUNNING 悬挂无清扫**：worker hard-kill 后 TaskRecord 永久 RUNNING，hold 只能等 24h expire；且 `expire_stale_holds` 的 beat schedule 未默认注册（settings.py 无 CELERY_BEAT_SCHEDULE），兜底可能根本没跑。

fresh-eyes 审查补充确认的同型路径（必须一并修复，不能依赖事后扫描）：
5. **assistant `resume_run`**（`assistant/run_journal.py:800-916`，暴露于 `POST /api/assistant/runs/{id}/resume/`）：FAILED/RECOVERY_REQUIRED/RUNNING(无租约)/WAITING_APPROVAL 的 record 被置回 PENDING 并直接 `_dispatch_turn`→`send_task`，不过 `_billing_gate`、不剥旧 `billing_hold`。FAILED 记录已被对账（hold 已 refund 终态），resume 重新执行产生新成本但无新 hold → **用户免费跑**。
6. **pipeline `resume_adaptation`**（`pipeline/novel_adaptation.py:166-178`）：FAILED 的 NOVEL_ADAPT 记录直接 `status=PENDING; save; send_task`，不过 `_billing_gate`、不剥旧 `billing_hold`。同型问题。

根因与既有复盘一致（RC-1 接线漂移 / R5 状态接线不完整）：结算内核正确，**接线**缺了多条边。

## What Changes

- **assistant 对账接线**：runner `_finish` 在状态更新后调用 `_billing_settle_safe(record)`（复用 tasks.py 既有原语，幂等）；consumers interrupt、views cancel、approvals 过期三条路径同样补对账。对账失败只记日志不影响终态（沿用既有语义）。
- **cancel 端点对账**：`operations.py cancel` 在状态置 CANCELLED 后调 `_billing_settle_safe`。
- **retry_failed 过闸**：重派改为创建后显式调 `_billing_gate`，占槽位、预扣；`input_summary` 剥掉旧 `billing_hold` 再写 `retry_of`。RECOVERY_REQUIRED 仍不走此入口。
- **resume 路径过闸**：assistant `resume_run` 与 pipeline `resume_adaptation` 在置回 PENDING 重发前重新过 `_billing_gate`（旧 hold 已终态则新建 hold；剥掉旧 `billing_hold` 键）；拒绝则不重发并置 FAILED。
- **RUNNING 超时清扫**：worker 执行期对 TaskRecord 周期心跳（推进 `updated_at`），sweeper 只清扫「超时且心跳停止」的 RUNNING 记录（置 FAILED + 对账），不误杀长渲染；并注册默认 `CELERY_BEAT_SCHEDULE`（expire_stale_holds + sweeper）；local 模式由既有死租约回收覆盖，不新增 local 行为。
- **测试**：每条路径一条回归（assistant 轮次 SUCCESS/FAILED/CANCELLED 对账、cancel 端点退款、retry_failed 过闸 + 旧 hold 剥离、RUNNING 超时清扫），shared 模式（ENABLE_BILLING_HOLD=True）断言 hold 终态与钱包余额。
- **R9 同类扫描**：全仓 `send_task`/`apply_async`/`.delay(` 调用点逐一核对是否过闸；全仓直接 `.update(status=<终态>)` 的 TaskRecord 写点逐一核对是否对账。结果写进 tasks。

## Non-goals

- 不改结算内核（hold/settle/refund 的幂等与 select_for_update 已验证正确）。
- 不改估算逻辑、不改 CostRecord 写入路径（F5 `_record_cost` 失败只 log 属已知 non-blocking，另议）。
- 不引入新的计费语义/价格/限额；不改变 local 模式行为（local 本就 ENABLE_BILLING_HOLD=False，无 hold 可悬挂）。
- 前端无契约变化（错误前缀、端点形状不变）。

## Impact

- `apps/creation/assistant/runner.py`：`_finish` 补对账（`if not waiting` 分支内）。
- `apps/creation/assistant/consumers.py`（interrupt 的 PENDING 分支）/ `views.py`（cancel）/ `approvals.py`（`_fail_waiting_task`）：终态补对账。
- `apps/creation/assistant/run_journal.py`（`resume_run`）/ `apps/creation/pipeline/novel_adaptation.py`（`resume_adaptation`）：重发前过 `_billing_gate` + 剥旧 hold。
- `apps/creation/views/operations.py`：cancel 补对账；retry_failed 过闸 + 剥旧 hold。
- `apps/creation/tasks.py` / `apps/creation/pipeline/dispatcher.py` / `apps/billing/services/`：worker 心跳 + sweeper；复用既有原语。
- `application/settings.py` / `conf/env.example.py`：beat schedule 注册。
- 测试：`apps/creation/tests/` 或 `apps/billing/tests/` 新增回归；全量 `manage.py test apps` 须 exit 0。

## Acceptance

- shared 模式下 assistant 消息 SUCCESS/FAILED/CANCELLED 后，对应 hold 在轮次结束时即 settle/refund（不等 24h expire）；WAITING_APPROVAL 轮次不发生任何对账流水、hold 保持 ACTIVE；钱包余额不被悬挂 hold 冻结。
- POST task-records/{id}/cancel/ 后，该任务的 hold 立即退款。
- POST task-records/{id}/retry-failed/ 经计费闸（余额不足/槽位满被拒，FAILED + 前缀文案），不免费执行；新记录 input_summary 不含旧 billing_hold。
- POST assistant/runs/{id}/resume/ 与 pipeline 恢复路径重发前过计费闸；不免费执行、不复用旧 hold。
- worker 崩溃后心跳停止且超时的 RUNNING 任务被 sweeper 置 FAILED 并对账；正常长渲染（心跳推进中）不被误杀；beat schedule 默认注册（shared）。
- `quality_gate --runtime` 0 error；`openspec validate --all --strict` 通过；全量测试 exit 0。
