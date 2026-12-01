# assistant/planning Specification Delta

## MODIFIED Requirements

### Requirement: 步骤推进接入执行循环

系统 SHALL 在 agent 执行循环中，将每次工具调用结果映射到当前活跃计划的步骤并推进其状态。映射 SHALL 为启发式且保守：只读工具（`get_*`/`list_*`/`memory_read`/`search_asset_library`）SHALL 将首个 `PENDING` 且依赖已满足的步骤置为 `IN_PROGRESS`；提案类工具（`propose_*`）或写操作成功 SHALL 将当前 `IN_PROGRESS` 步骤置为 `COMPLETED`；工具失败 SHALL 仅在当前 `IN_PROGRESS` 步骤记录 `note`，SHALL NOT 因单次失败噪声轻易置为 `FAILED`。推进逻辑任何异常 SHALL NOT 影响主轮次执行。

当计划的当前步骤尚未进入进行中而首个实际执行的动作是写类工具时，系统 SHALL 同样推进该步骤：写类工具成功 SHALL 把首个 `PENDING` 且依赖已满足的步骤直接置为 `COMPLETED`（或先置进行中再置完成），SHALL NOT 因该步骤从未被只读工具提升而让计划永久停留在 `PENDING`。任何首个动作类型（只读、写、或二者混合）的计划 SHALL 都能推进到终态。

上述工具名启发式 SHALL 仅用于 advisory 模式。`execute` 模式下，副作用工具（manifest.effect != read，或 proposal/generate/memory/inspiration 类别）SHALL 以工具调用携带的 `plan_step_id` 为准，SHALL NOT 按工具名推断；缺失/未知/依赖未满足/工具不匹配 SHALL 分别返回 `plan_step_required / plan_step_unknown / plan_dependency_unmet / plan_tool_mismatch`，且 SHALL NOT 执行工具。只读工具在 `execute` 下可选绑定，不绑定不推进步骤；`plan` 模式只读且 SHALL NOT 接受绑定。`execute` 下工具失败 SHALL NOT 推进步骤；人工步骤（`tool=None`）SHALL 只能由 `update_plan` 显式完成。计划跟踪 SHALL 由 `plan_tracking_enabled()` 控制（`ENABLE_PLAN_IR` 或 `plan_mode != off`），SHALL NOT 仅依赖 `ENABLE_PLANNING`。

#### Scenario: 只读工具推进当前步骤

- **WHEN** 活跃计划步骤1为 `PENDING`，agent 调用 `get_episode_script` 成功
- **THEN** 步骤1状态置为 `IN_PROGRESS`

#### Scenario: 提案工具完成当前步骤

- **WHEN** 步骤2为 `IN_PROGRESS`，agent 调用 `propose_scene_edit` 成功
- **THEN** 步骤2状态置为 `COMPLETED`

#### Scenario: 首个动作即为写工具

- **WHEN** 活跃计划步骤1为 `PENDING` 且其描述为改写类工作，agent 直接调用 `propose_episode_script_edit` 成功
- **THEN** 步骤1被推进（置为 `COMPLETED`，或先 `IN_PROGRESS` 再 `COMPLETED`）
- **AND** 计划进度不再停留在 0%

#### Scenario: 无活跃计划时推进为空操作

- **WHEN** 会话无活跃计划，agent 执行任意工具
- **THEN** 不创建计划、不报错，轮次正常继续

#### Scenario: 推进异常不阻断轮次

- **WHEN** 步骤推进过程中发生异常
- **THEN** 异常被记录日志，主轮次正常完成

#### Scenario: execute 按 plan_step_id 推进

- **WHEN** `execute` 模式下副作用工具带合法 `plan_step_id` 且成功
- **THEN** 只有该步骤被推进，其他步骤不变
- **AND** 工具名不参与步骤匹配

#### Scenario: execute 副作用缺失步骤绑定

- **WHEN** `execute` 模式下副作用工具未带 `plan_step_id`
- **THEN** 返回 `plan_step_required`，不执行工具，步骤不推进

#### Scenario: plan 模式不绑定步骤

- **WHEN** 会话处于 `plan` 模式且模型调用只读工具
- **THEN** 不要求 `plan_step_id`，也不推进任何步骤

#### Scenario: 关闭自动规划仍跟踪 Plan Mode

- **WHEN** `ENABLE_PLANNING=False` 但会话处于 `execute` 且有 active plan
- **THEN** `advance_plan_for_tool` 仍按 `plan_step_id` 推进步骤

### Requirement: 计划动态修订在循环中触发

系统 SHALL 在每次步骤推进后评估是否需要修订计划：当已完成步骤过半、或出现 `FAILED` 步骤、或计划被阻塞时，SHALL 触发一次计划修订并保存 `PlanRevision`。修订 SHALL NOT 把进行中（`IN_PROGRESS`）的步骤回退为待执行（`PENDING`），因此修订后 SHALL 至少保留一个进行中步骤（除非该步骤已进入终态）。当修订不会改变任何步骤状态时，系统 SHALL NOT 创建 `PlanRevision`，SHALL NOT 在后续每次工具调用后重复触发同一修订。全部步骤到达终态时，系统 SHALL 调用 `finish_plan` 将计划置为 `COMPLETED`（或存在无法修订的 `FAILED` 时置为 `FAILED`）。

advisory 模式的自动修订 SHALL 只更新 `PlanProgress`，SHALL NOT 改变 `plan_hash` 或使计划审批失效。`execute` 模式下的进度更新 SHALL NOT 创建 revision；只有语义变更（工具/参数/依赖/验收/风险/预算）才 SHALL 创建新 `PlanRevision` 并递增 `revision_no`；`ADJUST_AND_RETRY` 产生的语义变更 SHALL 使旧计划审批 CAS 为 `CANCELLED` 并重新审批。

#### Scenario: 完成过半触发修订

- **WHEN** 计划有 5 个步骤，前 3 个已在循环中推进为 `COMPLETED`
- **THEN** 系统触发一次 `update_plan`，创建一条 `PlanRevision` 记录

#### Scenario: 修订不回退进行中步骤

- **WHEN** 步骤 3 刚被只读工具置为 `IN_PROGRESS`，随后触发修订
- **THEN** 步骤 3 仍为 `IN_PROGRESS`
- **AND** 随后的写工具能把步骤 3 推进为 `COMPLETED`

#### Scenario: 修订不重复堆积

- **WHEN** 计划已处于「完成过半」状态并已修订过一次，之后连续多次工具调用未改变步骤状态
- **THEN** 不新增 `PlanRevision` 记录

#### Scenario: 计划能到达终态

- **WHEN** 所有步骤依次被推进为 `COMPLETED`
- **THEN** 计划状态置为 `COMPLETED`，不再为 ACTIVE
- **AND** 该会话后续的新目标可以创建新计划

#### Scenario: 全部步骤完成收尾计划

- **WHEN** 计划所有步骤均推进为 `COMPLETED`
- **THEN** 计划状态置为 `COMPLETED`，`GET /api/assistant/sessions/{id}/plan/` 显示 100% 进度

#### Scenario: 进度更新不产生 revision

- **WHEN** `execute` 模式下 `update_plan` 只改变步骤状态/notes
- **THEN** `PlanProgress` 更新，`revision_no` 与 `plan_hash` 不变

#### Scenario: 语义变更使旧审批失效

- **WHEN** 计划语义变更生成新 revision
- **THEN** 旧 `AssistantPlanApproval` 被取消，必须重新审批

### Requirement: 计划进度事件

系统 SHALL 在计划进度发生变化时，通过事件流向会话推送 `plan_progress` 事件，事件数据 SHALL 包含 `plan_id`、`plan_hash`、`revision_no`、当前 `steps`（含各步骤状态）与 `progress`。事件 SHALL NOT 包含敏感参数；快照 SHALL 折叠 `plan_id/revision_no/plan_hash/mode/statuses/current_step_id`。

#### Scenario: 推进步骤后推送进度事件

- **WHEN** 某步骤状态由 `PENDING` 变为 `IN_PROGRESS`
- **THEN** 会话事件流中出现一条 `plan_progress` 事件，含最新 steps、progress、plan_hash 与 revision_no

#### Scenario: 敏感参数不落事件

- **WHEN** 计划步骤参数包含敏感值
- **THEN** 事件只记录摘要/hash，不记录原值

### Requirement: 活跃计划停滞判定

系统 SHALL 判定活跃计划是否长期无进展，并在判定为停滞时放弃该计划以允许新目标重建计划。停滞判定的时间基准 SHALL 只由计划步骤的**实际状态变化**刷新；仅记录说明（`note`）而未改变任何步骤状态的写入 SHALL NOT 刷新该基准，否则反复重试同一失败工具的 agent 会无限推迟自身的停滞判定。停滞阈值 SHALL 可配置，且配置为 `0` 或负值 SHALL 明确表示"禁用停滞放弃"，SHALL NOT 被替换为默认阈值。

advisory 模式 SHALL 保持现有“停滞则 ABANDONED”的行为。Plan Mode 下停滞 SHALL 先调用 `ask_user`；无交互通道时 SHALL 转为 `STOP` 并保留现场，SHALL NOT 静默放弃。

#### Scenario: 仅记录说明不刷新停滞时钟

- **WHEN** 计划长时间无状态变化，其间多次工具调用失败并写入 `note`
- **THEN** 计划仍被判定为停滞，可被放弃并允许新计划创建

#### Scenario: 状态推进刷新停滞时钟

- **WHEN** 计划的某步骤状态由 `PENDING` 变为 `IN_PROGRESS`
- **THEN** 停滞计时从此刻重新开始

#### Scenario: 阈值为零表示禁用

- **WHEN** 停滞阈值配置为 `0`
- **THEN** 系统不因时间流逝放弃任何活跃计划

#### Scenario: Plan Mode 停滞先提问

- **WHEN** Plan Mode 下 active plan 超过停滞阈值
- **THEN** 先调用 `ask_user`；无通道时 `STOP` 并保留计划现场，不静默 ABANDONED
