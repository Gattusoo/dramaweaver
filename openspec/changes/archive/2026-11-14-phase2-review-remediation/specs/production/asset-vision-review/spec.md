# Spec Delta

## MODIFIED Requirements

### Requirement: 生成后自动质检

图片生成成功后，系统 SHALL 在视觉能力启用时自动质检该资产，并把结论写入 `asset.metadata.quality`（含 `analysis`、可选 `comparison`、`suggestions`、`needs_regeneration`）。质检失败或跳过 SHALL NOT 改变资产状态，也 SHALL NOT 使生成任务失败。`assistant_budget.max_vision_cost` 非空时 SHALL 作为本次质检的累计视觉费用上限：质检开始时记录基准，每完成一次视觉调用后按费用增量对账，达到或超过上限 SHALL 停止后续视觉调用（不再做一致性对比或改进建议），并在结果中标记 `budget_stopped=true`；已完成的步骤结果 SHALL 保留。

#### Scenario: 质检写入元数据

- **WHEN** 图片生成完成且视觉能力启用
- **THEN** 资产 `metadata.quality` 包含分析结果
- **AND** 存在问题时 `needs_regeneration=true`

#### Scenario: 质检失败不影响生成

- **WHEN** 视觉调用抛错
- **THEN** 生成任务仍成功，资产为 READY
- **AND** 日志记录跳过原因

#### Scenario: 累计费用超限停止后续调用

- **WHEN** `max_vision_cost=0.05`，单次视觉调用计费 0.04
- **THEN** 分析调用后累计 0.04 仍继续一致性对比
- **AND** 对比后累计 0.08 超限，跳过改进建议且 `budget_stopped=true`
- **AND** 结果不标记 `skipped`
