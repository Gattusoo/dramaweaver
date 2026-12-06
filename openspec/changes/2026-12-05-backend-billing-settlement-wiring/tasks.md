# Tasks: 计费结算接线补全

> 完成定义按 CLAUDE.md R3：`quality_gate --runtime` 0 error、`check`、`makemigrations --check`、
> `openspec validate --all --strict`、全量 `manage.py test apps` 至少一次 exit 0。

## 1. assistant 对账接线（F1）

- [ ] 1.1 `assistant/runner.py::_finish`：对账调用放在既有 `if not waiting:` 分支内（与 eval_hooks 同级，约 1295 行块内）；waiting 分支不调（WAITING_APPROVAL 时 hold 保持 ACTIVE，`_billing_settle` 按非 SUCCESS 会整额退款，绝不能在 waiting 路径触发）；对账失败只记日志
- [ ] 1.2 `assistant/consumers.py` interrupt：**仅 PENDING 分支**（worker 不会跑到 `_finish`）置 CANCELLED 后补 `_billing_settle_safe`；RUNNING 分支交 `_finish` 对账（1.1 修复后覆盖），consumers 不重复调
- [ ] 1.3 `assistant/views.py` cancel action 置 CANCELLED 后补 `_billing_settle_safe`
- [ ] 1.4 `assistant/approvals.py::_fail_waiting_task` 置 FAILED 后补 `_billing_settle_safe`（语义 = 审批过期/拒绝整额退回）
- [ ] 1.5 测试：assistant 轮次 SUCCESS/FAILED/CANCELLED 三条路径对账（shared ENABLE_BILLING_HOLD=True，断言 hold 终态 + 钱包余额）；三取消路径各一条；**反向断言：进入 WAITING_APPROVAL 的轮次不发生任何对账流水、hold 保持 ACTIVE**

## 2. cancel 端点对账（F2）

- [ ] 2.1 `views/operations.py::cancel`：状态置 CANCELLED 后 `refresh_from_db(fields=["status"])` 再调 `_billing_settle_safe`
- [ ] 2.2 测试：POST cancel 后 hold 退款、任务 CANCELLED；RUNNING 分支与 PENDING 分支各一条

## 3. retry_failed 过闸（F3）

- [ ] 3.1 `views/operations.py::retry_failed`：新建记录时 input_summary 剥掉旧 `billing_hold`（保留 retry_of）；创建后调 `dispatcher._billing_gate(new_record, task_type, play)`，拒绝则返回失败响应（不 send_task），通过则 send_task
- [ ] 3.2 测试：余额不足/槽位满时 retry 被拒（新记录 FAILED + error_message 前缀）；成功路径占槽位 + 预扣 + 新记录无旧 billing_hold

## 3.5 resume 路径过闸（F3 同型，fresh-eyes B3）

- [ ] 3.5.1 `assistant/run_journal.py::resume_run`（dispatch 分支 905-915）：置回 PENDING 前剥掉旧 `billing_hold`，调 `dispatcher._billing_gate(record, record.task_type, play)` 重新预扣；返回 None（拒绝）则不 `_dispatch_turn`（record 已被闸内置 FAILED），返回 402/409 语义响应；确认闸的幂等逻辑对「无 ACTIVE hold」的同 pk 记录放行新建 hold
- [ ] 3.5.2 `pipeline/novel_adaptation.py::resume_adaptation`（166-178）：重发前剥旧 `billing_hold` + 调 `_billing_gate`，拒绝则不 send_task 并置 FAILED
- [ ] 3.5.3 测试：FAILED assistant 记录 resume 后重新预扣（新 hold、旧 hold 不动）；余额不足时 resume 被拒不派发；NOVEL_ADAPT resume 同型两条

## 4. RUNNING 超时清扫（F4，心跳驱动）

- [ ] 4.1 worker 心跳：shared worker 执行 RUNNING 任务期间周期推进 `TaskRecord.updated_at`（心跳间隔如 60s，进 settings/env.example；实现放 tasks.py 执行循环既有迭代点，不新增线程）
- [ ] 4.2 新增 sweeper：`status=RUNNING 且 updated_at < now - sweep_timeout`（默认 15min，进 settings/env.example）的 TaskRecord 置 FAILED + `_billing_settle_safe`；判定依据 = 超时且期间无心跳推进
- [ ] 4.3 `application/settings.py` 注册默认 `CELERY_BEAT_SCHEDULE`：expire_stale_holds（15min）+ sweeper（15min）；conf/env.example.py 同步
- [ ] 4.4 测试：①构造超时且无心跳的 RUNNING 记录 → sweeper 置 FAILED + 退款；②构造心跳推进中的 RUNNING 记录（updated_at 新鲜）→ sweeper 不误杀；③beat schedule 存在性断言；④local 模式不调度

## 5. 同类扫描与门禁（R9/R3）

- [ ] 5.1 全仓 `send_task(/apply_async/.delay(` 调用点核对过闸；全仓 TaskRecord 终态写点核对对账；全仓「置回 PENDING 重发」路径核对过闸+剥旧 hold；结果（已覆盖/修复点/合法旁路）写进本节
- [ ] 5.2 `docs/API.md`：cancel/retry-failed/resume 的计费语义（退款/过闸）补一句；`docs/harness/verification-ledger.md` 登记待真实验证项：Celery beat 真实运行、resume_run/resume_adaptation 修复后真实链路、worker 心跳（明确「模拟验证」与「已验证」边界）
- [ ] 5.3 shared 语义测试 hermetic 化：`test_quota_gates`/`test_billing_wiring` 中约 22 个验证 shared 计费行为的用例补显式 `@override_settings(IS_LOCAL_MODE=False, ENABLE_BILLING_HOLD=True, CREATION_TASK_BACKEND="celery")`（与 `test_local_worker.py::test_shared_celery_task_id_semantics` 同型；2026-12-06 本机 local 模式全量 23 失败的根因，详见 `docs/engineering/implementation-pitfalls.md` 环境节）
- [ ] 5.4 `quality_gate --runtime` 0 error；`openspec validate --all --strict` 通过；全量 `manage.py test apps` exit 0

## 同类扫描结果（5.1 填）

（实施时填：调用点清单与结论）
