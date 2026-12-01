# Spec Delta

## ADDED Requirements

### Requirement: 分支摘要注入模型上下文

系统 SHALL 确保被放弃分支的 `branch_summary` 摘要能进入模型上下文。摘要条目 SHALL 仍挂在其分叉点下落盘（保持树结构真实性与 `/tree` 可视化回溯）；但模型上下文 SHALL NOT 依赖"摘要恰好位于活动路径上"。构建模型请求时，系统 SHALL 主动收集活动路径各分叉点下的 `branch_summary` 兄弟条目，作为一条 `user` 角色消息注入到对话首部，且 SHALL 标注来源（如"另一分支探索摘要"）以避免模型误认为当前分支历史。`ENABLE_BRANCH_SUMMARY` 关闭或无摘要时 SHALL 不注入。注入失败 SHALL 静默，不阻断轮次。

#### Scenario: 分支切换后摘要进入下一轮上下文

- **WHEN** 用户从分支 A 导航到分支 B（系统生成 A 的 branch_summary 挂在分叉点下），随后在 B 中发起新一轮
- **THEN** 构建模型请求时，A 的摘要作为一条标注来源的 user 消息注入到对话首部

#### Scenario: 摘要标注来源

- **WHEN** 注入分支摘要
- **THEN** 注入文本以来源前缀（如"[另一分支探索摘要]"）开头，与当前分支历史区分

#### Scenario: 无分支切换时不注入

- **WHEN** 会话从未发生分支切换，不存在 branch_summary 条目
- **THEN** 模型请求中不包含任何分支摘要注入

#### Scenario: 注入失败不阻断轮次

- **WHEN** 收集或注入分支摘要过程中发生异常
- **THEN** 异常被记录日志，轮次正常完成

### Requirement: 重建会话树的条目 ID 稳定

当会话树需从数据库 `AssistantMessage` 重建时（如 `ENABLE_CONTEXT_COMPACTION` 关闭、树未随轮次落盘的场景），系统 SHALL 使用**确定性条目 ID**（由底层 `AssistantMessage` 主键派生，如 `msg-{pk}`），SHALL NOT 使用随机 UUID。同一会话多次重建 SHALL 得到相同的 ID 集合，使前端 `GET /tree/` 返回的 `entry_id` 跨请求稳定、`tree/navigate/` 可用。compaction 开启（树正常落盘）时，真实追加的条目 SHALL 仍使用 UUID，仅 DB 重建路径使用确定性 ID。

#### Scenario: 多次获取会话树 ID 一致

- **WHEN** `ENABLE_CONTEXT_COMPACTION` 关闭，前端连续两次调用 `GET /api/assistant/sessions/{id}/tree/`
- **THEN** 两次返回的条目 id 集合与 `active_entry_id` 完全一致

#### Scenario: 导航使用重建后的 ID 成功

- **WHEN** 前端使用 `GET /tree/` 返回的某个确定性 `entry_id` 调用 `tree/navigate/`
- **THEN** 导航成功，返回该条目的活动分支（不再因 ID 漂移而 404）

#### Scenario: 重建后落盘保证跨请求稳定

- **WHEN** flag-off 场景下 `GET /tree/` 从数据库重建会话树
- **THEN** 系统将该重建结果落盘一次，后续请求复用同一文件，ID 不再变化

#### Scenario: compaction 开启时新条目仍用 UUID

- **WHEN** `ENABLE_CONTEXT_COMPACTION` 开启，agent 追加新的会话条目
- **THEN** 新条目 id 为随机 UUID（确定性 ID 仅用于 DB 重建路径）
