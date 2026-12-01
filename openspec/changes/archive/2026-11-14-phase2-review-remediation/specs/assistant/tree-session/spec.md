# Spec Delta

## ADDED Requirements

### Requirement: 本轮用户消息同步入树

启用 `ENABLE_CONTEXT_COMPACTION` 时，系统 SHALL 把本轮用户消息与本轮 assistant 回复同步进会话树，且树内顺序 SHALL 为先用户后 assistant。该同步 SHALL 同时适用于单 Agent 路径与多 Agent 协作路径（协作路径提前返回不得跳过同步）。同步失败 SHALL 静默记录日志，不阻断轮次。

#### Scenario: 单 Agent 轮次同步

- **WHEN** 用户在启用压缩的会话中提交消息并走单 Agent 流程
- **THEN** 会话树包含本轮 user_message 条目
- **AND** 其后为 assistant_message 条目

#### Scenario: 协作轮次同步

- **WHEN** 用户以协作模式提交目标，轮次走多 Agent 路径并成功
- **THEN** 会话树包含本轮用户目标的 user_message 条目
- **AND** 协作最终文本作为 assistant_message 紧随其后
