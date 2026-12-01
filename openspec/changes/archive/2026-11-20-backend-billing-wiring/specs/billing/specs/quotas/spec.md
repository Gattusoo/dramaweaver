# billing/quotas Specification

## ADDED Requirements

### Requirement: 派发闸接线

任务派发 SHALL 经过 `dispatch_gate`：先取并发槽位（按任务类别 render/ai），后预扣积分（`estimate_task_cost` 估算，`yuan_to_points` 取整）；槽位满或余额不足时 TaskRecord SHALL 置 FAILED（error_message 记原因），消息 SHALL NOT 发出。任务三终态（成功/失败/取消）SHALL 调用 TaskOutcome 对账：成功按实际费用结算差额，失败与取消整额退回。预扣信息 SHALL 写入 `input_summary["billing_hold"]`（entry_id 与金额），供终态对账读取。估算失败（无单价等）SHALL 以 0 预扣照常派发，不阻断创作。

#### Scenario: 槽位满拒绝派发

- **WHEN** 属主并发 AI 任务达上限，新任务派发
- **THEN** TaskRecord 置 FAILED，error_message 记槽位类别，无消息发出

#### Scenario: 余额不足拒绝派发
- **WHEN** 属主钱包余额低于预扣估算
- **THEN** TaskRecord 置 FAILED，error_message 记余额不足，槽位已释放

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
- **WHEN** 渲染类任务派发且属主当日累计渲染时长超限
- **THEN** TaskRecord 置 FAILED（4029 语义），完成时按实际时长累计

#### Scenario: 助手轮次余额不足
- **WHEN** 用户在会话中发起新轮次且属主余额不足
- **THEN** 响应 402 + reason="insufficient_points"，无 TaskRecord 派发

#### Scenario: 应急旁路
- **WHEN** `ENABLE_BILLING_HOLD=false`
- **THEN** 跳过槽位与预扣直接派发；local 模式同短路

## RENAMED Requirements

无。
