# Spec Delta

## ADDED Requirements

### Requirement: turn_end 触发时终态数据已可见

系统 SHALL 在执行 `turn_end` 评估函数之前，把本轮次记录的终态数据落库并确保评估函数读到的是这些终态值：`status`、`completed_at`、`cost`、`output_summary`。评估函数据此计算的指标 SHALL 反映本轮真实结果（例如成功的轮次其完成率指标为成功，而非恒为失败）。评估结果 SHALL 在 trace 收尾之前产出，使其进入本轮 trace。

#### Scenario: 成功轮次的完成率

- **WHEN** 一轮以 `done` 结束，随后触发 `turn_end`
- **THEN** 评估函数读到的 `output_summary` 含本轮 outcome
- **AND** 完成率指标记为成功（值为 1）

#### Scenario: 失败轮次的完成率

- **WHEN** 一轮以 `error` 结束，随后触发 `turn_end`
- **THEN** 评估函数读到的 `status` 为失败、`output_summary` 含本轮 outcome
- **AND** 完成率指标记为失败（值为 0）

#### Scenario: 延迟指标

- **WHEN** 一轮正常结束，`started_at` 与 `completed_at` 均已写入
- **THEN** `turn_end` 评估函数读到的两个时间戳均非空，延迟指标正常写入

#### Scenario: 评估结果进入本轮 trace

- **WHEN** `turn_end` 有已注册的评估函数
- **THEN** 本轮 trace 的 evals 含该点的执行结果
