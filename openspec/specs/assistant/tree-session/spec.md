# assistant/tree-session Specification

## Purpose

保证树状会话历史在模型上下文与 API 两侧都可靠：切换分支时把被放弃分支的摘要注入当前上下文，避免重复劳动；会话树从数据库重建时条目 ID 保持稳定，使导航 / 分支操作跨请求可用。

## Requirements

### Requirement: 分支摘要注入模型上下文

系统 SHALL 确保被放弃分支的 `branch_summary` 摘要能进入模型上下文。摘要条目 SHALL 仍挂在其分叉点下落盘（保持树结构真实性与 `/tree` 可视化回溯）；但模型上下文 SHALL NOT 依赖"摘要恰好位于活动路径上"。构建模型请求时，系统 SHALL 主动收集活动路径各分叉点下的 `branch_summary` 兄弟条目，作为一条 `user` 角色消息注入到对话首部，且 SHALL 标注来源（如"另一分支探索摘要"）以避免模型误认为当前分支历史。`ENABLE_BRANCH_SUMMARY` 关闭或无摘要时 SHALL 不注入。注入失败 SHALL 静默，不阻断轮次。

摘要内容 SHALL 由被放弃分支上实际写入的条目产生：线索提取 SHALL 依据会话树实际存在的条目类型（用户消息、助手消息、工具结果、反思、计划）而非从未写入的条目类型；工具调用 SHALL 从助手消息的工具调用块与工具结果中识别，反思教训 SHALL 取自反思条目实际携带的字段。当被放弃分支确实包含工具调用或反思时，摘要 SHALL 反映它们，SHALL NOT 退化为无内容的通用占位摘要。

注入的消息 SHALL NOT 造成模型请求中出现相邻的同角色消息：当注入内容与本轮已有的用户消息相邻时，系统 SHALL 将二者合并为一条用户消息，使消息角色满足供应商要求的交替约束。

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

#### Scenario: 被放弃分支的工具体现在摘要中

- **WHEN** 被放弃的分支上执行过工具调用并产生过提案或反思
- **THEN** 生成的摘要包含这些工具与反思的内容，而非通用占位文本

#### Scenario: 注入不产生连续同角色消息

- **WHEN** 存在分支摘要注入，且本轮本身已有一条用户消息
- **THEN** 发给模型的消息序列中不出现两条相邻的用户消息

### Requirement: 重建会话树的条目 ID 稳定

当会话树需从数据库 `AssistantMessage` 重建时（如 `ENABLE_CONTEXT_COMPACTION` 关闭、树未随轮次落盘的场景），系统 SHALL 使用**确定性条目 ID**（由底层 `AssistantMessage` 主键派生，如 `msg-{pk}`），SHALL NOT 使用随机 UUID。同一会话多次重建 SHALL 得到相同的 ID 集合，使前端 `GET /tree/` 返回的 `entry_id` 跨请求稳定、`tree/navigate/` 可用。compaction 开启（树正常落盘）时，真实追加的条目 SHALL 仍使用 UUID，仅 DB 重建路径使用确定性 ID。

当 compaction 关闭、树只能从数据库重建时，`GET /tree/` 返回的树 SHALL 反映数据库中的当前全部消息：首次重建后的落盘快照 SHALL NOT 成为后续请求的固化视图；若数据库中的消息数量多于已落盘快照，系统 SHALL 以数据库为准刷新快照（保持确定性 ID 不变）。前端用最新消息的确定性 `entry_id` 调用 `tree/navigate/` SHALL 成功。

当 compaction 开启、树已随轮次落盘时，系统 SHALL NOT 以数据库为准重建并覆盖已落盘的树：该树包含仅存在于树中的条目（压缩摘要、分支摘要、反思、计划等辅助条目）与用户的活动指针，覆盖 SHALL NOT 发生。快照刷新 SHALL 只服务于"树不随轮次落盘"的场景，且其过期判定 SHALL 与实际落盘条目可比，不得因树中存在无法与数据库消息一一对应的条目而恒判过期。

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

#### Scenario: compaction 开启时刷新树不覆盖已落盘条目

- **WHEN** `ENABLE_CONTEXT_COMPACTION` 开启，会话已压缩并存在分支摘要，用户调用 `GET /api/assistant/sessions/{id}/tree/`
- **THEN** 已落盘的压缩摘要与分支摘要条目仍然存在
- **AND** `active_entry_id` 保持用户此前的导航位置
- **AND** 压缩上下文仍然生效，不退化为全量历史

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

### Requirement: 压缩后工具调用配对完整

上下文压缩 SHALL 保证压缩结果中每个 `tool_result` 都有对应的 `tool_use`，且每个 `tool_use` 都有对应的 `tool_result`。系统 SHALL NOT 只按条目类型判断切割安全，SHALL 考虑插入在 `tool_use` 与 `tool_result` 之间的其它条目（如反思条目）。压缩结果中 SHALL NOT 出现孤儿 `tool_result`；若无法在不破坏配对的前提下切割，系统 SHALL 放弃本次压缩而不是产出非法历史。压缩条目一旦落盘，其后的每次模型调用 SHALL 仍能被供应商接受。

工具调用与其结果的配对关系 SHALL 依据系统实际写入会话条目的数据结构识别，SHALL NOT 假定某字段位于条目顶层。当配对标识无法从条目中取得时，系统 SHALL 采用保守归组（把工具结果与其前序条目视为不可分割），SHALL NOT 因取不到标识而把所有后续条目永久并入同一组。

#### Scenario: 切割点落在工具调用之间

- **WHEN** 会话树中依次存在 `tool_use`、反思条目、对应 `tool_result`，且压缩切割点落在反思条目处
- **THEN** 压缩结果中该 `tool_result` 与它的 `tool_use` 同时被保留或被同时摘要
- **AND** 后续模型调用不因孤儿 `tool_result` 被拒

#### Scenario: 无法安全切割时放弃

- **WHEN** 任何可选的切割点都会产生孤儿 `tool_result`
- **THEN** 本轮不执行压缩，历史保持原样，轮次正常继续

#### Scenario: 按实际写入结构识别配对

- **WHEN** 会话条目按系统正常运行时的结构写入（工具结果条目内嵌工具调用标识）
- **THEN** 该工具结果与其对应的工具调用归入同一不可分割组
- **AND** 其后的用户消息与助手消息各自独立成组，不被并入该工具组

### Requirement: 超大单条结果不阻塞压缩

当单条条目自身的估算体积已达到或超过保留阈值时，系统 SHALL 仍能压缩该条目之前的历史，SHALL NOT 因切割点落在末尾而永久放弃压缩。上下文持续增长至供应商上下文上限之前，系统 SHALL 已产出有效压缩或给出可观察的降级信号。

"可压缩的历史"与"无需压缩"两种情形 SHALL 可区分：当待压缩区间内存在可摘要的历史时，系统 SHALL 执行压缩；仅当待压缩区间的全部内容都在保留阈值之内时，系统 SHALL 判定无需压缩。单组构成全部待压缩内容、且该组自身超过保留阈值时，系统 SHALL 压缩该组之前的历史或明确降级，SHALL NOT 将其判定为无需压缩而在后续每一轮重复放弃。

#### Scenario: 单条工具结果达到保留阈值

- **WHEN** 最新一条工具结果的估算 token 数等于或超过保留阈值，且其之前存在可摘要的历史
- **THEN** 系统压缩该历史，产出有效压缩条目
- **AND** 上下文估算体积下降

#### Scenario: 确实无需压缩

- **WHEN** 全部历史体积未超过触发阈值
- **THEN** 不执行压缩，不产出压缩条目

#### Scenario: 待压缩区间只剩一个超阈值组

- **WHEN** 上一次压缩后待压缩区间仅由一个体积超过保留阈值的工具调用组构成
- **THEN** 系统仍产出有效压缩（或给出可观察的降级信号），不判定为无需压缩

### Requirement: 导航改变模型上下文

会话树的分支导航 SHALL 影响后续模型请求的历史：导航到较早条目后，新一轮模型请求 SHALL 以该条目所在分支为上下文，SHALL NOT 包含被放弃分支的消息。该行为 SHALL 在上下文压缩开关关闭时同样成立（此时历史由数据库消息重建，系统 SHALL 依据活动分支而非全量消息序列构建历史）。

导航状态 SHALL 在导航之后的多个轮次中持续生效，SHALL NOT 因该轮新消息被追加到活动分支而失效。系统 SHALL 判定导航是否发生过，判定依据 SHALL 不受"本轮消息已成为活动分支末端"这一正常追加行为的影响。导航后已完成的轮次 SHALL 同样并入模型历史（不仅当前运行中的轮次），否则模型会看到缺失的中间工作。

#### Scenario: 导航回退后模型不再看到被放弃分支

- **WHEN** 用户在某会话中导航到第 1 轮的条目，随后提交新消息
- **THEN** 发给模型的历史不包含第 2 轮被放弃的内容

#### Scenario: 压缩关闭时导航同样生效

- **WHEN** `ENABLE_CONTEXT_COMPACTION` 关闭，用户导航到较早条目并提交新消息
- **THEN** 发给模型的历史以该条目为终点，不包含其后的消息

#### Scenario: 未导航时行为不变

- **WHEN** 用户从未导航，会话为线性历史
- **THEN** 发给模型的历史与当前全量消息一致

#### Scenario: 导航在后续轮次持续生效

- **WHEN** 用户导航到第 1 轮，之后连续进行第 3、4 轮对话
- **THEN** 第 4 轮的模型历史仍不包含被放弃的第 2 轮
- **AND** 第 3 轮完成的内容出现在第 4 轮的历史中
