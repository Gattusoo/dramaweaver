# Spec Delta

## MODIFIED Requirements

### Requirement: 派发闸接线

任务派发 SHALL 经过 `dispatch_gate`：先取并发槽位（按任务类别 render/ai），后预扣积分（`estimate_task_cost` 估算，`yuan_to_points` 取整）；槽位满或余额不足时 TaskRecord SHALL 置 FAILED（error_message 记原因），消息 SHALL NOT 发出。任务三终态（成功/失败/取消）SHALL 调用 TaskOutcome 对账：成功按实际费用结算差额，失败与取消整额退回。预扣信息 SHALL 写入 `input_summary["billing_hold"]`（entry_id 与金额），供终态对账读取。估算失败（无单价等）SHALL 以 0 预扣照常派发，不阻断创作。

拒绝的对外表现 SHALL 按入口区分：

- **异步 pipeline 派发**（生成/重做/预览/发布）：接口 SHALL 保持 202 + `task_record_id`，失败只体现在 TaskRecord；`error_message` 前缀固定为「钱包余额不足：」「每日渲染时长超限：」「并发槽位已满：」，供调用方与前端按类别识别。
- **同步门禁**（有同步响应的入口，如 Play start 预检）：SHALL 在迁移状态或返回成功前完成预检，拒绝时返回 HTTP 402/4001（余额不足，含 `needed`/`balance`）、HTTP 402/4029（每日渲染时长，`reason="daily_render_exhausted"`）或 HTTP 409/4090（槽位满，`reason="quota_exceeded"`）；SHALL NOT 先迁移 Play 状态再留下 FAILED TaskRecord。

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