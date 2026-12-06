# Design: 计费结算接线补全

> Fresh-eyes 审查记录（SPEC-005）：2026-12-05 由独立 spec-reviewer agent 审查（作者未参与自审），结论 BLOCK（3 blocking / 5 non-blocking）。修复明细：
> - B1（WAITING_APPROVAL 误对账）→ D2 改为「对账必须在 `if not waiting` 分支内」；tasks 1.1 同步。
> - B2（sweeper 用 updated_at 误杀长渲染）→ D5 改为「心跳 + 清扫」，判定含「无心跳更新」；spec Scenario、tasks 4.x 同步。
> - B3（遗漏 resume_run / resume_adaptation 两条绕过路径）→ proposal Why 补 5/6、新增 D7、spec 加 resume 过闸 Scenario、tasks 加第 3.5 节。
> - N1（consumers interrupt 两分支职责）→ D2 已写明 PENDING 由 consumers 对账、RUNNING 交 `_finish`；tasks 1.2 同步。
> - N2（审批过期语义）→ D2 已写明「审批过期/拒绝 = 失败整额退回」。
> - N3（sweeper 测试需心跳夹具）→ tasks 4.3 补「心跳推进不误杀」用例。
> - N4（ledger 登记）→ tasks 5.2 补 resume 链路与心跳。
> - N5（绝对化断言与现状冲突）→ spec 「接线完整性」首条改为经 D7 修复后成立，并注明例外以 tasks 5.1 扫描为准。

## 1. 目标与边界

只补**接线**，不动内核。结算内核（`apps/billing/services/wallet.py` 的 hold/settle/refund + select_for_update + 幂等）已被既有测试验证正确；本变更把四条绕过对账/闸的路径接到既有原语上。

不变：计费语义、价格、限额、CostRecord 写入时机（成功才写）、local 模式行为（无 hold）。
新增：四条路径的对账/过闸接线 + RUNNING 超时清扫 + beat 注册。

## 2. 决策

### D1 对账复用既有原语，不新造

`apps/creation/tasks.py::_billing_settle_safe(record)`（158-165）已是幂等、异常安全的对账入口（内部调 `dispatcher._billing_settle`，从 `input_summary["billing_hold"]` 读 entry_id，缺失/已终态 no-op）。所有补接线的终态路径统一调它，不在各处重写对账逻辑。

被否决的替代：
- **在 runner 里重写对账**：runner._finish 与 tasks._finish 已是两套，再抄一份对账会制造第三处漂移源；复用 tasks 的原语保持一致。
- **改 dispatcher._billing_settle 的读取来源**：hold 写 input_summary 是既有零迁移约定，不动。

### D2 assistant 对账挂点

`assistant/runner.py::_finish`（1272）的对账调用**必须放在 `if not waiting:` 分支内**（与 eval_hooks 同级，见 1295 行既有 `if not waiting:` 块），**不是**函数尾部无条件调用。理由：
- `_billing_settle`（dispatcher.py:156-191）按 `record.status` 分支：SUCCESS 走 `TaskOutcome.success` 多退少补，**其它一切状态（含 WAITING_APPROVAL）走 `TaskOutcome.failure` 整额退款**。WAITING_APPROVAL 路径在 `_finish` 里也会继续走完函数（waiting 分支仅跳过 eval/learn，前面的 status update 已发生）——若无条件对账，进入 waiting 的轮次会被当作 failure 整额退款，与「hold 保持 ACTIVE 直到 approve/reject」直接矛盾，是资金错误。
- 放在 `if not waiting:` 块内：此时 `record.status` 已是真实终态（SUCCESS/FAILED/CANCELLED），`record.cost` 已由 gateway `_record_cost` 累计（成功路径），对账拿到正确 actual；waiting 路径不调对账，hold 保持 ACTIVE。
- 对账失败只记日志不影响终态（`_billing_settle` 内部 try/except + 幂等），与 pipeline 语义一致。

三条取消路径的挂点按分支区分：
- **consumers.py interrupt**：PENDING 被打断的分支（worker 不会跑到 `_finish`）由 consumers 在置 CANCELLED 后调 `_billing_settle_safe`；RUNNING 被打断的分支 worker 仍会走到 `_finish` 收尾，对账交给 `_finish`（D2 修复后自然覆盖），consumers 不重复调（幂等但浪费）。
- **views.py cancel action**：置 CANCELLED 后调 `_billing_settle_safe`（该路径 worker 不在跑，无 `_finish` 兜底）。
- **approvals.py `_fail_waiting_task`**：WAITING_APPROVAL 置 FAILED 后调 `_billing_settle_safe`，语义 = 失败整额退回（审批过期/拒绝 = 用户未消费）。

### D3 cancel 端点对账

`operations.py::cancel` 在两个 `.update(status=CANCELLED)` 分支之后、返回之前调 `_billing_settle_safe(record)`。注意 record 需先 `refresh_from_db(fields=["status"])` 确保对账读到 CANCELLED 终态（`_billing_settle` 按 record.status 分 success/failure 分支）。

### D4 retry_failed 过闸

`operations.py::retry_failed` 当前直接 `TaskRecord.objects.create + send_task`，绕过 `_billing_gate`。修复：
1. 创建新记录时 `input_summary` 剥掉旧 `billing_hold`（旧 hold 已终态，不复用），只保留 `retry_of` 等审计键。
2. 创建后显式调用 `dispatcher._billing_gate(new_record, record.task_type, play)`：
   - 返回 None（拒绝）→ 新记录已置 FAILED + error_message 前缀，直接返回 409/402 语义对应的失败响应（前端按 error_message 前缀识别）。
   - 返回非 None → 正常 `send_task`。
- 不重走 `dispatch_task` 全量（它会新建 TaskRecord，retry 需要自己控制 input_summary 的 retry_of 关联）。

被否决的替代：
- **retry 复用旧 hold**：旧 hold 已终态（FAILED 任务在 `_finish` 已 refund），复用会双重结算。
- **retry 不剥旧 billing_hold**：`_billing_settle` 会拿旧 entry_id 对已终态 hold 再操作——settle/refund 虽幂等，但语义错误（新任务的成本记到旧 hold 上）。

### D5 RUNNING 超时清扫（心跳驱动，不误杀长渲染）

worker hard-kill 后 TaskRecord 永久 RUNNING（`_finish` 永不执行），hold 悬挂。

**关键事实约束（fresh-eyes B2 证据）**：`TaskRecord.updated_at` 是 `auto_now=True`（models/operations.py:88），auto_now 仅在 `Model.save()` 时刷新；`_mark_running` 用 `QuerySet.update()` 不触发 auto_now；run_journal 心跳只写 `AssistantRun.lease_expires_at` 不碰 TaskRecord；`record.cost` 的 save 只在 LLM/IMAGE/TTS 成功调用时发生。VIDEO_COMPOSE/RENDITION/PREVIEW_RENDER 等长渲染任务在等 provider 回调期间 30min+ 无任何 save → `updated_at` 停留在 RUNNING 起始时刻。**因此 sweeper 不能用 `updated_at < now - 固定阈值` 判定——会误杀正常长渲染并触发退款（用户视频已生成但钱被退了）。**

方案：**心跳 + 清扫**两层。

1. **worker 心跳**：shared worker 执行 RUNNING 任务期间周期 `TaskRecord.objects.filter(pk=...).update(updated_at=timezone.now())`（或 `record.save(update_fields=["updated_at"])`），心跳间隔远小于清扫阈值（如 60s 心跳 / 15min 阈值）。长渲染任务因心跳持续推进 updated_at，不会被误杀；只有真正崩溃（心跳停止）的 RUNNING 才被清扫。心跳实现放在 tasks.py 执行循环的既有租约/迭代点，不新增线程。
2. **sweeper**：`status=RUNNING 且 updated_at < now - sweep_timeout`（默认 15min，进 settings/env.example）的 TaskRecord 置 FAILED 并调 `_billing_settle_safe`。判定条件从「超过超时阈值」细化为「超过阈值且期间无心跳更新」——有即有心跳在推进，不满足清扫条件。
3. **shared（Celery）**：注册默认 beat schedule，`expire_stale_holds`（每 15min，`apps/billing/tasks/expire_holds.py` 已存在，缺的是注册）+ sweeper（每 15min）。
4. **local（run_local_worker）**：既有死租约回收已把超时任务置 RECOVERY_REQUIRED（`run_local_worker._reclaim_expired`），由恢复流程处理；本变更不新增 local 行为，只确保 RECOVERY_REQUIRED 记录若被最终放弃也有对账出口（confirm_recovery 走 retry 路径会过闸）。

被否决的替代：
- **只看 updated_at 不加心跳**：误杀长渲染（见上）。
- **只做 expire_stale_holds 不加 sweeper**：hold 回收了但 TaskRecord 永久 RUNNING，前端一直显示"生成中"，且 expire 只释放资金不收敛任务状态。
- **按 task_type 区分阈值（render 6h+）**：仍可能误杀超长任务，且阈值调参变成新的漂移源；心跳是根因解。
- **local 也加 beat**：local 无 Celery beat，用既有死租约机制，不引入新调度。

### D6 R9 同类扫描范围

- 全仓 `send_task(` / `apply_async` / `.delay(` 调用点：确认每个付费任务类型的派发都过 `_billing_gate`（直接或间接经 dispatch_task）。
- 全仓直接 `.update(status=TaskStatus.<终态>)` 或 `.save` 置终态的 TaskRecord 写点：确认每个终态都有 `_billing_settle_safe` 或等效对账。
- 全仓「复用旧 record 置回 PENDING 重发」的路径（resume_run、resume_adaptation 及同类）：确认重发前重新过 `_billing_gate` 且剥掉旧 `billing_hold`。
- 扫描结果（哪些已覆盖、哪些是本次修复点、哪些是 local-only 无 hold 的合法旁路）写进 tasks.md。

### D7 resume 路径过闸（fresh-eyes B3）

两条「复用旧 record 置回 PENDING 重发」路径与 retry_failed 同型，必须过闸 + 剥旧 hold：

- **assistant `resume_run`**（run_journal.py:800-916 的 dispatch 分支，905-915）：在 `update(status=PENDING)` 成功且 `transaction.on_commit` 派发之前：
  1. 从 `record.input_summary` 剥掉旧 `billing_hold`（FAILED/已终态记录的 hold 已被对账，不能复用）。
  2. 调 `dispatcher._billing_gate(record, record.task_type, play)` 重新估算 + 预扣，新 hold 写入 `input_summary["billing_hold"]`。
  3. `_billing_gate` 返回 None（拒绝：余额不足/槽位满）→ 不派发，`record` 已被闸内置 FAILED + error_message 前缀，返回 402/409 语义响应（不再走 `_dispatch_turn`）。
  4. 返回非 None → 正常 `_dispatch_turn`。
  - 注意 `_billing_gate` 内部幂等键基于 record.pk——同一 record 重发会复用键，但旧 hold 已终态，闸需按「当前无 ACTIVE hold」重新建 hold；实现时确认幂等逻辑不因同 pk 而跳过新建（必要时闸内对「无 ACTIVE hold」的记录放行新建）。
- **pipeline `resume_adaptation`**（novel_adaptation.py:166-178）：同样剥旧 `billing_hold` + 调 `_billing_gate`，拒绝则不 send_task 并置 FAILED。

被否决的替代：
- **resume 复用旧 hold**：旧 hold 已终态（FAILED 记录已 refund），复用 = 新成本无人付。
- **resume 不过闸只剥 hold**：免费执行 + 突破并发上限，与 F3 同型。
- **依赖 R9 扫描事后发现**：fresh-eyes 已实证这两条会漏出，必须列为本变更显式修复点，不能留给扫描兜底。

## 3. 测试矩阵

| 用例 | 断言 |
|---|---|
| assistant 轮次 SUCCESS 对账 | shared 模式发消息，轮次 SUCCESS 后 hold 终态、钱包按 actual 扣减、余额不被冻结 |
| assistant 轮次 FAILED 对账 | 轮次失败（如模型错误）后 hold 全额退款 |
| assistant 轮次 CANCELLED 对账 | cancel/interrupt/审批过期三条路径各一条：终态后 hold 退款 |
| cancel 端点对账 | POST cancel 后 hold 退款、任务 CANCELLED |
| retry_failed 过闸 | 余额不足/槽位满时 retry 被拒（FAILED + 前缀）；成功路径占槽位+预扣 |
| retry_failed 剥旧 hold | 新记录 input_summary 无旧 billing_hold，对账不碰旧 entry |
| RUNNING 超时清扫 | 构造超时 RUNNING 记录，sweeper 置 FAILED + 对账退款 |
| beat 注册 | settings 含 beat schedule 且指向 expire_stale_holds + sweeper |
| 幂等 | 同一记录重复对账/重复 settle 不产生重复流水 |
| local 回归 | ENABLE_BILLING_HOLD=False 时上述路径零行为变化 |

## 4. 实施顺序

1. D1-D3：runner/cancel/三取消路径接对账（同一原语，风险最低，先止血）。
2. D4：retry_failed 过闸 + 剥旧 hold。
3. D7：resume_run / resume_adaptation 过闸 + 剥旧 hold（与 D4 同型，紧跟着做）。
4. D5：worker 心跳 + sweeper + beat 注册。
5. D6：同类扫描 + tasks 登记。
6. 全量测试 + 门禁。
