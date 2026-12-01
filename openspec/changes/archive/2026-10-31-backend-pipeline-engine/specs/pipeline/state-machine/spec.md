# Spec Delta

## Purpose

定义 Play 和 Episode 的状态机——status 枚举值、合法转换规则、Episode 间状态独立、Play status 汇总逻辑，驱动任务派发和审核检查点。

## ADDED Requirements

### Requirement: Play 状态枚举

系统 SHALL 为 Play 定义 status 字段，取值为 DRAFT / OUTLINING / SCRIPTING / STORYBOARDING / ASSET_GEN / COMPOSING / COMPLETED / PUBLISHED。状态只能按定义顺序单向前进，不允许回退（DRAFT->OUTLINING 合法，OUTLINING->DRAFT 非法）。重做操作通过 Asset SUPERSEDED + 重新派发任务实现，不改变 Play 的 status。

#### Scenario: 合法状态转换

- **WHEN** Play 当前 status=DRAFT，状态更新为 OUTLINING
- **THEN** 系统允许转换，触发 outline 生成任务派发

#### Scenario: 非法状态转换

- **WHEN** Play 当前 status=OUTLINING，尝试更新为 DRAFT
- **THEN** 系统拒绝转换，返回状态转换错误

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
