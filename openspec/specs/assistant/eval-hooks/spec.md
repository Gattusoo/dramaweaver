# assistant/eval-hooks Specification

## Purpose
定义助手 eval 钩子框架：在轮次关键节点触发可注册的评估函数，结果落 trace 并推送事件，评估失败绝不阻断 agent 主流程。

## Requirements

### Requirement: eval 钩子注册与触发

系统 SHALL 提供 eval 钩子注册表，支持在指定触发点（point）注册评估函数。本期 SHALL 至少支持 turn_end（轮次结束）与 proposal_created（提案生成）两个触发点。到达触发点时系统 SHALL 执行该点所有已注册函数。

#### Scenario: 轮次结束触发

- **WHEN** 一轮 agent 循环结束
- **THEN** 执行所有注册在 turn_end 点的评估函数

#### Scenario: 提案生成触发

- **WHEN** 某工具生成了一个提案
- **THEN** 执行所有注册在 proposal_created 点的评估函数

### Requirement: eval 结果落库与推送

每次触发 SHALL 将结果聚合为 {point, results: [{name, ok, detail}]}，写入 trace 的 evals，并推送到会话事件流（eval 事件）。

#### Scenario: 评估结果记录

- **WHEN** turn_end 点有 2 个注册函数执行完成
- **THEN** trace.evals 含该点 2 条结果，事件流收到 eval 事件

### Requirement: eval 失败不阻断

单个评估函数抛出异常时系统 SHALL 捕获并记为该函数的失败结果（ok=false），SHALL NOT 中断其他评估函数，SHALL NOT 阻断 agent 主流程。

#### Scenario: 评估函数异常

- **WHEN** 某评估函数执行抛异常
- **THEN** 该函数记为 ok=false，其余评估函数照常执行，agent 轮次正常继续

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
