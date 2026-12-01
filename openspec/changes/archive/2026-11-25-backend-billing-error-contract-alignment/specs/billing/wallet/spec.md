# Spec Delta

## MODIFIED Requirements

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