# Spec Delta

## ADDED Requirements

### Requirement: 步骤推进接入执行循环

系统 SHALL 在 agent 执行循环中，将每次工具调用结果映射到当前活跃计划的步骤并推进其状态。映射 SHALL 为启发式且保守：只读工具（`get_*`/`list_*`/`memory_read`/`search_asset_library`）SHALL 将首个 `PENDING` 且依赖已满足的步骤置为 `IN_PROGRESS`；提案类工具（`propose_*`）或写操作成功 SHALL 将当前 `IN_PROGRESS` 步骤置为 `COMPLETED`；工具失败 SHALL 仅在当前 `IN_PROGRESS` 步骤记录 `note`，SHALL NOT 因单次失败噪声轻易置为 `FAILED`。推进逻辑任何异常 SHALL NOT 影响主轮次执行。

#### Scenario: 只读工具推进当前步骤

- **WHEN** 活跃计划步骤1为 `PENDING`，agent 调用 `get_episode_script` 成功
- **THEN** 步骤1状态置为 `IN_PROGRESS`

#### Scenario: 提案工具完成当前步骤

- **WHEN** 步骤2为 `IN_PROGRESS`，agent 调用 `propose_scene_edit` 成功
- **THEN** 步骤2状态置为 `COMPLETED`

#### Scenario: 无活跃计划时推进为空操作

- **WHEN** 会话无活跃计划，agent 执行任意工具
- **THEN** 不创建计划、不报错，轮次正常继续

#### Scenario: 推进异常不阻断轮次

- **WHEN** 步骤推进过程中发生异常
- **THEN** 异常被记录日志，主轮次正常完成

### Requirement: 计划动态修订在循环中触发

系统 SHALL 在每次步骤推进后评估是否需要修订计划：当已完成步骤过半、或出现 `FAILED` 步骤、或计划被阻塞时，SHALL 触发一次计划修订并保存 `PlanRevision`。全部步骤到达终态时，系统 SHALL 调用 `finish_plan` 将计划置为 `COMPLETED`（或存在无法修订的 `FAILED` 时置为 `FAILED`）。

#### Scenario: 完成过半触发修订

- **WHEN** 计划有 5 个步骤，前 3 个已在循环中推进为 `COMPLETED`
- **THEN** 系统触发一次 `update_plan`，创建一条 `PlanRevision` 记录

#### Scenario: 全部步骤完成收尾计划

- **WHEN** 计划所有步骤均推进为 `COMPLETED`
- **THEN** 计划状态置为 `COMPLETED`，`GET /api/assistant/sessions/{id}/plan/` 显示 100% 进度

### Requirement: 计划进度事件

系统 SHALL 在计划进度发生变化时，通过事件流向会话推送 `plan_progress` 事件，事件数据 SHALL 包含 `plan_id`、当前 `steps`（含各步骤状态）与 `progress`。前端 SHALL 能据此实时展示执行到哪一步。

#### Scenario: 推进步骤后推送进度事件

- **WHEN** 某步骤状态由 `PENDING` 变为 `IN_PROGRESS`
- **THEN** 会话事件流中出现一条 `plan_progress` 事件，含最新 steps 与 progress
