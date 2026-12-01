# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: 计划步骤规整的健壮性

系统 SHALL 对规划器输出的步骤做容错规整，SHALL NOT 因单个步骤字段畸形而使整份计划创建失败。依赖列表缺失或非列表 SHALL 视为无依赖；依赖项中无法解析为序号的项 SHALL 被忽略；步骤标识缺失 SHALL 按出现顺序补齐。步骤标识在计划内 SHALL 唯一：出现重复标识时系统 SHALL 保留首次出现者或重新分配唯一标识，SHALL NOT 生成含重复标识的计划。规整失败 SHALL 降级为启发式步骤，SHALL NOT 静默丢弃计划。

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

#### Scenario: 规整彻底失败时降级

- **WHEN** 规划器输出无法规整出任何有效步骤
- **THEN** 系统使用启发式步骤创建计划，不返回空计划
