## MODIFIED Requirements

### Requirement: 派发闸接线

任务派发 SHALL 经过 `dispatch_gate`：先取并发槽位（按任务类别 render/ai），后预扣积分（`estimate_task_cost` 估算，`yuan_to_points` 取整）；槽位满或余额不足时 TaskRecord SHALL 置 FAILED（error_message 记原因），消息 SHALL NOT 发出。任务三终态（成功/失败/取消）SHALL 调用 TaskOutcome 对账：成功按实际费用结算差额，失败与取消整额退回。预扣信息 SHALL 写入 `input_summary["billing_hold"]`（entry_id 与金额），供终态对账读取。估算失败（无单价等）SHALL 以 0 预扣照常派发，不阻断创作。

拒绝的对外表现 SHALL 按入口区分：

- **异步 pipeline 派发**（生成/重做/预览/发布）：接口 SHALL 保持 202 + `task_record_id`，失败只体现在 TaskRecord；`error_message` 前缀固定为「钱包余额不足：」「每日渲染时长超限：」「并发槽位已满：」，供调用方与前端按类别识别。
- **同步门禁**（有同步响应的入口，如 Play start 预检）：SHALL 在迁移状态或返回成功前完成预检，拒绝时返回 HTTP 402/4001（余额不足，含 `needed`/`balance`）、HTTP 402/4029（每日渲染时长，`reason="daily_render_exhausted"`）或 HTTP 409/4090（槽位满，`reason="quota_exceeded"`）；SHALL NOT 先迁移 Play 状态再留下 FAILED TaskRecord。

接线完整性 SHALL 满足：

- 每个产生上游费用的任务（含 ASSISTANT_TURN、retry_failed 重派、resume_run/resume_adaptation 重发）SHALL 经计费闸占槽位 + 预扣；SHALL NOT 存在绕过 `_billing_gate` 的派发路径（`send_task`/`apply_async`/`.delay` 直发或复用旧记录置回 PENDING 直发）；已知例外以 tasks 5.1 同类扫描结果为准并在归档前清零。
- 任务到达终态（SUCCESS/FAILED/CANCELLED）SHALL 触发对账（`_billing_settle_safe`）；SHALL NOT 存在终态不触发对账的路径（含 worker `_finish`、API cancel、审批过期、interrupt、超时清扫）。WAITING_APPROVAL 不是终态，SHALL NOT 触发对账（hold 保持 ACTIVE）。对账 SHALL 幂等，失败只记日志不影响终态。
- 重派/重发失败任务 SHALL 复制原任务的审计关联（`retry_of` 等）但 SHALL NOT 复用原任务的 `billing_hold`（旧 hold 已终态，复用会误对账或使新成本无人支付）。
- worker 执行 RUNNING 任务期间 SHALL 周期心跳推进 `TaskRecord.updated_at`；worker 崩溃导致「超时且心跳停止」的 RUNNING 任务 SHALL 由清扫器置 FAILED 并对账；心跳推进中的 RUNNING 任务（含长渲染）SHALL NOT 被清扫。shared 模式 SHALL 注册默认 beat schedule（expire_stale_holds + sweeper）；local 模式（ENABLE_BILLING_HOLD=False）SHALL 零行为变化。

#### Scenario: 槽位满拒绝派发

- **WHEN** 属主并发 AI 任务达上限，新任务经 pipeline 派发
- **THEN** TaskRecord 置 FAILED，`error_message` 以「并发槽位已满：」开头，无消息发出

#### Scenario: 余额不足拒绝派发

- **WHEN** 属主钱包余额低于预扣估算，任务经 pipeline 派发
- **THEN** TaskRecord 置 FAILED，`error_message` 以「钱包余额不足：」开头，槽位已释放

#### Scenario: 启动预检拒绝不迁移

- **WHEN** 属主余额不足/当日渲染额度用完/渲染槽位满时调用 Play start
- **THEN** 返回对应 402/4001、402/4029 或 409/4090，Play 保持 DRAFT，不产生 outline TaskRecord

#### Scenario: 估算失败不阻断

- **WHEN** 任务类型无可用单价（计价数据缺失）
- **THEN** 以 0 预扣派发（只占槽位），warning 记日志

#### Scenario: 幂等重放

- **WHEN** 同一 TaskRecord 被重复派发
- **THEN** hold 按幂等键不重复预扣

#### Scenario: 三终态对账

- **WHEN** 任务成功/失败/取消
- **THEN** 分别按实际费用结算（差额退回）或整额退回；hold 已终态时重复调用为 no-op

#### Scenario: 每日渲染限额

- **WHEN** 属主当日累计渲染时长超限，派发渲染类任务
- **THEN** 异步路径 TaskRecord 置 FAILED，`error_message` 以「每日渲染时长超限：」开头；同步启动预检路径返回 402/4029；次日自动恢复

#### Scenario: 助手轮次余额不足

- **WHEN** 用户在会话中发起新轮次且属主余额不足
- **THEN** 响应 402 + `code=4001` + `reason="insufficient_points"`，无 TaskRecord 派发

#### Scenario: 应急旁路

- **WHEN** `ENABLE_BILLING_HOLD=false`
- **THEN** 跳过槽位与预扣直接派发；local 模式同短路

#### Scenario: 跨路线回退默认拒绝

- **WHEN** 配方降级链从平台模型回退到我的渠道节点，`ENABLE_CROSS_ROUTE_FALLBACK` 未开启
- **THEN** 该节点被跳过并记录 cross_route_blocked；开启开关后可回退且计价正确

#### Scenario: 降级事件

- **WHEN** 运行中发生降级
- **THEN** 任务记录含降级明细（模型、来源、单价），事件流推送 route_fallback

#### Scenario: 属主大额告警

- **WHEN** 成员触发的单任务结算额达到 `OWNER_ALERT_THRESHOLD_POINTS`
- **THEN** 推送属主告警事件，事件含 triggered_by 标识

#### Scenario: assistant 轮次终态对账

- **WHEN** shared 模式下 assistant 轮次到达 SUCCESS / FAILED / CANCELLED 任一终态
- **THEN** 对应预扣 hold 立即结算（SUCCESS 按实际成本多退少补，FAILED/CANCELLED 全额退回），不悬挂等待 24h expire；WAITING_APPROVAL 不是终态、不触发对账

#### Scenario: cancel 端点退款

- **WHEN** 用户 POST `/api/task-records/{id}/cancel/` 取消 PENDING 或 RUNNING 任务
- **THEN** 任务置 CANCELLED 且对应 hold 全额退回；钱包余额不被悬挂 hold 冻结

#### Scenario: retry_failed 过闸不免费执行

- **WHEN** 用户对 FAILED 任务 POST retry-failed，且余额不足或并发槽位已满
- **THEN** 新任务被计费闸拒绝（FAILED + error_message 前缀），不发起上游调用、不产生 CostRecord；余额/槽位充足时正常占槽位 + 预扣

#### Scenario: retry_failed 剥离旧 hold

- **WHEN** retry_failed 创建新 TaskRecord
- **THEN** 新记录 input_summary 含 `retry_of` 但不含旧 `billing_hold`；对账只作用于新 hold，不触碰旧 entry

#### Scenario: worker 崩溃的 RUNNING 清扫

- **WHEN** worker 被 hard-kill，任务停留 RUNNING 超过清扫阈值且期间无心跳推进 `updated_at`
- **THEN** sweeper 将其置 FAILED 并触发对账退款；前端不再显示"生成中"

#### Scenario: 长渲染不被误清扫

- **WHEN** 长渲染任务（VIDEO_COMPOSE/RENDITION/PREVIEW_RENDER 等）正常执行，worker 心跳周期推进 `updated_at`
- **THEN** 即使执行时长超过清扫阈值，sweeper 也不清扫该任务、不发生对账流水

#### Scenario: WAITING_APPROVAL 不对账

- **WHEN** assistant 轮次进入 WAITING_APPROVAL（等待审批，非终态）
- **THEN** 不发生任何对账流水，对应 hold 保持 ACTIVE 直到 approve/reject 后的真实终态

#### Scenario: resume 重发过闸不免费执行

- **WHEN** FAILED/RECOVERY_REQUIRED 的 assistant 记录经 `POST /api/assistant/runs/{id}/resume/` 或 pipeline 恢复路径重发，且余额不足或槽位已满
- **THEN** 重发被计费闸拒绝（记录 FAILED + error_message 前缀），不发起上游调用；余额/槽位充足时重新预扣（新 hold 写入 input_summary，旧 billing_hold 已剥除），不免费执行
