# Spec Delta

## MODIFIED Requirements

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