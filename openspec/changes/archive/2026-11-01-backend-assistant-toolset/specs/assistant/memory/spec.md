# Spec Delta

## ADDED Requirements

### Requirement: 短剧长期记忆

系统 SHALL 为每部短剧保存一份助手长期记忆（Markdown 文本与内容版本号），跨会话共享。助手 SHALL 通过 memory_read 读取记忆与版本号，通过 memory_save 保存；保存 SHALL 携带最近一次读取的版本号，版本号与当前不一致时 SHALL 拒绝保存且不覆盖。记忆 SHALL NOT 自动拼入 system prompt。系统 SHALL 提供接口供短剧成员查看记忆、供有写权限的用户编辑记忆，编辑同样需要携带版本号。

#### Scenario: 跨会话记住偏好

- **WHEN** 用户在会话 A 中确认"本剧对白一律不超过 20 字"，agent 保存记忆；随后用户开启会话 B
- **THEN** 会话 B 中 agent 调用 memory_read 能读到该偏好

#### Scenario: 并发修改冲突

- **WHEN** agent 读取记忆后，用户在界面中编辑并保存了记忆，agent 再用旧版本号保存
- **THEN** 工具返回冲突错误，用户的修改保持不变

#### Scenario: 只读成员编辑记忆

- **WHEN** viewer 调用编辑记忆接口
- **THEN** 返回 403，记忆不变
