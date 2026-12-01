# Spec Delta

## MODIFIED Requirements

### Requirement: 重建会话树的条目 ID 稳定

当会话树需从数据库 `AssistantMessage` 重建时（如 `ENABLE_CONTEXT_COMPACTION` 关闭、树未随轮次落盘的场景），系统 SHALL 使用**确定性条目 ID**（由底层 `AssistantMessage` 主键派生，如 `msg-{pk}`），SHALL NOT 使用随机 UUID。同一会话多次重建 SHALL 得到相同的 ID 集合，使前端 `GET /tree/` 返回的 `entry_id` 跨请求稳定、`tree/navigate/` 可用。compaction 开启（树正常落盘）时，真实追加的条目 SHALL 仍使用 UUID，仅 DB 重建路径使用确定性 ID。

当 compaction 关闭、树只能从数据库重建时，`GET /tree/` 返回的树 SHALL 反映数据库中的当前全部消息：首次重建后的落盘快照 SHALL NOT 成为后续请求的固化视图；若数据库中的消息数量多于已落盘快照，系统 SHALL 以数据库为准刷新快照（保持确定性 ID 不变）。前端用最新消息的确定性 `entry_id` 调用 `tree/navigate/` SHALL 成功。

#### Scenario: 多次获取会话树 ID 一致

- **WHEN** `ENABLE_CONTEXT_COMPACTION` 关闭，前端连续两次调用 `GET /api/assistant/sessions/{id}/tree/`
- **THEN** 两次返回的条目 id 集合与 `active_entry_id` 完全一致

#### Scenario: 导航使用重建后的 ID 成功

- **WHEN** 前端使用 `GET /tree/` 返回的某个确定性 `entry_id` 调用 `tree/navigate/`
- **THEN** 导航成功，返回该条目的活动分支（不再因 ID 漂移而 404）

#### Scenario: 重建后落盘保证跨请求稳定

- **WHEN** flag-off 场景下 `GET /tree/` 从数据库重建会话树
- **THEN** 系统将该重建结果落盘一次，后续请求复用同一文件，ID 不再变化

#### Scenario: 新增消息后树快照跟随增长

- **WHEN** `ENABLE_CONTEXT_COMPACTION` 关闭，前端已获取过一次会话树，之后会话又产生若干条新消息
- **THEN** 再次 `GET /tree/` 返回的条目数包含这些新消息
- **AND** 用最新消息对应的确定性 `entry_id` 调用 `tree/navigate/` 成功

#### Scenario: compaction 开启时新条目仍用 UUID

- **WHEN** `ENABLE_CONTEXT_COMPACTION` 开启，agent 追加新的会话条目
- **THEN** 新条目 id 为随机 UUID（确定性 ID 仅用于 DB 重建路径）

## ADDED Requirements

### Requirement: 压缩后工具调用配对完整

上下文压缩 SHALL 保证压缩结果中每个 `tool_result` 都有对应的 `tool_use`，且每个 `tool_use` 都有对应的 `tool_result`。系统 SHALL NOT 只按条目类型判断切割安全，SHALL 考虑插入在 `tool_use` 与 `tool_result` 之间的其它条目（如反思条目）。压缩结果中 SHALL NOT 出现孤儿 `tool_result`；若无法在不破坏配对的前提下切割，系统 SHALL 放弃本次压缩而不是产出非法历史。压缩条目一旦落盘，其后的每次模型调用 SHALL 仍能被供应商接受。

#### Scenario: 切割点落在工具调用之间

- **WHEN** 会话树中依次存在 `tool_use`、反思条目、对应 `tool_result`，且压缩切割点落在反思条目处
- **THEN** 压缩结果中该 `tool_result` 与它的 `tool_use` 同时被保留或被同时摘要
- **AND** 后续模型调用不因孤儿 `tool_result` 被拒

#### Scenario: 无法安全切割时放弃

- **WHEN** 任何可选的切割点都会产生孤儿 `tool_result`
- **THEN** 本轮不执行压缩，历史保持原样，轮次正常继续

### Requirement: 超大单条结果不阻塞压缩

当单条条目自身的估算体积已达到或超过保留阈值时，系统 SHALL 仍能压缩该条目之前的历史，SHALL NOT 因切割点落在末尾而永久放弃压缩。上下文持续增长至供应商上下文上限之前，系统 SHALL 已产出有效压缩或给出可观察的降级信号。

#### Scenario: 单条工具结果达到保留阈值

- **WHEN** 最新一条工具结果的估算 token 数等于或超过保留阈值，且其之前存在可摘要的历史
- **THEN** 系统压缩该历史，产出有效压缩条目
- **AND** 上下文估算体积下降

#### Scenario: 确实无需压缩

- **WHEN** 全部历史体积未超过触发阈值
- **THEN** 不执行压缩，不产出压缩条目

### Requirement: 导航改变模型上下文

会话树的分支导航 SHALL 影响后续模型请求的历史：导航到较早条目后，新一轮模型请求 SHALL 以该条目所在分支为上下文，SHALL NOT 包含被放弃分支的消息。该行为 SHALL 在上下文压缩开关关闭时同样成立（此时历史由数据库消息重建，系统 SHALL 依据活动分支而非全量消息序列构建历史）。

#### Scenario: 导航回退后模型不再看到被放弃分支

- **WHEN** 用户在某会话中导航到第 1 轮的条目，随后提交新消息
- **THEN** 发给模型的历史不包含第 2 轮被放弃的内容

#### Scenario: 压缩关闭时导航同样生效

- **WHEN** `ENABLE_CONTEXT_COMPACTION` 关闭，用户导航到较早条目并提交新消息
- **THEN** 发给模型的历史以该条目为终点，不包含其后的消息

#### Scenario: 未导航时行为不变

- **WHEN** 用户从未导航，会话为线性历史
- **THEN** 发给模型的历史与当前全量消息一致
