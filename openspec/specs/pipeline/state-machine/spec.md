# pipeline/state-machine Specification

## Purpose
定义 Play 和 Episode 的状态机——status 枚举值、合法转换规则、Episode 间状态独立、Play status 汇总逻辑，驱动任务派发和审核检查点。

## Requirements

### Requirement: Play 状态枚举

系统 SHALL 为 Play 定义 status 字段，取值为 DRAFT / OUTLINING / SCRIPTING / STORYBOARDING / ASSET_GEN / COMPOSING / COMPLETED / PUBLISHED。状态只能按定义顺序单向前进，不允许回退（DRAFT->OUTLINING 合法，OUTLINING->DRAFT 非法）。重做操作通过 Asset SUPERSEDED + 重新派发任务实现，不改变 Play 的 status。

`POST /api/plays/{id}/start/` SHALL 在 `DRAFT→OUTLINING` 迁移前完成计费预检（每日渲染时长、预扣估算、余额与槽位可用性），预检拒绝时 SHALL 返回对应 402/409 计费错误并保持 Play 为 DRAFT，SHALL NOT 迁移状态、SHALL NOT 产生 outline TaskRecord。预检通过后才允许迁移并派发大纲任务；派发闸仍为最终权威，预检与派发之间的并发竞态不引入状态回退。

#### Scenario: 合法状态转换

- **WHEN** Play 当前 status=DRAFT，状态更新为 OUTLINING
- **THEN** 系统允许转换，触发 outline 生成任务派发

#### Scenario: 非法状态转换

- **WHEN** Play 当前 status=OUTLINING，尝试更新为 DRAFT
- **THEN** 系统拒绝转换，返回状态转换错误

#### Scenario: 启动预检拒绝

- **WHEN** Play 为 DRAFT，属主余额不足或当日渲染额度用完，调用 start
- **THEN** 返回 402（4001/4029），Play 保持 status=DRAFT，无 outline TaskRecord

#### Scenario: 启动成功

- **WHEN** Play 为 DRAFT，计费预检通过，调用 start
- **THEN** Play 迁移为 OUTLINING，信号派发 outline 任务；既有非计费校验（无分集 400、非 DRAFT 409、冻结 403/4003）行为不变

### Requirement: Episode 状态独立

系统 SHALL 为每个 Episode 维护独立的 status（PENDING / SCRIPTING / STORYBOARDING / ASSET_GEN / COMPOSING / COMPLETED）。不同 Episode 可同时处于不同状态。Episode 的状态转换独立于其他 Episode。

#### Scenario: 集间状态独立

- **WHEN** Episode 1 status=COMPLETED 而 Episode 2 status=SCRIPTING
- **THEN** 系统正常保存两种状态，Episode 2 的任务派发不受 Episode 1 影响

### Requirement: Play status 汇总

系统 SHALL 在所有 Episode 的 status 变为 COMPLETED 时，自动将 Play 的 status 更新为 COMPLETED。当至少一个 Episode 从 COMPLETED 状态变为其他状态（如重做），Play 的 status SHALL 从 COMPLETED 回退。

#### Scenario: 全集完成触发 Play 完成

- **WHEN** 10 集 Play 的最后一集 Episode status 变为 COMPLETED
- **THEN** Play status 自动更新为 COMPLETED

#### Scenario: 重做导致 Play 回退

- **WHEN** Play status=COMPLETED，Episode 5 触发重做，status 变为 SCRIPTING
- **THEN** Play status 从 COMPLETED 回退为 ASSET_GEN 或更低
