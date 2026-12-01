# billing/wallet Specification

## Purpose
定义用户钱包：只追加流水（七类型 grant/hold/settle/refund/adjust/fee/meter，balance_after 可重放校验）、三段式服务（hold 幂等 select_for_update / settle 两向对账 / refund）、注册赠金信号与逾期预扣回收调度；管理端调整走审计日志，用户侧钱包自查与展示兜底。

## Requirements

### Requirement: 积分钱包与只追加流水

系统 SHALL 为每个用户维护钱包（余额，整数分；1 积分 = ¥0.01），并以只追加流水（WalletEntry）记录全部变动：grant（发放）/ hold（预扣）/ settle（结算）/ refund（退回）/ adjust（调整）/ fee（服务费）/ meter（计量）。流水 SHALL 只追加（无更新无删除端点），每行带变动前后余额（balance_after 可重放校验）。余额变动 SHALL 全部经钱包服务的事务路径产生，SHALL NOT 出现绕过流水的余额修改。

#### Scenario: 三段式预扣结算

- **WHEN** 任务派发前预扣 500 分，完成时实际消耗 400 分
- **THEN** 流水出现 hold(-500) 与 settle(-400)+refund(+100)，余额净变动 -400 且链上 balance_after 连续可重放

#### Scenario: 任务失败整额退回

- **WHEN** 预扣 500 分的任务失败
- **THEN** 产生 refund(+500)，余额恢复到预扣前

#### Scenario: 预扣幂等

- **WHEN** 同一任务引用（ref_kind+ref_id）重复触发预扣
- **THEN** 第二次 no-op 返回既有 hold，不产生重复扣减

#### Scenario: 过期预扣回收

- **WHEN** hold 超过过期时间仍未结算（任务丢失）
- **THEN** 周期任务将其转为 refund，余额不再被挂死

### Requirement: 注册赠金与管理员发放

系统 SHALL 在注册事务内发放一次性赠金（`REGISTER_GRANT_POINTS`，默认 1000 分，0 即关闭），以注册引用唯一约束幂等。积分来源本期 SHALL 仅限注册赠金与管理员手动发放（adjust，必填备注、写审计）；充值结构以 grant 的来源字段预留。

#### Scenario: 注册获赠金

- **WHEN** 新用户注册成功且 `REGISTER_GRANT_POINTS=1000`
- **THEN** 钱包余额 1000 分，流水含 grant(+1000)，注册信号重放不重复发放

#### Scenario: 管理员调整

- **WHEN** 平台管理员 adjust +2000 附备注
- **THEN** 流水含 adjust(+2000) 且 AuditLog 落行；普通用户调用 403，无备注 400

### Requirement: 余额不足拒绝

任务派发时预扣 SHALL 校验余额：不足 SHALL 拒绝派发且不产生 hold 流水。拒绝按调用场景分两种契约：

- **同步门禁**（assistant 发送、Play start 预检等有同步响应的入口）：SHALL 返回 HTTP 402，信封 `code=4001`，顶层附 `reason="insufficient_points"`、`needed`（需扣分）与 `balance`（当前余额，int 分），`data` 为 `null`。
- **异步派发**（pipeline TaskRecord 派发）：SHALL 将 TaskRecord 置 FAILED，`error_message` 以「钱包余额不足：」开头并含需扣/余额说明，不发送任务消息；该路径不返回 HTTP 402（接口仍返回 202 + `task_record_id`）。

预扣恰好等于余额 SHALL 成功且余额归零。在途任务（已 hold）SHALL NOT 因运行中余额显示为负而被中断。

#### Scenario: 余额不足

- **WHEN** 属主余额 0 分，在助手会话发送消息或调用 Play start，预扣估算 500 分
- **THEN** 返回 HTTP 402，信封 `code=4001`、`reason="insufficient_points"`、`needed=500`、`balance=0`、`data=null`；无 hold 行，无任务派发

#### Scenario: 异步派发余额不足

- **WHEN** 属主余额低于生成任务预扣估算，生成任务经 pipeline 派发
- **THEN** TaskRecord 置 FAILED，`error_message` 以「钱包余额不足：」开头；无 hold 行；接口仍返回 202 与 `task_record_id`

#### Scenario: 恰好等于余额

- **WHEN** 属主余额 500 分，任务预估 500 分
- **THEN** 预扣成功，余额归零，任务正常派发
