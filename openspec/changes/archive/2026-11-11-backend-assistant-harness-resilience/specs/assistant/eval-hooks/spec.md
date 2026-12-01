# Spec Delta

## Purpose

定义助手 eval 钩子框架：在轮次关键节点触发可注册的评估函数，结果落 trace 并推送事件，评估失败绝不阻断 agent 主流程。

## ADDED Requirements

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
