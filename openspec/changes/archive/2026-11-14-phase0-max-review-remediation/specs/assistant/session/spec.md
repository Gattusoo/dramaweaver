# Spec Delta

## ADDED Requirements

### Requirement: 轮次投递幂等

轮次执行 SHALL 以数据库中的任务状态作为唯一权威：执行前系统 SHALL 以原子方式把待执行（PENDING）记录转为运行中（RUNNING）。当该转换未成功时，系统 SHALL 区分两种情况——记录已是运行中（另一执行者正在处理）或记录已是终态（重复投递）。两种情况下系统 SHALL NOT 执行 agent 循环，SHALL NOT 改写记录的终态（状态、完成时间、输出摘要），SHALL NOT 为该轮次重复写入评估指标或 trace。

#### Scenario: 重复投递已成功的轮次

- **WHEN** 一条已成功（SUCCESS）的轮次记录被消息队列重复投递
- **THEN** 记录状态仍为 SUCCESS，完成时间与输出摘要不变
- **AND** 该轮次的评估指标与 trace 不新增记录

#### Scenario: 重复投递已失败的轮次

- **WHEN** 一条已失败（FAILED）的轮次记录被重复投递
- **THEN** 记录状态仍为 FAILED，错误信息与输出摘要不变

#### Scenario: 并发执行者已在运行

- **WHEN** 两个执行者同时消费同一轮次，先到者已把记录转为运行中
- **THEN** 后到者不执行循环、不改写状态，仅记录日志后返回

#### Scenario: 正常取消

- **WHEN** 用户取消一条待执行轮次，随后该轮次被消费
- **THEN** 记录以取消（CANCELLED）收尾，推送 done 事件（outcome=cancelled）
