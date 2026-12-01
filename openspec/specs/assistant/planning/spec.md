# assistant/planning Specification

## Purpose

让规划引擎与助手执行循环真正联动：工具调用结果驱动计划步骤推进、条件满足时自动修订计划，并把计划创建 / 进度 / 完成以事件形式推送给前端，使计划从"仅生成"变为"可执行、可观察、可调整"。

## Requirements

### Requirement: 步骤推进接入执行循环

系统 SHALL 在 agent 执行循环中，将每次工具调用结果映射到当前活跃计划的步骤并推进其状态。映射 SHALL 为启发式且保守：只读工具（`get_*`/`list_*`/`memory_read`/`search_asset_library`）SHALL 将首个 `PENDING` 且依赖已满足的步骤置为 `IN_PROGRESS`；提案类工具（`propose_*`）或写操作成功 SHALL 将当前 `IN_PROGRESS` 步骤置为 `COMPLETED`；工具失败 SHALL 仅在当前 `IN_PROGRESS` 步骤记录 `note`，SHALL NOT 因单次失败噪声轻易置为 `FAILED`。推进逻辑任何异常 SHALL NOT 影响主轮次执行。

当计划的当前步骤尚未进入进行中而首个实际执行的动作是写类工具时，系统 SHALL 同样推进该步骤：写类工具成功 SHALL 把首个 `PENDING` 且依赖已满足的步骤直接置为 `COMPLETED`（或先置进行中再置完成），SHALL NOT 因该步骤从未被只读工具提升而让计划永久停留在 `PENDING`。任何首个动作类型（只读、写、或二者混合）的计划 SHALL 都能推进到终态。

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

### Requirement: 计划动态修订在循环中触发

系统 SHALL 在每次步骤推进后评估是否需要修订计划：当已完成步骤过半、或出现 `FAILED` 步骤、或计划被阻塞时，SHALL 触发一次计划修订并保存 `PlanRevision`。修订 SHALL NOT 把进行中（`IN_PROGRESS`）的步骤回退为待执行（`PENDING`），因此修订后 SHALL 至少保留一个进行中步骤（除非该步骤已进入终态）。当修订不会改变任何步骤状态时，系统 SHALL NOT 创建 `PlanRevision`，SHALL NOT 在后续每次工具调用后重复触发同一修订。全部步骤到达终态时，系统 SHALL 调用 `finish_plan` 将计划置为 `COMPLETED`（或存在无法修订的 `FAILED` 时置为 `FAILED`）。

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

### Requirement: 计划进度事件

系统 SHALL 在计划进度发生变化时，通过事件流向会话推送 `plan_progress` 事件，事件数据 SHALL 包含 `plan_id`、当前 `steps`（含各步骤状态）与 `progress`。

#### Scenario: 推进步骤后推送进度事件

- **WHEN** 某步骤状态由 `PENDING` 变为 `IN_PROGRESS`
- **THEN** 会话事件流中出现一条 `plan_progress` 事件，含最新 steps 与 progress

### Requirement: 计划步骤规整的健壮性

系统 SHALL 对规划器输出的步骤做容错规整，SHALL NOT 因单个步骤字段畸形而使整份计划创建失败。依赖列表缺失或非列表 SHALL 视为无依赖；依赖项中无法解析为序号的项 SHALL 被忽略；步骤标识缺失 SHALL 按出现顺序补齐。步骤标识在计划内 SHALL 唯一：出现重复标识时系统 SHALL 保留首次出现者或重新分配唯一标识，SHALL NOT 生成含重复标识的计划。规整失败 SHALL 降级为启发式步骤，SHALL NOT 静默丢弃计划。

重新分配重复标识时，系统 SHALL 选择一个在整份计划中均未被占用的标识，SHALL NOT 选用计划中其它步骤已使用的标识。发生标识重映射时，系统 SHALL 同步重映射依赖引用，使依赖仍指向原本指向的那个步骤，SHALL NOT 因重映射而使依赖指向另一个同名或后续步骤。规整后计划内每个步骤的依赖 SHALL 指向计划中实际存在的步骤标识。

#### Scenario: 依赖为单个数字

- **WHEN** 规划器返回某步骤的依赖为单个数字而非列表
- **THEN** 该步骤按无依赖或含该单个依赖正常创建，计划创建成功

#### Scenario: 步骤标识非数字

- **WHEN** 规划器返回步骤标识为字符串（如 `step-1`）
- **THEN** 系统补齐或转换出唯一数字标识，计划创建成功

#### Scenario: 重复步骤标识

- **WHEN** 规划器返回两个步骤使用相同标识
- **THEN** 创建出的计划中每个步骤标识唯一
- **AND** 推进某个步骤时不会使另一步骤状态倒退

#### Scenario: 重分配标识不得占用后续步骤的标识

- **WHEN** 规划器返回标识 `[1, 1, 101, 102]`，其中步骤 102 依赖 101
- **THEN** 重复的第二个 `1` 被分配一个计划中未使用的标识（不得为 101 或 102）
- **AND** 依赖 101 的步骤仍指向原本的 101

#### Scenario: 规整彻底失败时降级

- **WHEN** 规划器输出无法规整出任何有效步骤
- **THEN** 系统使用启发式步骤创建计划，不返回空计划

### Requirement: 活跃计划停滞判定

系统 SHALL 判定活跃计划是否长期无进展，并在判定为停滞时放弃该计划以允许新目标重建计划。停滞判定的时间基准 SHALL 只由计划步骤的**实际状态变化**刷新；仅记录说明（`note`）而未改变任何步骤状态的写入 SHALL NOT 刷新该基准，否则反复重试同一失败工具的 agent 会无限推迟自身的停滞判定。停滞阈值 SHALL 可配置，且配置为 `0` 或负值 SHALL 明确表示"禁用停滞放弃"，SHALL NOT 被替换为默认阈值。

#### Scenario: 仅记录说明不刷新停滞时钟

- **WHEN** 计划长时间无状态变化，其间多次工具调用失败并写入 `note`
- **THEN** 计划仍被判定为停滞，可被放弃并允许新计划创建

#### Scenario: 状态推进刷新停滞时钟

- **WHEN** 计划的某步骤状态由 `PENDING` 变为 `IN_PROGRESS`
- **THEN** 停滞计时从此刻重新开始

#### Scenario: 阈值为零表示禁用

- **WHEN** 停滞阈值配置为 `0`
- **THEN** 系统不因时间流逝放弃任何活跃计划
